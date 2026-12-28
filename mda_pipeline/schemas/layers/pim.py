"""Capa PIM: el modelo logico independiente de la plataforma.

Convierte el CIM en entidades con atributos, relaciones con cardinalidad y operaciones con pre y
postcondiciones en OCL. Aqui estan tambien las reglas que el Micro-QA aplica al PIM.
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_validator

PATRON_IDENTIFICADOR = r"^[a-z][a-z0-9_]*$"
# El formato de las historias lo fija el CIM y aqui solo se referencia, de modo que
# debe coincidir exactamente con el suyo.
PATRON_HISTORIA = r"^HU-\d{2}$"
# Identificadores propios del PIM. Se admite de uno a tres digitos: exigir
# exactamente dos era una rigidez sin proposito —el relleno con ceros no aporta
# nada que las referencias cruzadas necesiten— y provoco un rechazo irrecuperable
# en una ejecucion real, gastando la cota entera en un detalle de formato en lugar
# de en una incoherencia del modelo.
PATRON_REGLA = r"^RN-\d{2}$"
PATRON_RELACION = r"^REL-\d{1,3}$"
PATRON_OPERACION = r"^OP-\d{1,3}$"

# Marca que permite al grafo distinguir un defecto del artefacto de entrada de un
# fallo de convergencia del modelo. Aparece en el mensaje del validador de
# totalidad y la inspecciona el nodo terminal del grafo.
MARCA_DEFECTO_ORIGEN = "[DEFECTO_DE_ORIGEN]"


# C5: una entrada que nombra un rol (role, rol, user_role, approver_role...).
_ENTRADA_DE_ROL = re.compile(r"(^|_)(roles?|rol)$")
# Una operacion con el nombre de un actor al final: register_entry_by_keeper.
_SUFIJO_DE_ACTOR = re.compile(r"^(.+?)_(by|as|for|from)_([a-z0-9_]+)$")


# Atributos que guardan una tasa o un porcentaje (R4, _tasas_del_modelo).
_NOMBRE_DE_TASA = re.compile(r"(rate|tasa|percent|porcentaje)", re.IGNORECASE)
# Una asignacion (no una comparacion) que multiplica por una tasa literal: `x = ... * 0.15`,
# `x = ... * 2 / 100`. Un tope (`discount <= subtotal * 0.10`) no es un calculo.
_TASA_FIJA = re.compile(
    r"\.(\w+)\s*(?<![<>=!])=(?!=)(?:->|[^=<>])*?\*\s*\(?\s*(?:0?\.\d+|1\.\d+|\d+(?:\.\d+)?\s*/\s*100)\b"
)


def _sin_tildes_pim(texto: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


class TipoLogico(str, Enum):
    """Tipos de dato independientes de plataforma.

    Deliberadamente abstractos: el PIM describe QUE clase de dato es cada
    atributo, no como se almacena. Mapear `decimal` a `NUMERIC(12,2)` es trabajo
    del PSM; permitir tipos SQL aqui rompería la independencia de plataforma que
    define esta capa.
    """

    TEXTO = "texto"
    ENTERO = "entero"
    DECIMAL = "decimal"
    BOOLEANO = "booleano"
    FECHA = "fecha"
    FECHA_HORA = "fecha_hora"
    # Un mes calendario, AAAA-MM: el periodo de un informe mensual (M2, D9). Antes se
    # declaraba 'texto' y nada decia su formato: la sonda enviaba 'sonda-N' y el
    # cuerpo que lo interpretaba como AAAA-MM fallaba. Comparar una fecha con un mes
    # es «cae en ese mes».
    MES = "mes"
    ENUMERACION = "enumeracion"
    REFERENCIA = "referencia"
    # Coleccion de elementos, solo para las entradas de una operacion. Sin este tipo
    # una entrada como "las lineas de la venta" solo podia declararse como
    # 'referencia' —un entero— y el modelo escribia el cuerpo que la semantica pide,
    # iterar las lineas, sobre una firma mal tipada (Fase 6, hallazgo 4).
    LISTA = "lista"


# Tipos que pueden ser elemento de una lista, ademas de una entidad del PIM.
TIPOS_ESCALARES: frozenset[str] = frozenset(
    t.value for t in TipoLogico if t not in (TipoLogico.LISTA, TipoLogico.ENUMERACION)
)


class Cardinalidad(str, Enum):
    """Multiplicidad de una relacion entre dos entidades.

    Las cuatro combinaciones son necesarias porque la relacion es dirigida: no da
    lo mismo declarar `invoice -> customer` como uno_a_muchos que como muchos_a_uno,
    y es el segundo el correcto. Omitir `muchos_a_uno` obligaba al modelo a invertir
    el sentido de la relacion para poder expresarla, o a elegir una cardinalidad
    incorrecta; se detecto en una ejecucion real, donde el modelo intento usarla.
    """

    UNO_A_UNO = "uno_a_uno"
    UNO_A_MUCHOS = "uno_a_muchos"
    MUCHOS_A_UNO = "muchos_a_uno"
    MUCHOS_A_MUCHOS = "muchos_a_muchos"


class Atributo(BaseModel):
    """Propiedad de una entidad logica."""

    nombre: str = Field(
        pattern=PATRON_IDENTIFICADOR,
        description="Nombre del atributo en ingles, snake_case. Ej: 'issue_date'.",
    )
    tipo_logico: TipoLogico = Field(
        description="Tipo independiente de plataforma. No usar tipos SQL."
    )
    obligatorio: bool = Field(
        description="True si el atributo siempre debe tener valor."
    )
    descripcion: str = Field(
        min_length=10, description="Que representa el atributo, en espanol."
    )
    valores_admitidos: list[str] = Field(
        default_factory=list,
        description=(
            "Valores posibles cuando el tipo es 'enumeracion'. Vacio en los "
            "demas casos."
        ),
    )
    # Desde R2-F2 (ADR-029): el valor inicial es semantica del negocio (el estado con
    # que nace una factura), no una decision de plataforma. En UML es `defaultValue`.
    valor_inicial: str | None = Field(
        default=None,
        description=(
            "Valor con que nace el atributo si la operacion que crea la instancia no lo "
            "recibe: el estado inicial ('emitida'), una existencia '0', 'true'. Para "
            "fechas, 'ahora' significa la fecha u hora del alta. Para un entero que el "
            "sistema numera solo (el numero de una venta o de una factura), 'consecutivo': "
            "el siguiente de la serie, sin que nadie lo escriba. Nulo si no tiene."
        ),
    )

    # Desde la reunion 03 (24-oct): la longitud de un texto es semantica del negocio cuando
    # el dominio la fija (un RUC tiene exactamente 13 caracteres). El VARCHAR del PSM solo
    # pone un maximo fisico; esto es la regla, y el PSM la deriva en un CHECK.
    longitud_minima: int | None = Field(
        default=None,
        ge=1,
        description=(
            "Solo para tipo 'texto': caracteres minimos que exige el negocio (un RUC: 13). "
            "Nulo si el negocio no fija un minimo."
        ),
    )
    longitud_maxima: int | None = Field(
        default=None,
        ge=1,
        le=10000,
        description=(
            "Solo para tipo 'texto': caracteres maximos que exige el negocio. Igual a "
            "longitud_minima para una longitud exacta (RUC: 13 y 13). Nulo si no la fija."
        ),
    )

    @model_validator(mode="after")
    def _longitud_de_texto(self) -> Atributo:
        if self.longitud_minima is None and self.longitud_maxima is None:
            return self
        if self.tipo_logico is not TipoLogico.TEXTO:
            raise ValueError(
                f"'{self.nombre}' declara longitud_minima/longitud_maxima pero es de tipo "
                f"'{self.tipo_logico.value}': la longitud solo aplica a 'texto'."
            )
        if (
            self.longitud_minima is not None
            and self.longitud_maxima is not None
            and self.longitud_minima > self.longitud_maxima
        ):
            raise ValueError(
                f"'{self.nombre}': longitud_minima ({self.longitud_minima}) es mayor que "
                f"longitud_maxima ({self.longitud_maxima})."
            )
        return self

    @model_validator(mode="after")
    def _valor_inicial_del_tipo(self) -> Atributo:
        valor = self.valor_inicial
        if valor is None:
            return self
        error = problema_de_valor(valor, self.tipo_logico, self.valores_admitidos)
        if error:
            raise ValueError(f"El valor inicial de '{self.nombre}' {error}")
        return self


# Valores iniciales que el sistema pone en el momento y no sirven como predeterminado de una entrada.
_VALORES_DEL_SISTEMA = {"ahora", "consecutivo"}


def valor_por_omision(pim: Any, operacion: Any, entrada: str) -> str | None:
    """El valor que toma una entrada opcional de un alta cuando no llega (R4).

    Es el 'valor_inicial' del atributo de la entidad propietaria que la entrada llena con el
    mismo nombre: un descuento que no se envia vale 0, como la venta que nace sin descuento.
    Acepta el PIM como modelo o como diccionario. None si no hay predeterminado.
    """
    def leer(objeto: Any, campo: str) -> Any:
        valor = objeto.get(campo) if isinstance(objeto, dict) else getattr(objeto, campo, None)
        return getattr(valor, "value", valor)

    if leer(operacion, "naturaleza") != "creacion":
        return None
    parametro = next((e for e in leer(operacion, "entradas") or [] if leer(e, "nombre") == entrada), None)
    if parametro is None or leer(parametro, "obligatorio") or leer(parametro, "tipo_logico") == "lista":
        return None
    propia = next(
        (e for e in leer(pim, "entidades") or [] if leer(e, "identificador") == leer(operacion, "entidad_propietaria")),
        None,
    )
    atributo = next((a for a in leer(propia, "atributos") or [] if leer(a, "nombre") == entrada), None) if propia else None
    valor = leer(atributo, "valor_inicial") if atributo else None
    if valor is None or str(valor).strip().lower() in _VALORES_DEL_SISTEMA:
        return None
    return str(valor)


def _lo_define(entidad: Any, atributo: str) -> bool:
    """Una invariante asigna el atributo sin condicion (self.x = ...), no solo lo usa o lo condiciona."""
    return any(
        re.match(rf"\s*self\.{re.escape(atributo)}\s*=(?!=)", i.ocl or "") and " implies " not in (i.ocl or "")
        for i in entidad.invariantes
    )


def _valores_de_una_disyuncion(ocl: str | None, nombre: str) -> list[str] | None:
    """Los literales de `x = 2 or x = 3` (con o sin parentesis), o None si la condicion es otra cosa."""
    texto = (ocl or "").strip()
    while texto.startswith("(") and texto.endswith(")"):
        texto = texto[1:-1].strip()
    if not texto:
        return None
    valores = []
    for parte in re.split(r"\s+or\s+", texto):
        m = re.fullmatch(rf"\(?\s*{re.escape(nombre)}\s*=\s*('[^']*'|-?\d+(?:\.\d+)?)\s*\)?", parte.strip())
        if not m:
            return None
        valores.append(m.group(1).strip("'"))
    return valores


def _mismo_valor(a: str, b: str) -> bool:
    try:
        return float(a) == float(b)
    except ValueError:
        return a.strip().lower() == b.strip().lower()


# Una entrada cuya descripcion dice que el valor lo pone el sistema (texto sin tildes).
_LO_ASIGNA_EL_SISTEMA = re.compile(
    r"\b(asignad[oa]s?|calculad[oa]s?|generad[oa]s?|puest[oa]s?|numerad[oa]s?)\s+"
    r"(automaticamente\s+)?por\s+el\s+sistema"
    r"|\bel\s+sistema\s+(lo\s+|la\s+|los\s+|las\s+)?(asigna|pone|calcula|genera|numera)\b"
)

# Valor inicial de un entero que el sistema numera (F5 de la primera corrida del OE4): sin el,
# el unico modo de dar valor al numero de una venta era recibirlo como entrada, y el usuario
# lo escribia a mano (se salto de 5 a 100). El PSM lo deriva en una secuencia de PostgreSQL.
CONSECUTIVO = "consecutivo"


def problema_de_valor(valor: str, tipo: TipoLogico, admitidos: list[str]) -> str | None:
    """Por que un valor inicial no es del tipo del atributo, o None si lo es."""
    from datetime import date, datetime
    from decimal import Decimal, InvalidOperation

    try:
        if tipo is TipoLogico.ENTERO and valor != CONSECUTIVO:
            int(valor)
        elif tipo is not TipoLogico.ENTERO and valor == CONSECUTIVO:
            return "es 'consecutivo', que solo aplica a un atributo de tipo 'entero'."
        elif tipo is TipoLogico.DECIMAL:
            Decimal(valor)
        elif tipo is TipoLogico.BOOLEANO and valor.lower() not in ("true", "false"):
            return "debe ser 'true' o 'false'."
        elif tipo is TipoLogico.FECHA and valor != "ahora":
            date.fromisoformat(valor)
        elif tipo is TipoLogico.FECHA_HORA and valor != "ahora":
            datetime.fromisoformat(valor)
        elif tipo is TipoLogico.MES and valor != "ahora" and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", valor):
            return f"'{valor}' no es un mes AAAA-MM (p. ej. '2026-10')."
        elif tipo is TipoLogico.ENUMERACION and admitidos and valor not in admitidos:
            return f"'{valor}' no esta entre los valores admitidos {admitidos}."
        elif tipo in (TipoLogico.REFERENCIA, TipoLogico.LISTA):
            return "no aplica: una referencia o una lista no tiene valor inicial."
    except (ValueError, InvalidOperation):
        return f"'{valor}' no es un valor de tipo '{tipo.value}'."
    return None


# Palabras reservadas de Python: un modulo o un campo con ese nombre no compila.
PALABRAS_RESERVADAS_PYTHON: frozenset[str] = frozenset(
    {
        "and", "as", "assert", "async", "await", "break", "class", "continue", "def",
        "del", "elif", "else", "except", "false", "finally", "for", "from", "global", "if",
        "import", "in", "is", "lambda", "none", "nonlocal", "not", "or", "pass", "raise",
        "return", "true", "try", "while", "with", "yield",
    }
)

# Nombres que no pueden ser atributos, entradas ni campos de resultado: palabras
# reservadas de PostgreSQL (una columna `order` rompe el DDL) y de Python (un campo
# `from` no compila). El PSM se deriva sin LLM (ADR-029), de modo que el problema se
# corrige donde nace. A las ENTIDADES solo se les aplican las de Python: su nombre se
# copia del glosario del CIM y en SQL se usa en plural (`users`, `orders`).
PALABRAS_RESERVADAS: frozenset[str] = PALABRAS_RESERVADAS_PYTHON | frozenset(
    {
        # PostgreSQL (reservadas)
        "all", "analyse", "analyze", "and", "any", "array", "as", "asc", "asymmetric",
        "both", "case", "cast", "check", "collate", "column", "constraint", "create",
        "current_date", "current_role", "current_time", "current_timestamp",
        "current_user", "default", "deferrable", "desc", "distinct", "do", "else", "end",
        "except", "false", "fetch", "for", "foreign", "from", "grant", "group", "having",
        "in", "initially", "intersect", "into", "lateral", "leading", "limit",
        "localtime", "localtimestamp", "not", "null", "offset", "on", "only", "or",
        "order", "placing", "primary", "references", "returning", "select",
        "session_user", "some", "symmetric", "table", "then", "to", "trailing", "true",
        "union", "unique", "user", "using", "variadic", "when", "where", "window", "with",
    }
)


class Naturaleza(str, Enum):
    """Que hace una operacion con su entidad propietaria (ADR-029).

    Es independiente de la plataforma —en UML, una consulta (`isQuery`) o un
    comando—, y de ella se deriva el metodo y la ruta HTTP sin consultar a un modelo.
    """

    CREACION = "creacion"
    CONSULTA = "consulta"
    LISTADO = "listado"
    ACTUALIZACION = "actualizacion"
    ELIMINACION = "eliminacion"
    ACCION = "accion"


class CampoResultado(BaseModel):
    """Campo de lo que una operacion devuelve, cuando no es la entidad tal cual."""

    nombre: str = Field(pattern=PATRON_IDENTIFICADOR, description="Nombre en snake_case.")
    tipo_logico: TipoLogico = Field(description="Tipo escalar: entero, decimal, texto, fecha...")
    descripcion: str = Field(min_length=5, description="Que es o como se calcula.")

    @model_validator(mode="after")
    def _escalar(self) -> CampoResultado:
        if self.tipo_logico is TipoLogico.LISTA:
            raise ValueError(
                f"El campo de resultado '{self.nombre}' no puede ser una lista: cada "
                "elemento del resultado es un objeto con campos escalares. Si devuelve "
                "varios, marca salida_es_coleccion."
            )
        return self


class Condicion(BaseModel):
    """Pre o postcondicion: el texto para el humano y el OCL para el validador (ADR-022)."""

    texto: str = Field(
        min_length=5, description="La condicion en espanol, legible para el dueno del negocio."
    )
    ocl: str | None = Field(
        default=None,
        description=(
            "La misma condicion en el subconjunto de OCL, sobre las entidades, atributos "
            "y entradas del PIM. Ej: self.status = 'emitida', o "
            "lines->forAll(l | l.quantity > 0). 'ahora' es el momento de la operacion (fecha y "
            "hora): self.voided_at = ahora, o b.expiry_date > ahora. Nulo solo si no es "
            "expresable sobre el modelo (por ejemplo, quien ejecuta la operacion)."
        ),
    )


class Invariante(BaseModel):
    """Restriccion que toda instancia cumple siempre, trazada a una regla del CIM."""

    origen_cim: str = Field(
        pattern=PATRON_REGLA,
        description="Regla de negocio del CIM (RN-01) que esta invariante formaliza.",
    )
    texto: str = Field(min_length=5, description="La invariante en espanol.")
    ocl: str = Field(
        min_length=3,
        description=(
            "La invariante en OCL, con 'self' como la instancia de la entidad. "
            "Ej: self.stock_quantity >= 0"
        ),
    )


def _como_condicion(valor: Any) -> Any:
    """Una condicion escrita como texto suelto (artefactos anteriores a OCL) es texto sin OCL."""
    return {"texto": valor, "ocl": None} if isinstance(valor, str) else valor


def texto_condicion(condicion: Any) -> str:
    """La condicion en una linea, con su OCL si lo tiene: para docstrings y prompts."""
    if isinstance(condicion, str):
        return condicion
    texto = str(condicion.get("texto", "")).strip()
    ocl = str(condicion.get("ocl") or "").strip()
    return f"{texto} [OCL: {ocl}]" if ocl else texto


class EntidadLogica(BaseModel):
    """Concepto del dominio con identidad propia y estado persistente."""

    identificador: str = Field(
        pattern=PATRON_IDENTIFICADOR,
        description=(
            "DEBE ser exactamente un 'identificador' del glosario del CIM, sin "
            "traducir, sin pluralizar y sin modificar. Ej: si el glosario define "
            "'invoice', la entidad se llama 'invoice'."
        ),
    )
    descripcion: str = Field(
        min_length=15, description="Que representa la entidad en el sistema."
    )
    atributos: list[Atributo] = Field(
        min_length=1, description="Propiedades de la entidad."
    )
    identificador_natural: list[str] = Field(
        default_factory=list,
        description=(
            "Nombres de los atributos que identifican una instancia de forma "
            "unica en el negocio, si existen. Ej: ['invoice_number']."
        ),
    )
    invariantes: list[Invariante] = Field(
        default_factory=list,
        description=(
            "Reglas de negocio de tipo restriccion o validacion que la entidad cumple "
            "siempre, en OCL. Ej: existencia no negativa, total igual a la suma de lineas."
        ),
    )

    @model_validator(mode="after")
    def _coherencia_interna(self) -> EntidadLogica:
        colecciones = sorted(
            a.nombre for a in self.atributos if a.tipo_logico is TipoLogico.LISTA
        )
        if colecciones:
            raise ValueError(
                f"Los atributos {colecciones} de '{self.identificador}' son de tipo "
                "'lista', que solo se admite en las entradas de una operacion. Tienes "
                "dos salidas: si la coleccion se guarda, modelala como una relacion "
                "uno_a_muchos hacia la entidad de sus elementos y quita el atributo; "
                "si es un valor que se calcula al consultar (un ranking, un total, un "
                "conteo), no es un atributo persistente: quitalo del modelo y dejalo "
                "como resultado de la operacion que lo produce."
            )

        nombres = [atributo.nombre for atributo in self.atributos]
        duplicados = sorted({n for n in nombres if nombres.count(n) > 1})
        if duplicados:
            raise ValueError(
                f"La entidad '{self.identificador}' tiene atributos duplicados: "
                f"{duplicados}."
            )

        # Que el identificador natural cite atributos existentes lo revisa la regla del PIM
        # `_identificadores_naturales_existen`: aqui ocultaba las demas reglas (lote M6v2f).
        for atributo in self.atributos:
            if atributo.tipo_logico is TipoLogico.ENUMERACION and not atributo.valores_admitidos:
                raise ValueError(
                    f"El atributo '{self.identificador}.{atributo.nombre}' es de "
                    "tipo 'enumeracion' pero no declara 'valores_admitidos'."
                )
        return self


class Relacion(BaseModel):
    """Asociacion entre dos entidades logicas."""

    identificador: str = Field(
        pattern=PATRON_RELACION, description="Identificador con formato 'REL-01'."
    )
    origen: str = Field(
        pattern=PATRON_IDENTIFICADOR,
        description="Identificador de la entidad de origen, ya declarada.",
    )
    destino: str = Field(
        pattern=PATRON_IDENTIFICADOR,
        description="Identificador de la entidad de destino, ya declarada.",
    )
    cardinalidad: Cardinalidad = Field(description="Multiplicidad de la relacion.")
    obligatoria: bool = Field(
        description="True si la entidad de origen no puede existir sin la relacion."
    )
    descripcion: str = Field(
        min_length=10, description="Que significa la relacion en el negocio."
    )


class Coincidencia(str, Enum):
    """Como filtra un listado la entrada de texto con el atributo del mismo nombre (M6a).

    En el gimnasio, «buscar por nombre, o parte del nombre» se modelo con `c.full_name =
    full_name`, y la busqueda solo encontraba el nombre completo y exacto. OCL 2.4 no
    tiene una operacion de cadena para «contiene» en el subconjunto del ADR-022, asi que
    la intencion se declara aqui y la plantilla del listado la materializa.
    """

    EXACTA = "exacta"
    CONTIENE = "contiene"


class ParametroOperacion(BaseModel):
    """Dato de entrada de una operacion de dominio."""

    nombre: str = Field(pattern=PATRON_IDENTIFICADOR, description="Nombre en snake_case.")
    tipo_logico: TipoLogico = Field(description="Tipo independiente de plataforma.")
    tipo_elemento: str | None = Field(
        default=None,
        description=(
            "OBLIGATORIO si tipo_logico es 'lista', nulo en los demas casos. Tipo de "
            "cada elemento: el identificador de una entidad del PIM (cada elemento "
            "trae sus atributos) o un tipo escalar (texto, entero, decimal, booleano, "
            "fecha, fecha_hora, referencia). Ej: las lineas de una venta son una "
            "'lista' con tipo_elemento 'sale_line'."
        ),
    )
    obligatorio: bool = Field(description="True si el parametro es requerido.")
    descripcion: str = Field(min_length=5, description="Que representa el parametro.")
    coincidencia: Coincidencia | None = Field(
        default=None,
        description=(
            "Solo en una entrada de texto de un LISTADO que se llama como un atributo de la "
            "entidad y la filtra: 'contiene' si busca por parte del texto, sin distinguir "
            "mayusculas (buscar 'ana' encuentra 'Mariana'); en ese caso no escribas la igualdad "
            "en el OCL: si el listado no tiene otro filtro, su postcondicion es 'true'. Nulo (o "
            "'exacta') si el valor debe ser igual."
        ),
    )

    @model_validator(mode="after")
    def _elemento_de_la_lista(self) -> ParametroOperacion:
        if self.coincidencia is Coincidencia.CONTIENE and self.tipo_logico is not TipoLogico.TEXTO:
            raise ValueError(
                f"El parametro '{self.nombre}' declara coincidencia 'contiene' sin ser de tipo "
                "'texto': solo un texto se busca por una parte."
            )
        if self.tipo_logico is TipoLogico.LISTA and not self.tipo_elemento:
            raise ValueError(
                f"El parametro '{self.nombre}' es de tipo 'lista' pero no declara "
                "'tipo_elemento' (una entidad del PIM o un tipo escalar)."
            )
        if self.tipo_logico is not TipoLogico.LISTA and self.tipo_elemento:
            raise ValueError(
                f"El parametro '{self.nombre}' declara 'tipo_elemento' sin ser de tipo "
                "'lista'. Dejalo nulo o cambia su tipo_logico a 'lista'."
            )
        return self


class OperacionDominio(BaseModel):
    """Comportamiento del sistema, formalizado a partir de una historia del CIM.

    No es un caso de uso nuevo: es la formalizacion de una intencion que el CIM ya
    expreso como historia de usuario. De ahi que `origen_cim` sea obligatorio.
    """

    identificador: str = Field(
        pattern=PATRON_OPERACION, description="Identificador con formato 'OP-01'."
    )
    nombre: str = Field(
        pattern=PATRON_IDENTIFICADOR,
        description="Nombre de la operacion en ingles, snake_case. Ej: 'register_sale'.",
    )
    origen_cim: str = Field(
        pattern=PATRON_HISTORIA,
        description=(
            "OBLIGATORIO. Identificador de la historia de usuario del CIM que esta "
            "operacion formaliza. Ej: 'HU-03'. No inventar operaciones sin origen."
        ),
    )
    # C5 (ADR-036): la misma accion contada en otras historias, p. ej. para otro actor.
    # Asi una operacion no se duplica por actor; sus permisos suman los de todas.
    otras_historias: list[str] = Field(
        default_factory=list,
        description=(
            "Otras historias del CIM que esta misma operacion realiza (la misma accion "
            "pedida por otro actor). Vacio en general."
        ),
    )
    entidad_propietaria: str = Field(
        pattern=PATRON_IDENTIFICADOR,
        description="Entidad declarada sobre la que la operacion actua principalmente.",
    )
    descripcion: str = Field(
        min_length=15, description="Que hace la operacion, en espanol."
    )
    entradas: list[ParametroOperacion] = Field(
        default_factory=list, description="Datos que la operacion recibe."
    )
    salida: str = Field(
        min_length=3,
        description="Que devuelve la operacion, descrito en terminos logicos.",
    )
    salida_es_coleccion: bool = Field(
        default=False,
        description=(
            "True si la operacion devuelve VARIOS elementos (un listado, una busqueda, "
            "las franjas disponibles de un dia). False si devuelve uno solo. Determina "
            "si la ruta responde con una lista o con un objeto."
        ),
    )
    # Desde R2-F2 (ADR-029). Opcionales para que los PIM anteriores sigan validando:
    # sin naturaleza, el PSM la infiere del nombre; sin resultado, la operacion
    # devuelve la entidad propietaria con todos sus campos.
    naturaleza: Naturaleza | None = Field(
        default=None,
        description=(
            "Que hace la operacion con su entidad propietaria: 'creacion' (da de alta "
            "una instancia), 'consulta' (lee una), 'listado' (lee varias), "
            "'actualizacion' (modifica datos de una), 'eliminacion' (la borra o la "
            "anula) o 'accion' (cualquier otra cosa: calcular, autorizar, validar)."
        ),
    )
    resultado: list[CampoResultado] = Field(
        default_factory=list,
        description=(
            "Campos que devuelve la operacion, con su tipo, SOLO si no devuelve la "
            "entidad propietaria tal cual: un total, un resumen, una disponibilidad. "
            "Vacio si devuelve la entidad (todos sus atributos). Un informe por grupo («cuanto "
            "le compramos a cada proveedor») es un listado de la entidad del grupo: "
            "entidad_propietaria 'supplier', los campos del grupo con el nombre de su atributo "
            "('company_name', no 'supplier_name') y cada total definido por fila: "
            "result->forAll(r | r.purchased_amount = purchase.allInstances()->select(p | "
            "p.supplier.company_name = r.company_name ...)->collect(p | p.total)->sum())."
        ),
    )
    precondiciones: list[Condicion] = Field(
        min_length=1,
        description="Condiciones que deben cumplirse ANTES de ejecutar la operacion.",
    )
    postcondiciones: list[Condicion] = Field(
        min_length=1,
        description=(
            "Estado del sistema DESPUES de ejecutar la operacion con exito. En OCL puede "
            "usar 'result' y el valor previo de un atributo con '@pre'."
        ),
    )

    @field_validator("precondiciones", "postcondiciones", mode="before")
    @classmethod
    def _textos_sueltos(cls, valor: Any) -> Any:
        return [_como_condicion(v) for v in valor] if isinstance(valor, list) else valor


class PIMArtifact(BaseModel):
    """Modelo Independiente de la Plataforma completo."""

    resumen: str = Field(
        min_length=40,
        description="Sintesis del modelo logico del sistema, en espanol.",
    )
    entidades: list[EntidadLogica] = Field(
        min_length=2, description="Entidades del dominio con identidad propia."
    )
    relaciones: list[Relacion] = Field(
        min_length=1, description="Asociaciones entre entidades."
    )
    operaciones: list[OperacionDominio] = Field(
        min_length=3,
        description="Operaciones de dominio, una o mas por cada historia del CIM.",
    )

    # ----------------------------------------------------------------------
    # Coherencia interna
    # ----------------------------------------------------------------------

    def _identificadores_unicos(self) -> PIMArtifact:
        for campo, elementos in (
            ("entidades", self.entidades),
            ("relaciones", self.relaciones),
            ("operaciones", self.operaciones),
        ):
            vistos: list[str] = [e.identificador for e in elementos]
            duplicados = sorted({v for v in vistos if vistos.count(v) > 1})
            if duplicados:
                raise ValueError(
                    f"La seccion '{campo}' tiene identificadores duplicados: "
                    f"{duplicados}. Cada elemento debe tener uno unico."
                )
        return self

    def _referencias_a_entidades_existen(self) -> PIMArtifact:
        """Relaciones y operaciones solo pueden apuntar a entidades declaradas."""
        declaradas = {entidad.identificador for entidad in self.entidades}

        problemas: list[str] = []
        for relacion in self.relaciones:
            for extremo, valor in (("origen", relacion.origen), ("destino", relacion.destino)):
                if valor not in declaradas:
                    problemas.append(f"{relacion.identificador}.{extremo} -> '{valor}'")
        for operacion in self.operaciones:
            if operacion.entidad_propietaria not in declaradas:
                problemas.append(
                    f"{operacion.identificador}.entidad_propietaria -> "
                    f"'{operacion.entidad_propietaria}'"
                )
            for entrada in operacion.entradas:
                elemento = entrada.tipo_elemento
                if elemento and elemento not in TIPOS_ESCALARES and elemento not in declaradas:
                    problemas.append(
                        f"{operacion.identificador}.{entrada.nombre}.tipo_elemento -> "
                        f"'{elemento}' (ni entidad ni tipo escalar "
                        f"{sorted(TIPOS_ESCALARES)})"
                    )

        if problemas:
            raise ValueError(
                f"Estas referencias apuntan a entidades inexistentes: {problemas}. "
                f"Entidades declaradas: {sorted(declaradas)}."
            )
        return self

    def _nombres_derivables(self) -> PIMArtifact:
        """Los nombres del PIM deben servir tal cual en SQL y en Python (ADR-029)."""
        problemas: list[str] = []
        for entidad in self.entidades:
            if entidad.identificador in PALABRAS_RESERVADAS_PYTHON:
                problemas.append(f"entidad '{entidad.identificador}'")
            problemas += [
                f"atributo '{entidad.identificador}.{a.nombre}'"
                for a in entidad.atributos
                if a.nombre in PALABRAS_RESERVADAS
            ]
        for operacion in self.operaciones:
            problemas += [
                f"entrada '{e.nombre}' de {operacion.identificador}"
                for e in operacion.entradas
                if e.nombre in PALABRAS_RESERVADAS
            ]
            nombres = [c.nombre for c in operacion.resultado]
            problemas += [
                f"resultado '{n}' de {operacion.identificador}"
                for n in sorted(set(nombres))
                if n in PALABRAS_RESERVADAS
            ]
            repetidos = sorted({n for n in nombres if nombres.count(n) > 1})
            if repetidos:
                raise ValueError(
                    f"El resultado de {operacion.identificador} repite campos: {repetidos}."
                )
        # 'id' es la clave interna que pone la plataforma: un codigo del negocio con ese
        # nombre la pisa en las respuestas y los clientes reciben un texto como identificador.
        clave = (TipoLogico.ENTERO, TipoLogico.REFERENCIA)
        codigos = [
            f"atributo '{entidad.identificador}.id'"
            for entidad in self.entidades
            for a in entidad.atributos
            if a.nombre == "id" and a.tipo_logico not in clave
        ] + [
            f"entrada 'id' de {operacion.identificador}"
            for operacion in self.operaciones
            for e in operacion.entradas
            if e.nombre == "id" and e.tipo_logico not in clave
        ]
        if codigos:
            raise ValueError(
                f"'id' es el identificador interno que asigna la plataforma y solo puede ser "
                f"entero o referencia: {codigos}. Si el negocio tiene un codigo propio, llamalo "
                "'code' o 'sku' y declaralo en 'identificador_natural'."
            )
        if problemas:
            raise ValueError(
                f"Estos nombres son palabras reservadas de SQL o de Python y no pueden "
                f"usarse: {problemas}. Renombra esos atributos, entradas o campos con un "
                "termino mas especifico (p. ej. 'order' -> 'sort_order', 'from' -> 'start_date')."
            )
        return self

    def _entidades_conectadas(self) -> PIMArtifact:
        """Toda entidad debe participar en al menos una relacion u operacion."""
        usadas: set[str] = {operacion.entidad_propietaria for operacion in self.operaciones}
        for relacion in self.relaciones:
            usadas.update({relacion.origen, relacion.destino})

        aisladas = sorted({e.identificador for e in self.entidades} - usadas)
        if aisladas:
            raise ValueError(
                f"Estas entidades no participan en ninguna relacion ni operacion: "
                f"{aisladas}. Relacionalas con el resto del modelo o eliminalas."
            )
        return self

    def _altas_completas(self) -> PIMArtifact:
        """Un alta debe dar valor a cada atributo obligatorio de la entidad que crea (C2)."""
        entidades = {e.identificador: e for e in self.entidades}
        problemas: list[str] = []
        textos: list[str] = []
        for operacion in self.operaciones:
            entidad = entidades.get(operacion.entidad_propietaria)
            if operacion.naturaleza is not Naturaleza.CREACION or entidad is None:
                continue
            en_texto = [c.texto for c in operacion.postcondiciones if not (c.ocl or "").strip()]
            if en_texto:
                # Si ninguna postcondicion esta en OCL (PIM anterior a ADR-022), se admite.
                if any((c.ocl or "").strip() for c in operacion.postcondiciones):
                    textos.append(f"- {operacion.identificador} ({operacion.nombre}): {en_texto}")
                continue
            ocl = " ".join(
                c.ocl or "" for c in operacion.postcondiciones
            ) + " " + " ".join(i.ocl or "" for i in entidad.invariantes)
            entradas = {e.nombre for e in operacion.entradas}
            # R4: el atributo debe asignarse (self.x = ...), no solo aparecer: la proforma usaba
            # self.vat_amount en el total sin calcularlo nunca y el alta fallaba con un 500.
            posteriores = " ".join(c.ocl or "" for c in operacion.postcondiciones)
            sin_valor = [
                a.nombre for a in entidad.atributos
                if a.obligatorio and a.valor_inicial in (None, "")
                and a.nombre not in entradas
                and not re.search(rf"\bself\.{re.escape(a.nombre)}\s*=(?!=)", posteriores)
                and not re.search(rf"\b\w+\.{re.escape(a.nombre)}\s*=(?!=)", posteriores)
                and not _lo_define(entidad, a.nombre)
            ]
            if sin_valor:
                problemas.append(f"- {operacion.identificador} ({operacion.nombre}) crea '{entidad.identificador}' sin dar valor a {sin_valor}")
            # M5b (medio c1): `customer_id <> null implies self.buyer_name = ...` y nada mas: sin
            # cliente, el atributo obligatorio queda nulo y el alta falla (NOT NULL).
            invariantes = " ".join(i.ocl or "" for i in entidad.invariantes)
            # R4: `nota_venta implies self.vat_amount = 0` con valor_inicial '0' y nada mas: el caso
            # condicionado repite el valor inicial, asi que el otro caso (el IVA de la factura) se olvido.
            for atributo in entidad.atributos:
                if atributo.valor_inicial in (None, "") or atributo.nombre in entradas:
                    continue
                patron = rf"\bself\.{re.escape(atributo.nombre)}\s*=(?!=)"
                asignaciones = [c.ocl or "" for c in operacion.postcondiciones if re.search(patron, c.ocl or "")]
                if len(asignaciones) != 1 or " implies " not in asignaciones[0] or _lo_define(entidad, atributo.nombre):
                    continue
                valor = re.search(rf"\bself\.{re.escape(atributo.nombre)}\s*=\s*('[^']*'|-?\d+(?:\.\d+)?)\s*\)?\s*$", asignaciones[0])
                if valor and _mismo_valor(valor.group(1).strip("'"), str(atributo.valor_inicial)):
                    problemas.append(
                        f"- {operacion.identificador} ({operacion.nombre}) solo dice que '{atributo.nombre}' vale "
                        f"{atributo.valor_inicial} en un caso ({asignaciones[0]}), que ya es su valor_inicial: el otro "
                        f"caso no se calcula. Escribelo con la condicion contraria (p. ej. self.document_type <> "
                        f"'nota_venta' implies self.{atributo.nombre} = ...)"
                    )
            # R4: una compra con lineas y total 0.00: el total de la cabecera solo tenia valor_inicial '0'
            # y ninguna condicion lo calculaba a partir de sus lineas.
            if any(e.tipo_logico is TipoLogico.LISTA and e.tipo_elemento for e in operacion.entradas):
                for atributo in entidad.atributos:
                    if (
                        re.search(r"(^|_)(sub)?total($|_)", atributo.nombre)
                        and atributo.nombre not in entradas
                        and not re.search(rf"\bself\.{re.escape(atributo.nombre)}\s*=(?!=)", ocl)
                        # Si otra operacion de la entidad lo calcula (calculate_sale_totals), es su diseno.
                        and not any(
                            re.search(rf"\bself\.{re.escape(atributo.nombre)}\s*=(?!=)", c.ocl or "")
                            for o in self.operaciones if o.entidad_propietaria == entidad.identificador
                            for c in o.postcondiciones
                        )
                    ):
                        problemas.append(
                            f"- {operacion.identificador} ({operacion.nombre}) registra '{entidad.identificador}' con "
                            f"sus lineas pero no calcula '{atributo.nombre}': queda en "
                            f"{atributo.valor_inicial or 'nulo'}. Escribelo a partir de las lineas (p. ej. "
                            f"self.{atributo.nombre} = lines->collect(l | l.line_amount)->sum())"
                        )
                # R4: la proforma calculaba total = subtotal - descuento + vat_amount, pero nadie calculaba
                # vat_amount: se usa en un calculo y solo tiene su valor_inicial (o nada).
                propios = {a.nombre for a in entidad.atributos}
                definiciones = [c.ocl or "" for c in operacion.postcondiciones] + [i.ocl or "" for i in entidad.invariantes]
                asignados = {
                    m.group(1) for d in definiciones for m in re.finditer(r"\bself\.(\w+)\s*=(?!=)", d)
                }
                usados = {
                    u for d in definiciones
                    for m in re.finditer(r"\bself\.\w+\s*=(?!=)(.*?)(?=\bself\.\w+\s*=(?!=)|$)", d)
                    for u in re.findall(r"\bself\.(\w+)\b", m.group(1))
                }
                en_otras = {
                    m.group(1) for o in self.operaciones
                    if o.entidad_propietaria == entidad.identificador and o is not operacion
                    for c in o.postcondiciones for m in re.finditer(r"\bself\.(\w+)\s*=(?!=)", c.ocl or "")
                }
                for nombre in sorted((usados & propios) - asignados - entradas - en_otras):
                    problemas.append(
                        f"- {operacion.identificador} ({operacion.nombre}) usa '{nombre}' para calcular otro valor de "
                        f"'{entidad.identificador}', pero nada lo calcula. Escribe su calculo (p. ej. self.{nombre} = "
                        "lines->collect(l | ...)->sum())"
                    )
            for atributo in entidad.atributos:
                if not atributo.obligatorio or atributo.valor_inicial not in (None, "") or atributo.nombre in entradas:
                    continue
                patron = rf"\bself\.{re.escape(atributo.nombre)}\s*="
                asignaciones = [c.ocl or "" for c in operacion.postcondiciones if re.search(patron, c.ocl or "")]
                # R4: una invariante lo cubre solo si lo define (self.x = ...), no si lo usa en otra
                # cuenta (self.total = ... + self.vat_amount): asi quedaba sin IVA la factura.
                if (
                    len(asignaciones) == 1 and " implies " in asignaciones[0] and " else " not in asignaciones[0]
                    and not _lo_define(entidad, atributo.nombre)
                ):
                    problemas.append(
                        f"- {operacion.identificador} ({operacion.nombre}) da valor a '{atributo.nombre}' solo si "
                        f"se cumple una condicion ({asignaciones[0]}); en el otro caso queda sin valor. Escribe "
                        "tambien el otro caso (p. ej. customer_id = null implies self.buyer_name = 'Consumidor "
                        "final'), dale 'valor_inicial' o marca el atributo con obligatorio false"
                    )
        mensajes = []
        if problemas:
            mensajes.append(
                "Estas altas dejan atributos obligatorios sin valor:\n"
                + "\n".join(problemas)
                + "\nPara cada uno: recibelo como entrada, dale 'valor_inicial', asignalo en una "
                "postcondicion (self.x = ...) o, si se conoce despues del alta (lo fija otra "
                "operacion), marca el atributo con obligatorio false."
            )
        if textos:
            mensajes.append(
                "Estas altas tienen postcondiciones sin OCL:\n"
                + "\n".join(textos)
                + "\nEn un alta cada postcondicion dice que valor queda en la fila nueva: escribela "
                "en OCL (self.x = ...). Si describe un valor que ya cubre 'valor_inicial' (la fecha "
                "y hora del alta, el estado inicial), quitala: no hace falta."
            )
        if mensajes:
            raise ValueError("\n".join(mensajes))
        return self

    def _sin_credenciales(self) -> PIMArtifact:
        """El PIM modela personas, no cuentas: contrasenas e inicio de sesion son de la plataforma (ADR-054)."""
        problemas: list[str] = []
        for entidad in self.entidades:
            de_credencial = [a.nombre for a in entidad.atributos if _ES_CREDENCIAL.search(a.nombre)]
            if de_credencial:
                problemas.append(f"- la entidad '{entidad.identificador}' guarda credenciales: {de_credencial}")
        for operacion in self.operaciones:
            if _ES_INICIO_DE_SESION.search(operacion.nombre):
                # Su historia (ingresar con usuario y clave) la cubre la plataforma; si no se
                # dice donde va, la regla de trazabilidad pide formalizarla y el agente vuelve
                # a crear la operacion (farmacia M6v2g, tercer intento).
                problemas.append(
                    f"- {operacion.identificador} ({operacion.nombre}) es un inicio o cierre de sesion: borrala y "
                    f"pon su historia {operacion.origen_cim} en 'otras_historias' del alta de la persona (la "
                    "plataforma da el ingreso)"
                )
                continue
            de_credencial = [e.nombre for e in operacion.entradas if _ES_CREDENCIAL.search(e.nombre)]
            if de_credencial:
                problemas.append(f"- {operacion.identificador} ({operacion.nombre}) recibe credenciales: {de_credencial}")
        if problemas:
            raise ValueError(
                "El acceso lo pone la plataforma, no el modelo del negocio:\n" + "\n".join(problemas)
                + "\nLa plataforma ya da cuentas con la clave cifrada, el inicio de sesion, el cambio de clave y la "
                "gestion de cuentas del administrador. En el PIM no van contrasenas ni operaciones de inicio de "
                "sesion: quitalas. Si el negocio registra a sus empleados, modela a la persona sin credenciales "
                "(p. ej. full_name, username, active) con su alta; si su historia era «crear usuarios», esa alta "
                "la formaliza."
            )
        return self

    def _referencias_con_origen(self) -> PIMArtifact:
        """Cada referencia obligatoria de una fila que la operacion crea debe tener de donde salir."""
        from services.ocl.sintaxis import Coleccion, ErrorOCL, Navegacion, Unaria, Variable, analizar
        from services.transformaciones.ocl_a_python import entidad_de_todas
        from services.transformaciones.pim_a_psm import claves_foraneas

        pim = self.model_dump(mode="json")
        claves = claves_foraneas(pim)
        naturales = {e.identificador: set(e.identificador_natural) for e in self.entidades}

        def recorridas(nodo: Any, alta: bool, negado: bool = False) -> list[tuple[str, Any, str]]:
            """(entidad, argumento, iterador) de cada fila de otra entidad que se deja creada."""
            if isinstance(nodo, Unaria) and nodo.operador == "not":
                negado = True
            encontradas = []
            if isinstance(nodo, Coleccion) and not negado and nodo.iterador and nodo.argumento is not None:
                entidad = entidad_de_todas(nodo.origen)
                if entidad and nodo.operacion == "exists" and not (
                    # `E.allInstances()->exists(e | e = x)`: solo dice que la instancia existe.
                    any(isinstance(lado, Variable) and lado.nombre == nodo.iterador
                        for lado in (getattr(nodo.argumento, "izquierda", None), getattr(nodo.argumento, "derecha", None)))
                ):
                    encontradas.append((entidad, nodo.argumento, nodo.iterador))
                elif entidad and alta and nodo.operacion == "select" and any(
                    isinstance(n, Variable) and n.nombre == "self" for n in _nodos(nodo.argumento)
                ):
                    encontradas.append((entidad, nodo.argumento, nodo.iterador))
            hijos = [getattr(nodo, f) for f in ("origen", "argumento", "izquierda", "derecha", "operando") if hasattr(nodo, f)]
            return encontradas + [e for h in hijos for e in recorridas(h, alta, negado)]

        problemas: list[str] = []
        for operacion in self.operaciones:
            if operacion.naturaleza in (Naturaleza.CONSULTA, Naturaleza.LISTADO):
                continue
            propia = operacion.entidad_propietaria
            alta = operacion.naturaleza is Naturaleza.CREACION
            entradas = {e.nombre for e in operacion.entradas}
            listas = {e.tipo_elemento for e in operacion.entradas if e.tipo_logico is TipoLogico.LISTA and e.tipo_elemento}
            # Las filas que llegan por referencia (`sale_id`): lo que ellas referencian tambien llega.
            referidas = {n[:-3] for n in entradas if n.endswith("_id") and n[:-3] in claves}
            creadas: dict[str, set[str]] = {}  # entidad -> nombres que la postcondicion fija
            if operacion.naturaleza is Naturaleza.CREACION:
                creadas[propia] = {
                    n.nombre for c in operacion.postcondiciones if (c.ocl or "").strip()
                    for n in _nodos(_analizar_o_nada(c.ocl, analizar, ErrorOCL))
                    if isinstance(n, Navegacion) and isinstance(n.origen, Variable) and n.origen.nombre == "self"
                }
            for condicion in operacion.postcondiciones:
                arbol = _analizar_o_nada(condicion.ocl, analizar, ErrorOCL)
                for entidad, argumento, iterador in recorridas(arbol, alta):
                    if entidad == propia and operacion.naturaleza is Naturaleza.CREACION:
                        continue  # la instancia nueva
                    creadas.setdefault(entidad, set()).update(
                        n.nombre for n in _nodos(argumento)
                        if isinstance(n, Navegacion) and isinstance(n.origen, Variable) and n.origen.nombre == iterador
                    )
            for entidad, fijadas in creadas.items():
                for destino, (columna, obligatoria) in (claves.get(entidad) or {}).items():
                    tiene_origen = (
                        not obligatoria
                        or destino in (propia, entidad)
                        or destino in creadas
                        or {destino, f"{destino}_id", f"{destino}_ids", columna} & entradas
                        or destino in listas
                        or any(destino in (claves.get(lista) or {}) for lista in listas | referidas)
                        or any(n in entradas or f"{destino}_{n}" in entradas for n in naturales.get(destino, ()))
                        or {destino, columna} & fijadas
                    )
                    if not tiene_origen:
                        problemas.append(
                            f"- {operacion.identificador} ({operacion.nombre}) crea '{entidad}', que exige "
                            f"un '{destino}' ({columna}), pero la operacion no lo recibe ni lo fija"
                        )
        if problemas:
            raise ValueError(
                "Estas operaciones crean filas con una referencia obligatoria que nadie les da:\n"
                + "\n".join(dict.fromkeys(problemas))
                + "\nUna referencia obligatoria tiene que salir de algun lado: recibela como entrada "
                "(p. ej. staff_member_id) y fijala en la postcondicion que crea la fila "
                "(m.staff_member = staff_member_id), o hazla opcional si de verdad puede faltar. Si es "
                "quien hace la accion (el empleado que registra), recibela como entrada: cuando su actor "
                "esta registrado como esa entidad, la aplicacion la toma de la sesion. No la deduzcas "
                "eligiendo un registro cualquiera."
            )
        return self

    def _acumulados_con_pre(self) -> PIMArtifact:
        """Una postcondicion `x = x + q` sin `@pre` es una contradiccion: ambos lados valen lo mismo."""
        from services.ocl.sintaxis import Binaria, ErrorOCL, Navegacion, analizar

        problemas = []
        for operacion in self.operaciones:
            for indice, condicion in enumerate(operacion.postcondiciones, start=1):
                for nodo in _nodos(_analizar_o_nada(condicion.ocl, analizar, ErrorOCL)):
                    if not (isinstance(nodo, Binaria) and nodo.operador == "=" and isinstance(nodo.izquierda, Navegacion)):
                        continue
                    suma = nodo.derecha
                    if (
                        not nodo.izquierda.pre
                        and isinstance(suma, Binaria) and suma.operador in ("+", "-")
                        and nodo.izquierda in (suma.izquierda, suma.derecha)
                    ):
                        atributo = nodo.izquierda.nombre
                        problemas.append(
                            f"- postcondicion {indice} de {operacion.identificador} ({operacion.nombre}): "
                            f"'{atributo}' aparece igual a si mismo {suma.operador} algo; el de la derecha "
                            f"tiene que ser el valor anterior: ...{atributo}@pre {suma.operador} ..."
                        )
                        break
        if problemas:
            raise ValueError(
                "Estas postcondiciones se contradicen (sin @pre, los dos lados son el valor final):\n"
                + "\n".join(problemas)
            )
        return self

    def _identificadores_naturales_existen(self) -> PIMArtifact:
        """El identificador natural de cada entidad usa atributos que existen."""
        problemas = []
        for entidad in self.entidades:
            nombres = {a.nombre for a in entidad.atributos}
            ausentes = sorted(set(entidad.identificador_natural) - nombres)
            if ausentes:
                roles = sorted(a for a in ausentes if a in {e.identificador for e in self.entidades})
                aviso = (
                    f" {roles} es una referencia, no un atributo: el identificador natural tiene que "
                    "ser unico por si solo (p. ej. un codigo propio)."
                    if roles else ""
                )
                problemas.append(
                    f"- '{entidad.identificador}' cita {ausentes}; sus atributos son {sorted(nombres)}.{aviso}"
                )
        if problemas:
            raise ValueError(
                "Estos identificadores naturales citan atributos que no existen en su entidad:\n" + "\n".join(problemas)
            )
        return self

    def _referencias_coherentes(self) -> PIMArtifact:
        """Dos referencias que el cliente envia y que se implican deben coincidir."""
        from services.transformaciones.pim_a_psm import claves_foraneas

        pim = self.model_dump(mode="json")
        claves = claves_foraneas(pim)
        ocl = "\n".join(
            [i.ocl for e in self.entidades for i in e.invariantes]
            + [c.ocl or "" for o in self.operaciones for c in [*o.precondiciones, *o.postcondiciones]]
        )
        problemas: list[str] = []
        for operacion in self.operaciones:
            propia = operacion.entidad_propietaria
            nombres = {e.nombre for e in operacion.entradas}
            grupos = [
                (e.nombre, e.tipo_elemento, set(claves[e.tipo_elemento]) - {propia})
                for e in operacion.entradas
                if e.tipo_logico is TipoLogico.LISTA and e.tipo_elemento in claves
            ]
            grupos.append((None, propia, {d for d in claves.get(propia) or {} if {d, f"{d}_id"} & nombres}))
            for entrada, fila, enviadas in grupos:
                for intermedia in sorted(enviadas):
                    for destino in sorted(enviadas - {intermedia}):
                        if not (claves.get(intermedia) or {}).get(destino, (None, False))[1]:
                            continue
                        if re.search(rf"\.{intermedia}\.{destino}\b", ocl):
                            continue
                        donde = f"cada elemento de '{entrada}' ({fila})" if entrada else f"la '{fila}' que crea"
                        # La precondicion exacta: el agente la copia (lote M6v2f, 21-oct: con la
                        # sugerencia generica no la agrego en tres intentos).
                        exigir = (
                            f"anade la precondicion {entrada}->forAll(l | l.{intermedia}.{destino} = l.{destino})"
                            if entrada
                            else f"anade una precondicion que exija que el '{intermedia}' recibido sea de ese '{destino}'"
                        )
                        problemas.append(
                            f"- {operacion.identificador} ({operacion.nombre}): {donde} trae un '{intermedia}' y un "
                            f"'{destino}', y el '{intermedia}' ya es de un '{destino}'; nada exige que sean el mismo: "
                            f"{exigir}"
                        )
        if problemas:
            raise ValueError(
                "Estas operaciones aceptan referencias que se pueden contradecir:\n"
                + "\n".join(problemas)
                + "\nLo mas simple es anadir esa precondicion tal cual. Otra opcion: si una referencia sale "
                "de la otra, no la pidas y tomala de la que ya la tiene."
            )
        return self

    def _ocl_coherente(self) -> PIMArtifact:
        """Cada expresion OCL debe parsear y nombrar entidades, atributos, roles y entradas que existen (ADR-022)."""
        from services.ocl import contexto_de_invariante, contexto_de_operacion, errores_de

        pim = self.model_dump(mode="json")
        problemas: list[str] = []
        for entidad in pim["entidades"]:
            contexto = contexto_de_invariante(pim, entidad["identificador"])
            for indice, invariante in enumerate(entidad.get("invariantes", []), start=1):
                error = errores_de(invariante["ocl"], contexto)
                if error:
                    problemas.append(
                        f"- invariante {indice} de '{entidad['identificador']}' "
                        f"({invariante['ocl']!r}): {error}"
                    )
        for operacion in pim["operaciones"]:
            for seccion, post in (("precondicion", False), ("postcondicion", True)):
                contexto = contexto_de_operacion(pim, operacion, postcondicion=post)
                for indice, condicion in enumerate(operacion[f"{seccion}es"], start=1):
                    if not condicion.get("ocl"):
                        continue
                    error = errores_de(condicion["ocl"], contexto)
                    if error:
                        problemas.append(
                            f"- {seccion} {indice} de {operacion['identificador']} "
                            f"({condicion['ocl']!r}): {error}"
                        )
        if problemas:
            raise ValueError(
                "Estas expresiones OCL no son validas sobre el modelo:\n"
                + "\n".join(problemas)
                + "\nCorrige cada expresion para que use solo entidades, atributos, roles "
                "(una entidad relacionada, por su identificador) y entradas del PIM. En una "
                "precondicion o postcondicion puedes dejar 'ocl' en null si la condicion no es "
                "expresable sobre el modelo. Una invariante, en cambio, siempre lleva OCL y no "
                "usa '@pre': si la regla habla de un cambio (p. ej. que un valor no cambie), "
                "quitala de las invariantes y escribela como precondicion de la operacion que "
                "haria ese cambio."
            )
        return self

    # ----------------------------------------------------------------------
    # Coherencia con el CIM (trazabilidad hacia atras)
    #
    # El CIM llega por el contexto de validacion y se consulta en modo de solo
    # lectura: el PIM no puede alterarlo. Es la garantia, a nivel de codigo, de
    # que el pipeline es unidireccional.
    # ----------------------------------------------------------------------

    def _invariantes_compatibles_con_las_operaciones(self) -> PIMArtifact:
        """Una invariante no puede impedir una operacion (M4)."""
        problemas: list[str] = []
        for entidad in self.entidades:
            # M5b3 (medio c1, y 8 PIM mas desde C3): «anulada implica fecha de anulacion no
            # nula» y una anulacion que no da valor a esa fecha: el CHECK rechaza toda anulacion.
            for invariante in entidad.invariantes:
                forma = _implicacion_de_no_nulo(invariante.ocl)
                if forma is None:
                    continue
                (a, v), b = forma
                for operacion in self.operaciones:
                    if operacion.entidad_propietaria != entidad.identificador:
                        continue
                    posteriores = [c.ocl for c in operacion.postcondiciones]
                    deja = _valores_propios(posteriores)
                    if (
                        a in deja and deja[a] == v
                        and b not in {e.nombre for e in operacion.entradas}
                        and not any(re.search(rf"\bself\.{re.escape(b)}\s*=", ocl or "") for ocl in posteriores)
                        and not (operacion.naturaleza is Naturaleza.CREACION and any(
                            x.nombre == b and x.valor_inicial not in (None, "") for x in entidad.atributos
                        ))
                    ):
                        problemas.append(
                            f"- {invariante.origen_cim} ({invariante.ocl}) impide {operacion.identificador} "
                            f"({operacion.nombre}), que deja {a} = {v!r} sin dar valor a '{b}': la fila violaria "
                            f"la invariante. Recibe '{b}' como entrada y escribe self.{b} = {b}, o quita la invariante"
                        )
            implicaciones = [
                (i, par)
                for i in entidad.invariantes
                if (par := _implicacion_entre_valores(i.ocl)) is not None
            ]
            if not implicaciones:
                continue
            for operacion in self.operaciones:
                if operacion.entidad_propietaria != entidad.identificador or operacion.naturaleza in (
                    Naturaleza.CREACION, Naturaleza.CONSULTA, Naturaleza.LISTADO, None,
                ):
                    continue
                deja = _valores_propios([c.ocl for c in operacion.postcondiciones])
                exige = _valores_propios([c.ocl for c in operacion.precondiciones], con_negaciones=True)
                for invariante, ((a, v), (b, w)) in implicaciones:
                    if b not in deja or deja[b] == w:
                        continue
                    if a in deja and deja[a] != v:
                        continue
                    if a in exige and exige[a] != v:
                        continue
                    problemas.append(
                        f"- {invariante.origen_cim} ({invariante.ocl}) impide {operacion.identificador} "
                        f"({operacion.nombre}), que deja {b} = {deja[b]!r}: con {a} = {v!r} la fila "
                        "violaria la invariante"
                    )
        if problemas:
            raise ValueError(
                "Estas invariantes contradicen operaciones del propio PIM:\n" + "\n".join(problemas)
                + "\nSi la regla prohibe modificar en cierto estado, no es una invariante: escribela como "
                "precondicion de las operaciones que no se permiten (self.a <> v) y deja fuera las que si "
                "(una anulacion). Si el nuevo valor es valido, incluyelo en la invariante "
                "(self.b = w or self.b = otro)."
            )
        return self

    def _contratos_cumplibles(self, info: ValidationInfo) -> PIMArtifact:
        """Los contratos de las operaciones deben poder cumplirse en el codigo (C7)."""
        if not (info.context or {}).get("cim"):
            # Sin el CIM es un PIM validado en aislado (pruebas, artefactos anteriores).
            return self
        entidades = {e.identificador: e for e in self.entidades}
        relacionadas: dict[str, set[str]] = {}
        for relacion in self.relaciones:
            if relacion.cardinalidad in (Cardinalidad.MUCHOS_A_UNO, Cardinalidad.UNO_A_UNO):
                relacionadas.setdefault(relacion.origen, set()).add(relacion.destino)
            if relacion.cardinalidad in (Cardinalidad.UNO_A_MUCHOS, Cardinalidad.UNO_A_UNO):
                relacionadas.setdefault(relacion.destino, set()).add(relacion.origen)
        # Atributos con un minimo por invariante (`self.stock >= 0`) y la regla que lo fija.
        minimos: dict[str, str] = {}
        for entidad in self.entidades:
            for invariante in entidad.invariantes:
                for m in re.finditer(r"self\.(\w+)\s*>=?\s*0\b", invariante.ocl or ""):
                    minimos.setdefault(m.group(1), invariante.origen_cim)
        problemas: list[str] = []
        for operacion in self.operaciones:
            nombre = f"{operacion.identificador} ({operacion.nombre})"
            if operacion.naturaleza is None:
                problemas.append(f"- {nombre} no declara 'naturaleza'")
                continue
            listado = operacion.naturaleza is Naturaleza.LISTADO
            if operacion.naturaleza in (Naturaleza.CONSULTA, Naturaleza.LISTADO) and any(
                (c.ocl or "").strip() for c in operacion.precondiciones + operacion.postcondiciones
            ):
                # M5b: «No requiere condiciones previas», «El mes del reporte es obligatorio»: en
                # 19 consultas de M4 y M5 eran triviales e impedian derivar el cuerpo.
                en_texto = [c.texto for c in operacion.precondiciones if not (c.ocl or "").strip()]
                if en_texto:
                    problemas.append(
                        f"- {nombre} tiene precondiciones sin OCL: {en_texto}. Toda operacion lleva al menos "
                        "una precondicion, asi que no las borres: si dicen que no hay condiciones, escribe su "
                        "ocl como 'true'; si dicen que una entrada llega, como '<entrada> <> null'; si son una "
                        "regla que se comprueba, escribela en OCL"
                    )
            if listado != operacion.salida_es_coleccion:
                problemas.append(
                    f"- {nombre} es un listado con salida_es_coleccion false"
                    if listado
                    else f"- {nombre} devuelve varios elementos (salida_es_coleccion true) sin ser un listado: "
                    "si lee varias instancias es 'listado'; si no, pon salida_es_coleccion en false"
                )
            ocl = " ".join(c.ocl or "" for c in operacion.precondiciones + operacion.postcondiciones)
            if not ocl.strip():
                # Una operacion escrita solo en texto (PIM anterior a ADR-022) no se puede revisar.
                continue
            if operacion.naturaleza in (Naturaleza.CONSULTA, Naturaleza.LISTADO):
                propia = entidades.get(operacion.entidad_propietaria)
                atributos = {a.nombre for a in propia.atributos} if propia else set()
                sin_usar = [
                    e.nombre for e in operacion.entradas
                    if not re.search(rf"\b{re.escape(e.nombre)}\b", ocl)
                    and not (listado and e.nombre in atributos)
                    and not e.nombre.endswith("_id")
                ]
                if sin_usar:
                    problemas.append(
                        f"- {nombre} recibe {sin_usar} pero ninguna condicion OCL las usa: escribe el filtro "
                        "(p. ej. e.registered_at >= period_start) o, si el resultado no depende de ellas (el "
                        "estado actual, aunque se consulte cada mes), quitalas. No escribas una condicion que "
                        "solo las mencione sin filtrar nada"
                    )
            # F10: lo que una operacion resta a un atributo con minimo lo comprueba antes.
            pre = " ".join(c.ocl or "" for c in operacion.precondiciones)
            for atributo, regla in minimos.items():
                resta = re.search(rf"\b{re.escape(atributo)}\s*=\s*.{{0,200}}?\b{re.escape(atributo)}@pre\s*-", ocl)
                if resta and not re.search(rf"\b{re.escape(atributo)}\b", pre):
                    problemas.append(
                        f"- {nombre} resta a '{atributo}', que {regla} exige no negativo, pero ninguna "
                        f"precondicion lo comprueba: anade una (p. ej. ... .{atributo} >= cantidad)"
                    )
            if operacion.resultado:
                indefinidos = [
                    c.nombre for c in operacion.resultado
                    if not self._campo_obtenible(c.nombre, operacion.entidad_propietaria, entidades, relacionadas, ocl)
                ]
                listada = (
                    self._entidad_listada(indefinidos, operacion.entidad_propietaria, entidades)
                    if indefinidos and listado
                    else None
                )
                if listada:
                    # M4: un listado de productos «por categoria» con la categoria como
                    # propietaria. El mensaje generico invitaba a prefijar los campos
                    # (product_product_code) y el modelo oscilaba hasta agotar la cota (M0).
                    problemas.append(
                        f"- {nombre} es un listado de '{listada}': devuelve {indefinidos}, que son "
                        f"atributos de '{listada}', no de '{operacion.entidad_propietaria}'. Un listado "
                        "devuelve instancias de su entidad_propietaria: pon entidad_propietaria "
                        f"'{listada}' y deja los campos como estan (el filtro por "
                        f"{operacion.entidad_propietaria} va en la postcondicion)"
                    )
                elif indefinidos:
                    problemas.append(
                        f"- {nombre} devuelve {indefinidos} sin decir como se obtienen: usa el nombre de un "
                        "atributo (o '<entidad>_<atributo>' de una entidad relacionada) o definelos en una "
                        "postcondicion: result.x = ... (consulta) o result->forAll(r | r.x = ...) (listado). "
                        "Una lista dentro del resultado no se puede devolver: haz un listado aparte"
                    )
        if problemas:
            raise ValueError(
                "Estos contratos de operacion no se pueden implementar:\n" + "\n".join(problemas)
            )
        return self

    def _precondiciones_posibles(self) -> PIMArtifact:
        """Una precondicion no puede exigir que una instancia sea distinta de si misma (M5b)."""
        from services.ocl.sintaxis import analizar

        problemas: list[str] = []
        for operacion in self.operaciones:
            for condicion in operacion.precondiciones:
                if not (condicion.ocl or "").strip():
                    continue
                try:
                    arbol = analizar(condicion.ocl)
                except Exception:  # noqa: BLE001 - la sintaxis la reporta _ocl_coherente
                    continue
                for entidad, instancia in _distinciones_imposibles(arbol):
                    if instancia == "self" and (
                        operacion.naturaleza is Naturaleza.CREACION or operacion.entidad_propietaria != entidad
                    ):
                        continue
                    problemas.append(
                        f"- {operacion.identificador} ({operacion.nombre}): «{condicion.ocl}» es siempre falsa: "
                        f"{instancia} es una de las instancias de '{entidad}' que recorre, y no es distinta de si misma"
                    )
        if problemas:
            raise ValueError(
                "Estas precondiciones no se pueden cumplir nunca:\n" + "\n".join(problemas)
                + "\nSi la regla es que no se repita un valor, excluye la propia instancia "
                "(forAll(b | b <> X implies b.codigo <> X.codigo)) o, si el valor llega como entrada, "
                "compara con la entrada (forAll(b | b.codigo <> codigo))."
            )
        return self

    def _entradas_opcionales(self) -> PIMArtifact:
        """Una condicion no rechaza una entrada opcional por llegar vacia (M6a)."""
        from services.ocl.sintaxis import ErrorOCL, analizar

        # Atributos que nunca son null: obligatorios en todas las entidades que los declaran.
        declarados: dict[str, list[bool]] = {}
        for entidad in self.entidades:
            for atributo in entidad.atributos:
                declarados.setdefault(atributo.nombre, []).append(atributo.obligatorio)
        no_nulos = {n for n, obligatorios in declarados.items() if all(obligatorios)}

        problemas: list[str] = []
        for operacion in self.operaciones:
            # R4: una entrada con predeterminado llega con ese valor, y ese valor debe cumplir las
            # precondiciones: un descuento que vale 0 si no se envia no puede exigir «2 o 3».
            for entrada in operacion.entradas:
                omision = valor_por_omision(self, operacion, entrada.nombre)
                if omision is None:
                    continue
                for condicion in operacion.precondiciones:
                    admitidos = _valores_de_una_disyuncion(condicion.ocl, entrada.nombre)
                    if admitidos and not any(_mismo_valor(omision, v) for v in admitidos):
                        problemas.append(
                            f"- {operacion.identificador} ({operacion.nombre}): '{entrada.nombre}' vale "
                            f"{omision} si no llega (su valor_inicial), pero la precondicion «{condicion.ocl}» no "
                            f"lo admite. Si el valor {omision} es valido (sin descuento), agregalo a la "
                            f"precondicion y a la invariante; si no, marca la entrada obligatoria"
                        )
            # Una entrada con predeterminado (el valor_inicial de su atributo) nunca llega vacia.
            opcionales = [
                e.nombre for e in operacion.entradas
                if not e.obligatorio and e.tipo_logico is not TipoLogico.LISTA
                and valor_por_omision(self, operacion, e.nombre) is None
            ]
            for nombre in opcionales:
                for seccion, condiciones in (
                    ("precondicion", operacion.precondiciones), ("postcondicion", operacion.postcondiciones),
                ):
                    for condicion in condiciones:
                        if not (condicion.ocl or "").strip():
                            continue
                        try:
                            arbol = analizar(condicion.ocl)
                        except ErrorOCL:
                            continue  # la sintaxis la reporta _ocl_coherente
                        if _valor_con_entrada_nula(arbol, nombre, no_nulos) is False:
                            problemas.append(
                                f"- {operacion.identificador} ({operacion.nombre}): la {seccion} "
                                f"«{condicion.ocl}» es falsa cuando '{nombre}' llega vacia, y '{nombre}' es opcional"
                            )
        if problemas:
            raise ValueError(
                "Estas condiciones rechazan una entrada opcional cuando no llega:\n" + "\n".join(problemas)
                + "\nUna entrada opcional puede llegar en null. Admitelo en la condicion: en una precondicion, "
                "'x = null or (...)' (p. ej. status = null or status = 'activo' or status = 'inactivo'); en el "
                "filtro de un listado, 'result->forAll(c | x = null or c.x = x)'. Si la entrada siempre hace "
                "falta, marcala obligatoria."
            )
        return self

    def _busquedas_por_texto(self) -> PIMArtifact:
        """La busqueda por texto debe ser coherente con su contrato (M6a)."""
        from services.ocl.sintaxis import Binaria, ErrorOCL, Variable, analizar

        entidades = {e.identificador: {a.nombre for a in e.atributos} for e in self.entidades}
        problemas: list[str] = []
        for operacion in self.operaciones:
            nombre = f"{operacion.identificador} ({operacion.nombre})"
            atributos = entidades.get(operacion.entidad_propietaria, set())
            listado = operacion.naturaleza is Naturaleza.LISTADO
            for entrada in operacion.entradas:
                if entrada.coincidencia is Coincidencia.CONTIENE:
                    if not listado or entrada.nombre not in atributos:
                        problemas.append(
                            f"- {nombre}: '{entrada.nombre}' declara coincidencia 'contiene', que solo vale en un "
                            f"listado y en una entrada que se llama como el atributo de "
                            f"'{operacion.entidad_propietaria}' que filtra"
                        )
                        continue
                    for condicion in operacion.precondiciones + operacion.postcondiciones:
                        try:
                            arbol = analizar(condicion.ocl or "")
                        except ErrorOCL:
                            continue
                        igualdades = [
                            n for n in _nodos(arbol)
                            if isinstance(n, Binaria) and n.operador == "="
                            and any(
                                isinstance(lado, Variable) and lado.nombre == entrada.nombre
                                for lado in (n.izquierda, n.derecha)
                            )
                        ]
                        if igualdades:
                            problemas.append(
                                f"- {nombre}: «{condicion.ocl}» exige que '{entrada.nombre}' sea igual, y la entrada "
                                "busca por coincidencia 'contiene': quita esa igualdad (el filtro ya lo declara la entrada)"
                            )
                elif (
                    listado and entrada.tipo_logico is TipoLogico.TEXTO and entrada.nombre in atributos
                    and _PARTE_DEL_TEXTO.search(_sin_tildes_pim(entrada.descripcion))
                ):
                    problemas.append(
                        f"- {nombre}: la entrada '{entrada.nombre}' busca por una parte del texto "
                        f"(«{entrada.descripcion}»): declara coincidencia 'contiene' y quita la igualdad del OCL"
                    )
        if problemas:
            raise ValueError("Estas busquedas de texto no son coherentes:\n" + "\n".join(problemas))
        return self

    def _conteos_sin_repetidos(self) -> PIMArtifact:
        """`X->collect(...)->size()` no cuenta valores distintos, porque `collect` conserva los repetidos (M6a)."""
        from services.ocl.sintaxis import ErrorOCL, analizar

        problemas: list[str] = []
        for operacion in self.operaciones:
            for condicion in operacion.precondiciones + operacion.postcondiciones:
                if not (condicion.ocl or "").strip():
                    continue
                try:
                    arbol = analizar(condicion.ocl)
                except ErrorOCL:
                    continue
                if _cuenta_un_collect(arbol):
                    problemas.append(f"- {operacion.identificador} ({operacion.nombre}): «{condicion.ocl}»")
        if problemas:
            raise ValueError(
                "Estas condiciones cuentan con ->collect(...)->size(), que no quita los repetidos:\n"
                + "\n".join(problemas)
                + "\nX->collect(...)->size() es siempre igual a X->size(). Si cuentas todos los elementos, "
                "quita el collect. Si cuentas valores distintos (p. ej. clientes distintos con una entrada en "
                "el periodo), recorre la entidad de esos valores: client.allInstances()->select(cl | "
                "check_in.allInstances()->exists(c | c.client = cl and ...))->size()."
            )
        return self

    def _atributos_mantenidos(self, info: ValidationInfo) -> PIMArtifact:
        """Un atributo numerico que se lee debe ser escrito por alguna operacion (M5b)."""
        if not (info.context or {}).get("cim"):
            return self
        numericos = (TipoLogico.ENTERO, TipoLogico.DECIMAL)
        lecturas = [
            (operacion.identificador, condicion.ocl or "")
            for operacion in self.operaciones
            for condicion in operacion.precondiciones + operacion.postcondiciones
        ]
        escrituras = " ".join(
            c.ocl or ""
            for operacion in self.operaciones
            if operacion.naturaleza not in (Naturaleza.CONSULTA, Naturaleza.LISTADO)
            for c in operacion.postcondiciones
        )
        problemas: list[str] = []
        for entidad in self.entidades:
            definidos = " ".join(i.ocl or "" for i in entidad.invariantes)
            recibidos = {
                e.nombre
                for operacion in self.operaciones
                if operacion.entidad_propietaria == entidad.identificador
                for e in operacion.entradas
            }
            for atributo in entidad.atributos:
                nombre = re.escape(atributo.nombre)
                if (
                    atributo.tipo_logico not in numericos
                    or (atributo.obligatorio and atributo.valor_inicial in (None, ""))
                    # Lo numera la base al crear la fila (ADR-059): cambia en cada alta.
                    or atributo.valor_inicial == CONSECUTIVO
                    or atributo.nombre in recibidos
                    or re.search(rf"\.{nombre}\s*=(?!=)", escrituras)
                    or re.search(rf"\bself\.{nombre}\s*=", definidos)
                ):
                    continue
                lectores = sorted({
                    op for op, ocl in lecturas if re.search(rf"(?<!result)\.{nombre}\b(?!\s*=[^=])", ocl)
                })
                if lectores:
                    inicial = atributo.valor_inicial if atributo.valor_inicial not in (None, "") else "nulo"
                    problemas.append(
                        f"- '{entidad.identificador}.{atributo.nombre}' se lee en {lectores} pero ninguna "
                        f"operacion lo escribe: queda siempre en su valor inicial ({inicial})"
                    )
        if problemas:
            raise ValueError(
                "Estos atributos nunca cambian de valor:\n" + "\n".join(problemas)
                + "\nSi una regla o un criterio del CIM dice como cambia (p. ej. se recalcula con cada "
                "compra), escribe esa postcondicion en la operacion que lo cambia: "
                "lines->forAll(l | product.allInstances()->any(p | p = l.product).x = ...). Si es un "
                "valor que se calcula al consultarlo, quita el atributo y definelo en la consulta "
                "(result.x = ...)."
            )
        return self

    @staticmethod
    def _entidad_listada(
        campos: list[str], propietaria: str, entidades: dict[str, EntidadLogica]
    ) -> str | None:
        """La unica otra entidad que tiene todos esos campos como atributos, con o sin su prefijo."""

        def tiene(entidad: EntidadLogica, campo: str) -> bool:
            nombres = {a.nombre for a in entidad.atributos} | {"id"}
            prefijo = f"{entidad.identificador}_"
            return campo in nombres or (campo.startswith(prefijo) and campo[len(prefijo):] in nombres)

        candidatas = [
            e.identificador
            for e in entidades.values()
            if e.identificador != propietaria and all(tiene(e, c) for c in campos)
        ]
        return candidatas[0] if len(candidatas) == 1 else None

    @staticmethod
    def _campo_obtenible(
        campo: str,
        entidad: str,
        entidades: dict[str, EntidadLogica],
        relacionadas: dict[str, set[str]],
        ocl: str,
    ) -> bool:
        if re.search(rf"\.\s*{re.escape(campo)}\s*=", ocl) or re.search(rf"=\s*[a-z_]+\.{re.escape(campo)}\b", ocl):
            return True
        if campo in ("id", f"{entidad}_id"):
            return True

        def atributos(nombre: str) -> set[str]:
            e = entidades.get(nombre)
            return {a.nombre for a in e.atributos} | {"id"} if e else set()

        if campo in atributos(entidad) or (campo.startswith(f"{entidad}_") and campo[len(entidad) + 1:] in atributos(entidad)):
            return True
        roles = relacionadas.get(entidad, set())
        for rol in roles:
            if campo == f"{rol}_id" or (campo.startswith(f"{rol}_") and (campo[len(rol) + 1:] in atributos(rol) or campo in atributos(rol))):
                return True
        # Un atributo de una sola entidad relacionada, sin prefijo (`available_stock`).
        return sum(campo in atributos(rol) for rol in roles) == 1

    def _duenos_identificables(self, info: ValidationInfo) -> PIMArtifact:
        """Un actor registrado como entidad inicia sesion con su identificador natural (M6g)."""
        cim = (info.context or {}).get("cim") if info.context else None
        if not cim:
            return self
        entidades = {e.identificador: e for e in self.entidades}
        problemas: list[str] = []
        for actor in cim.get("actores", []):
            termino = actor.get("registrado_como")
            if not termino:
                continue
            entidad = entidades.get(termino)
            if entidad is None:
                problemas.append(
                    f"- El actor '{actor.get('identificador')}' esta registrado como '{termino}', que no es "
                    f"una entidad del PIM: modela '{termino}' como entidad"
                )
                continue
            tipos = {a.nombre: a.tipo_logico for a in entidad.atributos}
            natural = [n for n in entidad.identificador_natural if n != "id"]
            if len(natural) != 1 or tipos.get(natural[0]) is not TipoLogico.TEXTO:
                problemas.append(
                    f"- El actor '{actor.get('identificador')}' inicia sesion como un '{termino}': '{termino}' "
                    "necesita un identificador_natural de UN atributo de texto (p. ej. la cedula o el "
                    f"correo), con el que cada usuario se liga a su fila. Hoy es {natural or 'vacio'}"
                )
        if problemas:
            raise ValueError("El dueno de cada registro no se puede identificar:\n" + "\n".join(problemas))
        return self

    def _sin_roles(self, info: ValidationInfo) -> PIMArtifact:
        """Los permisos no se modelan en el PIM: salen de los actores del CIM (C5, ADR-036)."""
        cim = (info.context or {}).get("cim") if info.context else None
        problemas: list[str] = []
        # R3-F3: el rol que es atributo de la entidad propia es un dato (registrar un usuario
        # con su rol), no un permiso; rechazarlo contradecia a _altas_completas (R3b medio).
        atributos = {e.identificador: {a.nombre for a in e.atributos} for e in self.entidades}
        for operacion in self.operaciones:
            propios = atributos.get(operacion.entidad_propietaria, set())
            for entrada in operacion.entradas:
                if _ENTRADA_DE_ROL.search(entrada.nombre) and entrada.nombre not in propios:
                    problemas.append(
                        f"- {operacion.identificador} ({operacion.nombre}) recibe el rol en la "
                        f"entrada '{entrada.nombre}': quitala. Si la operacion solo existe para controlar "
                        f"permisos, borrala y pon su historia {operacion.origen_cim} en 'otras_historias' "
                        "de una operacion de su actor (si no, la historia queda sin formalizar)"
                    )
        if cim:
            from services.transformaciones.permisos import es_sistema

            actores = [a for a in cim.get("actores", []) if not es_sistema(a)]
            palabras = {p for a in actores for p in str(a.get("identificador", "")).split("_") if len(p) > 2}
            palabras |= {str(a.get("identificador", "")) for a in actores}
            nombres = [_sin_tildes_pim(str(a.get("nombre", ""))).lower() for a in actores if a.get("nombre")]
            por_nombre = {o.nombre: o for o in self.operaciones}
            for operacion in self.operaciones:
                sufijo = _SUFIJO_DE_ACTOR.match(operacion.nombre)
                if sufijo:
                    base = por_nombre.get(sufijo.group(1))
                    actor = sufijo.group(3)
                    if (
                        base is not None
                        and base.entidad_propietaria == operacion.entidad_propietaria
                        and (actor in palabras or set(actor.split("_")) <= palabras)
                    ):
                        problemas.append(
                            f"- {operacion.identificador} ({operacion.nombre}) repite "
                            f"{base.identificador} ({base.nombre}) para un actor: borrala y anade "
                            f"su historia {operacion.origen_cim} a 'otras_historias' de {base.identificador}"
                        )
                for condicion in operacion.precondiciones:
                    texto = _sin_tildes_pim(condicion.texto).lower()
                    if not (condicion.ocl or "").strip() and any(n and n in texto for n in nombres):
                        problemas.append(
                            f"- {operacion.identificador} ({operacion.nombre}) tiene la precondicion "
                            f"de permiso «{condicion.texto}»: quitala"
                        )
        if problemas:
            raise ValueError(
                "Los permisos no se modelan en el PIM:\n"
                + "\n".join(problemas)
                + "\nQuien puede ejecutar cada operacion sale del CIM: el actor de su historia "
                "(y sus 'otros_actores'). No recibas el rol como entrada, no repitas una "
                "operacion para cada actor ni escribas precondiciones como «Solo el X puede...». "
                "Si una historia repite otra accion para otro actor, o solo dice quien puede "
                "hacerla, ponla en 'otras_historias' de la operacion que ya hace esa accion."
            )
        return self

    def _trazabilidad_con_el_cim(self, info: ValidationInfo) -> PIMArtifact:
        cim = (info.context or {}).get("cim") if info.context else None
        if not cim:
            # Sin CIM en el contexto solo se valida la coherencia interna. Ocurre
            # al validar un PIM de forma aislada, por ejemplo en pruebas de
            # esquema; el grafo siempre provee el contexto.
            return self

        terminos = {termino["identificador"] for termino in cim.get("glosario", [])}
        historias = {h["identificador"] for h in cim.get("historias_usuario", [])}

        # 1. Ninguna entidad puede haber sido inventada ni renombrada.
        ajenas = sorted(
            {e.identificador for e in self.entidades} - terminos
        )
        if ajenas:
            raise ValueError(
                f"Estas entidades no corresponden a ningun termino del glosario del "
                f"CIM: {ajenas}. Terminos disponibles: {sorted(terminos)}. Usa el "
                "identificador exacto del glosario, sin traducir ni pluralizar."
            )

        # 2. Ninguna operacion puede declarar un origen que no exista.
        huerfanas = sorted(
            {
                f"{o.identificador} -> '{origen}'"
                for o in self.operaciones
                for origen in [o.origen_cim, *o.otras_historias]
                if origen not in historias
            }
        )
        if huerfanas:
            raise ValueError(
                f"Estas operaciones declaran un origen_cim inexistente: {huerfanas}. "
                f"Historias disponibles: {sorted(historias)}."
            )

        # 3. Toda invariante formaliza una regla de negocio que existe.
        reglas = {r["identificador"] for r in cim.get("reglas_negocio", [])}
        sin_regla = sorted(
            f"{e.identificador} -> '{i.origen_cim}'"
            for e in self.entidades
            for i in e.invariantes
            if i.origen_cim not in reglas
        )
        if sin_regla:
            raise ValueError(
                f"Estas invariantes declaran un origen_cim inexistente: {sin_regla}. "
                f"Reglas disponibles: {sorted(reglas)}."
            )
        # M2: una regla de derivacion que compara dos atributos propios con <, <=, > o >=
        # define un ESTADO («un material esta en alerta cuando su existencia baja del
        # minimo»), no algo que se cumpla siempre. Como invariante se vuelve un CHECK que
        # impide cualquier entrada que suba la existencia sobre el minimo (regresion de
        # M2, complejo). Las igualdades de una derivacion (total = subtotal + iva) si son
        # invariantes: definen un valor y el compilador las usa para calcularlo.
        tipos = {r["identificador"]: str(r.get("tipo")) for r in cim.get("reglas_negocio", [])}
        estados = sorted(
            f"{e.identificador} -> {i.origen_cim} ({i.ocl})"
            for e in self.entidades
            for i in e.invariantes
            if tipos.get(i.origen_cim) == "derivacion" and _compara_dos_atributos_propios(i.ocl)
        )
        if estados:
            raise ValueError(
                f"Estas invariantes son estados, no reglas que se cumplan siempre: {estados}. Formalizan "
                "una regla de derivacion que dice cuando algo es cierto; como invariante prohibirian el "
                "estado contrario. Quitalas de 'invariantes' y escribe la condicion donde se usa: el "
                "filtro del listado (result->forAll(r | r.a < r.b)) o la postcondicion que la aplica."
            )

        # 4. TOTALIDAD: ninguna historia del negocio puede perderse.
        cubiertas = {h for o in self.operaciones for h in [o.origen_cim, *o.otras_historias]}
        sin_formalizar = sorted(historias - cubiertas)
        if sin_formalizar:
            raise ValueError(
                f"{MARCA_DEFECTO_ORIGEN} Estas historias de usuario del CIM no tienen "
                f"ninguna operacion que las formalice: {sin_formalizar}. Cada historia "
                "debe originar al menos una operacion de dominio. Anade las "
                "operaciones faltantes declarando su origen_cim. Si una historia solo dice "
                "quien puede hacer que (permisos por rol), no lleva operacion propia: ponla en "
                "'otras_historias' de una operacion de su actor; los permisos salen de los "
                "actores del CIM."
            )

        return self

    def _unicidad_en_el_identificador_natural(self) -> PIMArtifact:
        """Una combinacion unica de atributos es el identificador natural de la entidad (F8, OE4).

        En la primera corrida del OE4 el invariante decia que nombre, talla y color identifican
        cada prenda, pero el identificador natural era solo el nombre: la base impedia
        registrar la misma camiseta en otra talla. El OCL admitido no expresa la unicidad de
        una combinacion (isUnique recibe un solo valor), asi que se declara donde el PSM la lee.
        """
        problemas: list[str] = []
        for entidad in self.entidades:
            atributos = {a.nombre for a in entidad.atributos}
            for invariante in entidad.invariantes:
                ocl = invariante.ocl or ""
                coincidencia = re.search(r"isUnique\(\s*(\w+)\s*\|(.*)\)", ocl)
                if not coincidencia:
                    continue
                iterador, cuerpo = coincidencia.group(1), coincidencia.group(2)
                usados = [a for a in dict.fromkeys(re.findall(rf"\b{re.escape(iterador)}\.(\w+)", cuerpo)) if a in atributos]
                if len(usados) < 2:
                    continue
                if set(usados) != set(entidad.identificador_natural):
                    problemas.append(
                        f"- '{entidad.identificador}': el invariante «{invariante.texto}» dice que {usados} "
                        f"identifican cada instancia, pero su identificador_natural es {entidad.identificador_natural}"
                    )
                else:
                    problemas.append(
                        f"- '{entidad.identificador}': el invariante «{invariante.texto}» repite el identificador "
                        f"natural {usados} con un isUnique que el OCL admitido no expresa"
                    )
        if problemas:
            raise ValueError(
                "Unicidad de varios atributos mal declarada:\n" + "\n".join(problemas)
                + "\nDeclara la combinacion como 'identificador_natural' de la entidad (p. ej. ['name', 'size', "
                "'color']) y quita ese invariante: el modelo fisico crea la restriccion unica. isUnique solo "
                "recibe un valor: invoice.allInstances()->isUnique(i | i.invoice_number)."
            )
        return self

    def _calculos_respetan_las_invariantes(self) -> PIMArtifact:
        """Un calculo incondicional no contradice una invariante condicionada (R4).

        En el OE4 la invariante decia «la nota de venta no lleva IVA» (document_type = 'nota_venta'
        implies vat_amount = 0), pero el alta calculaba el IVA siempre: la base rechazaba toda nota
        de venta con IVA.
        """
        problemas: list[str] = []
        for entidad in self.entidades:
            for invariante in entidad.invariantes:
                par = _implicacion_entre_valores(invariante.ocl)
                if par is None:
                    continue
                (a, v), (b, w) = par
                for operacion in self.operaciones:
                    if operacion.entidad_propietaria != entidad.identificador or operacion.naturaleza not in (
                        Naturaleza.CREACION, Naturaleza.ACTUALIZACION, Naturaleza.ACCION,
                    ):
                        continue
                    fijos = _valores_propios([c.ocl for c in operacion.postcondiciones])
                    exige = _valores_propios([c.ocl for c in operacion.precondiciones], con_negaciones=True)
                    if (a in fijos and fijos[a] != v) or (a in exige and exige[a] != v):
                        continue  # la operacion nunca deja a = v
                    for condicion in operacion.postcondiciones:
                        ocl = (condicion.ocl or "").strip()
                        asignacion = re.match(rf"self\.{re.escape(b)}\s*=(?!=)\s*(.+)$", ocl)
                        if not asignacion or "implies" in ocl or " and " in ocl or " or " in ocl:
                            continue
                        derecha = asignacion.group(1).strip()
                        if derecha in (repr(w), str(w), f"'{w}'"):
                            continue
                        problemas.append(
                            f"- {operacion.identificador} ({operacion.nombre}) calcula siempre self.{b} = {derecha}, "
                            f"pero {invariante.origen_cim} exige {b} = {w!r} cuando {a} = {v!r} ({invariante.ocl})"
                        )
        if problemas:
            raise ValueError(
                "Calculos que contradicen una invariante condicionada:\n" + "\n".join(problemas)
                + "\nEscribe el calculo para cada caso con 'implies': self.a = 'v' implies self.b = <valor de la "
                "invariante>, y self.a <> 'v' implies self.b = <calculo>."
            )
        return self

    def _detalle_de_su_documento(self) -> PIMArtifact:
        """Las lineas que recibe un alta son el detalle de la entidad que se da de alta (R4).

        En el OE4 la proforma recibia lineas de venta: se guardaban como lineas de una venta que
        no existia y el alta fallaba en la base. Cada documento con articulos tiene su detalle.
        """
        detalle: dict[str, set[str]] = {}
        for relacion in self.relaciones:
            if relacion.cardinalidad is Cardinalidad.UNO_A_MUCHOS:
                detalle.setdefault(relacion.origen, set()).add(relacion.destino)
            elif relacion.cardinalidad is Cardinalidad.MUCHOS_A_UNO:
                detalle.setdefault(relacion.destino, set()).add(relacion.origen)
        entidades = {e.identificador for e in self.entidades}
        altas_con_lineas = [
            (o, e.tipo_elemento) for o in self.operaciones if o.naturaleza is Naturaleza.CREACION
            for e in o.entradas if e.tipo_logico is TipoLogico.LISTA and e.tipo_elemento in entidades
        ]
        # Lineas que ya son el detalle del documento que las recibe en otra alta (sale_line de sale).
        duenos = {
            elemento: o.entidad_propietaria for o, elemento in altas_con_lineas
            if elemento in detalle.get(o.entidad_propietaria, set())
        }
        problemas: list[str] = []
        for operacion, elemento in altas_con_lineas:
            dueno = duenos.get(elemento)
            if dueno and dueno != operacion.entidad_propietaria:
                if elemento not in detalle.get(operacion.entidad_propietaria, set()):
                    problemas.append(
                        f"- {operacion.identificador} ({operacion.nombre}) da de alta '{operacion.entidad_propietaria}' "
                        f"con lineas '{elemento}', que no son su detalle: no hay una relacion uno_a_muchos de "
                        f"'{operacion.entidad_propietaria}' a '{elemento}'"
                    )
        if problemas:
            raise ValueError(
                "Lineas que no pertenecen al documento que se registra:\n" + "\n".join(problemas)
                + "\nCada documento con varios articulos guarda sus propias lineas. Si el glosario del CIM nombra "
                "la linea de ese documento (p. ej. 'quotation_line'), usala con su relacion uno_a_muchos desde el "
                "documento; no reuses las lineas de otro documento (las de la venta pertenecen a la venta)."
            )
        return self

    def _listados_con_filas(self) -> PIMArtifact:
        """Un listado lee filas guardadas de su entidad: alguna operacion debe crearlas (R4).

        En el OE4 los productos por agotarse se listaban sobre una entidad 'low_stock_item' que
        ninguna operacion creaba: el listado salia siempre vacio.
        """
        creadas = {o.entidad_propietaria for o in self.operaciones if o.naturaleza is Naturaleza.CREACION}
        # Una entidad que se crea como efecto de otra operacion (el detalle que llega en una lista,
        # o una fila nueva escrita en una postcondicion) tambien tiene filas.
        for operacion in self.operaciones:
            for entrada in operacion.entradas:
                if entrada.tipo_logico is TipoLogico.LISTA and entrada.tipo_elemento:
                    creadas.add(entrada.tipo_elemento)
        atributos = {e.identificador: {a.nombre for a in e.atributos} for e in self.entidades}
        problemas: list[str] = []
        for operacion in self.operaciones:
            entidad = operacion.entidad_propietaria
            if operacion.naturaleza is not Naturaleza.LISTADO or entidad in creadas:
                continue
            mencionada = any(
                re.search(rf"\b{re.escape(entidad)}\b", c.ocl or "")
                for o in self.operaciones if o.naturaleza not in (Naturaleza.LISTADO, Naturaleza.CONSULTA)
                for c in o.postcondiciones
            )
            # Solo el informe disfrazado de entidad: el propio listado calcula sus atributos
            # (result->forAll(i | i.shortage_quantity = ...)). Las filas que otra operacion deja
            # escritas de formas que esta regla no reconoce no se tocan.
            calculados = [
                a for c in operacion.postcondiciones
                for a in re.findall(r"result\s*->\s*forAll\(\s*\w+\s*\|.*?\b\w+\.(\w+)\s*=(?!=)", c.ocl or "")
                if a in atributos.get(entidad, set())
            ]
            if not mencionada and calculados:
                problemas.append(
                    f"- {operacion.identificador} ({operacion.nombre}) lista '{entidad}', pero ninguna operacion "
                    f"crea instancias de '{entidad}': el listado saldria siempre vacio"
                )
        if problemas:
            raise ValueError(
                "Listados sobre entidades que no tienen datos:\n" + "\n".join(problemas)
                + "\nUn listado devuelve las instancias guardadas de su entidad_propietaria. Un informe no es una "
                "entidad: lista la entidad que tiene los datos con el criterio en la postcondicion (los productos "
                "por agotarse son un listado de 'product': result->forAll(p | p.stock <= p.minimum_stock)) y quita "
                "la entidad que solo servia al informe."
            )
        return self

    def _tasas_del_modelo(self) -> PIMArtifact:
        """Un calculo usa la tasa que el modelo guarda, no una fija (R4).

        En el OE4 cada producto tenia su IVA (15, 5 o 0 %), pero el total de la venta lo calculaba
        con 0.15 fijo: las ventas con productos del 5 o del 0 % salian mal.
        """
        tasas = sorted({
            a.nombre for e in self.entidades for a in e.atributos
            if _NOMBRE_DE_TASA.search(a.nombre)
            and a.tipo_logico in (TipoLogico.DECIMAL, TipoLogico.ENTERO, TipoLogico.ENUMERACION)
        })
        if not tasas:
            return self
        fija = _TASA_FIJA
        problemas: list[str] = []
        condiciones = [
            (f"{o.identificador} ({o.nombre})", c.ocl or "") for o in self.operaciones for c in o.postcondiciones
        ] + [
            (f"'{e.identificador}'", i.ocl or "") for e in self.entidades for i in e.invariantes
        ]
        for donde, ocl in condiciones:
            for m in fija.finditer(ocl):
                # La tasa del mismo concepto que se calcula: vat_amount -> vat_rate, discount_amount ->
                # discount_percentage. Con un IVA unico y sin atributo de tasa, la tasa fija es correcta.
                raiz = m.group(1).split("_")[0]
                propias = [t for t in tasas if t.split("_")[0] == raiz]
                if propias and not any(re.search(rf"\b{re.escape(t)}\b", ocl) for t in propias):
                    problemas.append(
                        f"- {donde}: «{ocl}» calcula '{m.group(1)}' con una tasa fija aunque el modelo guarda "
                        f"{propias}"
                    )
                    break
        if problemas:
            raise ValueError(
                f"Calculos con una tasa fija aunque el modelo guarda la tasa en {tasas}:\n" + "\n".join(problemas)
                + "\nUsa el atributo: la linea copia la tasa de su articulo al registrarse y el calculo la lee "
                "(lines->collect(l | l.line_amount * l.vat_rate / 100)->sum()). Una tasa con valores fijos "
                "(15, 5, 0) es un atributo decimal con su invariante, no una enumeracion de texto."
            )
        return self

    def _derivados_no_son_entradas(self) -> PIMArtifact:
        """Lo que el sistema asigna o calcula no llega del usuario (F2, F3 y F5 del OE4).

        En la primera corrida del OE4 la venta recibia su numero, su precio y su costo: el
        usuario podia saltarse la serie, rebajar el precio y alterar la ganancia. La propia
        descripcion de la entrada decia «asignado por el sistema».
        """
        entidades = {e.identificador: e for e in self.entidades}
        problemas: list[str] = []
        for operacion in self.operaciones:
            propia = entidades.get(operacion.entidad_propietaria)
            consecutivos = {
                a.nombre for a in (propia.atributos if propia else []) if a.valor_inicial == CONSECUTIVO
            }
            for entrada in operacion.entradas:
                if entrada.nombre in consecutivos:
                    problemas.append(
                        f"- {operacion.identificador} ({operacion.nombre}) recibe '{entrada.nombre}', que es "
                        "'consecutivo': lo numera el sistema"
                    )
                elif entrada.tipo_logico in (TipoLogico.ENTERO, TipoLogico.DECIMAL) and _LO_ASIGNA_EL_SISTEMA.search(
                    _sin_tildes_pim(entrada.descripcion).lower()
                ):
                    # Solo donde el metamodelo ofrece otra forma: 'consecutivo' o la copia del
                    # valor vigente. Un numero con formato (la factura del SRI) es texto y se admite.
                    problemas.append(
                        f"- {operacion.identificador} ({operacion.nombre}) recibe '{entrada.nombre}', que segun "
                        f"su descripcion lo asigna o calcula el sistema: «{entrada.descripcion}»"
                    )
        if problemas:
            raise ValueError(
                "Estas entradas son valores que el sistema pone, y el usuario no puede escribirlos:\n"
                + "\n".join(problemas)
                + "\nQuitalas de 'entradas'. Un numero que el sistema da en serie (el de una venta) es "
                "'valor_inicial': 'consecutivo' de su atributo entero. Un valor que se toma de otra entidad "
                "al registrar (el precio y el costo vigentes del producto en cada linea) se escribe como "
                "postcondicion del alta: lines->forAll(l | l.unit_price = l.product.sale_price). Un valor "
                "que se calcula se define con una invariante o una postcondicion."
            )
        return self

    @model_validator(mode="after")
    def _todas_las_reglas(self, info: ValidationInfo) -> PIMArtifact:
        """Aplica las demas reglas y reporta todos los problemas juntos, no solo el primero (M4)."""
        problemas: list[str] = []
        for regla in _REGLAS_DEL_PIM:
            metodo = getattr(type(self), regla)
            try:
                metodo(self, info) if regla in _REGLAS_CON_CONTEXTO else metodo(self)
            except ValueError as exc:
                problemas.append(str(exc))
            except Exception:  # noqa: BLE001
                # Un problema anterior impide aplicar esta regla; se aplicara cuando se
                # corrija. Sin problemas anteriores, es un defecto de la regla.
                if not problemas:
                    raise
        if not problemas:
            return self
        if len(problemas) > 1:
            # La totalidad marca un defecto de la entrada solo si es lo unico que falla,
            # como cuando era la ultima regla y las demas ya se cumplian.
            problemas = [p.replace(f"{MARCA_DEFECTO_ORIGEN} ", "") for p in problemas]
        raise ValueError("\n".join(problemas))



# Reglas del PIM que se aplican juntas, en este orden (M4). Las que reciben el contexto
# de validacion (el CIM) van marcadas.
_REGLAS_DEL_PIM = (
    "_identificadores_unicos",
    "_derivados_no_son_entradas",
    "_unicidad_en_el_identificador_natural",
    "_identificadores_naturales_existen",
    "_referencias_a_entidades_existen",
    "_nombres_derivables",
    "_entidades_conectadas",
    "_altas_completas",
    "_referencias_con_origen",
    "_referencias_coherentes",
    "_ocl_coherente",
    "_acumulados_con_pre",
    "_invariantes_compatibles_con_las_operaciones",
    "_contratos_cumplibles",
    "_calculos_respetan_las_invariantes",
    "_detalle_de_su_documento",
    "_listados_con_filas",
    "_tasas_del_modelo",
    "_precondiciones_posibles",
    "_entradas_opcionales",
    "_busquedas_por_texto",
    "_conteos_sin_repetidos",
    "_atributos_mantenidos",
    "_sin_roles",
    "_sin_credenciales",
    "_duenos_identificables",
    "_trazabilidad_con_el_cim",
)
_REGLAS_CON_CONTEXTO = {
    "_contratos_cumplibles", "_atributos_mantenidos", "_sin_roles", "_duenos_identificables",
    "_trazabilidad_con_el_cim",
}


class RolAcceso(BaseModel):
    """Un rol de la aplicacion: un actor humano del CIM."""

    identificador: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    nombre: str


class AccesoPIM(BaseModel):
    """Modelo de acceso independiente de la plataforma (M1): quien ejecuta cada operacion.

    No dice como se autentica nadie —eso es de la plataforma y lo decide el PSM—, solo
    que roles hay y que operaciones puede ejecutar cada uno. Una operacion que no figura
    en `permisos` (no traza a la historia de una persona) la ejecutan todos los roles.
    """

    roles: list[RolAcceso] = Field(min_length=1)
    permisos: dict[str, list[str]] = Field(default_factory=dict)
    # M6g (P4): rol -> entidad cuyas filas son sus usuarios; actua sobre su propia fila.
    duenos: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _coherente(self) -> AccesoPIM:
        roles = {r.identificador for r in self.roles}
        ajenos = sorted({r for lista in self.permisos.values() for r in lista} - roles)
        if ajenos:
            raise ValueError(f"Los permisos citan roles inexistentes: {ajenos}.")
        sin_rol = sorted(set(self.duenos) - roles)
        if sin_rol:
            raise ValueError(f"Los duenos de instancia citan roles inexistentes: {sin_rol}.")
        return self


CAMPOS_DERIVADOS_DEL_CIM = ("dominio", "resumen_negocio", "terminos", "acceso")


class PIMCompleto(PIMArtifact):
    """El PIM aprobado: el que escribe el modelo mas lo que se deriva del CIM sin LLM (M1).

    El modelo genera un `PIMArtifact`; al aprobarse se ensambla con lo que el CIM ya
    decidio y que el codigo necesita (`services/transformaciones/cim_a_pim.py`):

    - `dominio` y `resumen_negocio`: el nombre y la descripcion del negocio;
    - `terminos`: el termino del glosario de cada entidad, la etiqueta para el usuario;
    - `acceso`: los roles (actores humanos) y que operaciones ejecuta cada uno.

    Asi el PSM y el codigo solo leen la capa anterior: antes el M2T leia el CIM.
    """

    dominio: str = ""
    resumen_negocio: str = ""
    terminos: dict[str, str] = Field(default_factory=dict)
    acceso: AccesoPIM | None = None

    @model_validator(mode="after")
    def _derivados_coherentes(self) -> PIMCompleto:
        entidades = {e.identificador for e in self.entidades}
        operaciones = {o.identificador for o in self.operaciones}
        problemas = [f"termino de la entidad inexistente '{e}'" for e in self.terminos if e not in entidades]
        if self.acceso is not None:
            problemas += [
                f"permisos de la operacion inexistente '{o}'"
                for o in self.acceso.permisos
                if o not in operaciones
            ]
        if problemas:
            raise ValueError("Lo derivado del CIM no corresponde al PIM: " + "; ".join(problemas) + ".")
        return self


def _valor_propio(nodo: Any) -> tuple[str, Any] | None:
    """`self.a = literal` (o `literal = self.a`) -> (a, valor)."""
    from services.ocl.sintaxis import Binaria, Literal, Navegacion, Variable

    if not (isinstance(nodo, Binaria) and nodo.operador == "="):
        return None
    for atributo, valor in ((nodo.izquierda, nodo.derecha), (nodo.derecha, nodo.izquierda)):
        if (
            isinstance(atributo, Navegacion)
            and not atributo.pre
            and isinstance(atributo.origen, Variable)
            and atributo.origen.nombre == "self"
            and isinstance(valor, Literal)
        ):
            return atributo.nombre, valor.valor
    return None


def _implicacion_entre_valores(ocl: str | None) -> tuple[tuple[str, Any], tuple[str, Any]] | None:
    """`self.a = v implies self.b = w` -> ((a, v), (b, w))."""
    from services.ocl.sintaxis import Binaria, ErrorOCL, analizar

    try:
        arbol = analizar(ocl or "")
    except ErrorOCL:
        return None
    if not (isinstance(arbol, Binaria) and arbol.operador == "implies"):
        return None
    antecedente, consecuente = _valor_propio(arbol.izquierda), _valor_propio(arbol.derecha)
    if antecedente is None or consecuente is None or antecedente[0] == consecuente[0]:
        return None
    return antecedente, consecuente


def _implicacion_de_no_nulo(ocl: str | None) -> tuple[tuple[str, Any], str] | None:
    """`self.a = v implies self.b <> null` -> ((a, v), b)."""
    from services.ocl.sintaxis import Binaria, ErrorOCL, Literal, Navegacion, Variable, analizar

    try:
        arbol = analizar(ocl or "")
    except ErrorOCL:
        return None
    if not (isinstance(arbol, Binaria) and arbol.operador == "implies"):
        return None
    antecedente, consecuente = _valor_propio(arbol.izquierda), arbol.derecha
    if (
        antecedente is None
        or not (isinstance(consecuente, Binaria) and consecuente.operador == "<>")
        or not (isinstance(consecuente.derecha, Literal) and consecuente.derecha.tipo == "nulo")
    ):
        return None
    lado = consecuente.izquierda
    if not (
        isinstance(lado, Navegacion) and not lado.pre and isinstance(lado.origen, Variable)
        and lado.origen.nombre == "self" and lado.nombre != antecedente[0]
    ):
        return None
    return antecedente, lado.nombre


class _Distinto:
    """El valor de una condicion `self.a <> v`: cualquiera salvo `v`."""

    def __init__(self, valor: Any) -> None:
        self.valor = valor

    def __eq__(self, otro: object) -> bool:
        return False

    def __ne__(self, otro: object) -> bool:
        return otro == self.valor

    __hash__ = None  # type: ignore[assignment]


def _valores_propios(ocls: list[str | None], con_negaciones: bool = False) -> dict[str, Any]:
    """Atributo -> valor que las condiciones fijan con `self.a = v` (y `and`)."""
    from services.ocl.sintaxis import Binaria, ErrorOCL, Literal, Navegacion, Unaria, Variable, analizar

    valores: dict[str, Any] = {}

    def propio(nodo: Any) -> str | None:
        es = isinstance(nodo, Navegacion) and not nodo.pre and isinstance(nodo.origen, Variable)
        return nodo.nombre if es and nodo.origen.nombre == "self" else None

    def recorrer(nodo: Any) -> None:
        if isinstance(nodo, Binaria) and nodo.operador == "and":
            recorrer(nodo.izquierda)
            recorrer(nodo.derecha)
            return
        par = _valor_propio(nodo)
        if par is not None:
            valores.setdefault(*par)
            return
        if not con_negaciones:
            return
        if isinstance(nodo, Binaria) and nodo.operador == "<>":
            for atributo, valor in ((nodo.izquierda, nodo.derecha), (nodo.derecha, nodo.izquierda)):
                if (nombre := propio(atributo)) and isinstance(valor, Literal):
                    valores.setdefault(nombre, _Distinto(valor.valor))
        elif isinstance(nodo, Unaria) and nodo.operador == "not" and (nombre := propio(nodo.operando)):
            valores.setdefault(nombre, False)

    for ocl in ocls:
        try:
            recorrer(analizar(ocl or ""))
        except ErrorOCL:
            continue
    return valores


def _compara_dos_atributos_propios(ocl: str | None) -> bool:
    """`self.a < self.b` (o <=, >, >=): una desigualdad entre dos atributos de la instancia."""
    from services.ocl.sintaxis import Binaria, ErrorOCL, Navegacion, Variable, analizar

    try:
        arbol = analizar(ocl or "")
    except ErrorOCL:
        return False

    def propio(nodo: Any) -> bool:
        return (
            isinstance(nodo, Navegacion)
            and not nodo.pre
            and isinstance(nodo.origen, Variable)
            and nodo.origen.nombre == "self"
        )

    return (
        isinstance(arbol, Binaria)
        and arbol.operador in ("<", "<=", ">", ">=")
        and propio(arbol.izquierda)
        and propio(arbol.derecha)
    )


def _distinciones_imposibles(arbol: Any) -> list[tuple[str, str]]:
    """(entidad, instancia) de cada `E.allInstances()->forAll(b | b.a <> X.a or ...)` sin `b <> X`.

    X es una instancia de E: un rol que se llama como la entidad (`l.batch`) o `self`.
    El llamador decide si `self` ya existe (fuera de un alta de E).
    """
    from dataclasses import fields, is_dataclass

    from services.ocl.sintaxis import Binaria, Coleccion, Llamada, Navegacion, Nodo, Variable

    def menciona(nodo: Any, nombre: str) -> bool:
        if isinstance(nodo, Variable):
            return nodo.nombre == nombre
        return is_dataclass(nodo) and any(menciona(getattr(nodo, f.name), nombre) for f in fields(nodo))

    def disyuncion(nodo: Any) -> list[Any]:
        if isinstance(nodo, Binaria) and nodo.operador == "or":
            return disyuncion(nodo.izquierda) + disyuncion(nodo.derecha)
        return [nodo]

    def instancia_de(nodo: Any, entidad: str) -> str | None:
        if isinstance(nodo, Navegacion) and not nodo.pre and nodo.nombre == entidad:
            return repr(nodo)
        if isinstance(nodo, Variable) and nodo.nombre == "self":
            return "self"
        return None

    hallados: list[tuple[str, str]] = []

    def visitar(nodo: Any) -> None:
        if not isinstance(nodo, Nodo):
            return
        if (
            isinstance(nodo, Coleccion) and nodo.operacion == "forAll" and nodo.iterador
            and isinstance(nodo.origen, Llamada) and nodo.origen.nombre == "allInstances"
            and isinstance(nodo.origen.origen, Variable) and nodo.argumento is not None
        ):
            entidad, iterador = nodo.origen.origen.nombre, nodo.iterador
            instancias: set[str] = set()
            nombres: dict[str, str] = {}
            for clausula in disyuncion(nodo.argumento):
                encontrada = None
                if isinstance(clausula, Binaria) and clausula.operador == "<>":
                    for lado, otro in ((clausula.izquierda, clausula.derecha), (clausula.derecha, clausula.izquierda)):
                        if (
                            isinstance(lado, Navegacion) and not lado.pre and isinstance(lado.origen, Variable)
                            and lado.origen.nombre == iterador and isinstance(otro, Navegacion)
                            and not otro.pre and otro.nombre == lado.nombre and not menciona(otro, iterador)
                        ):
                            encontrada = instancia_de(otro.origen, entidad)
                            if encontrada:
                                nombres[encontrada] = "self" if encontrada == "self" else _mostrar_ruta(otro.origen)
                            break
                if encontrada is None:
                    instancias = set()
                    break
                instancias.add(encontrada)
            if len(instancias) == 1:
                clave = instancias.pop()
                hallados.append((entidad, nombres[clave]))
        if is_dataclass(nodo):
            for f in fields(nodo):
                visitar(getattr(nodo, f.name))

    visitar(arbol)
    return hallados


def _menciona_variable(nodo: Any, nombre: str) -> bool:
    """Si `nombre` aparece como variable libre (una entrada) en el arbol."""
    from dataclasses import fields, is_dataclass

    from services.ocl.sintaxis import Coleccion, Variable

    if isinstance(nodo, Variable):
        return nodo.nombre == nombre
    if isinstance(nodo, Coleccion) and nodo.iterador == nombre:
        # El iterador oculta a la entrada dentro de su cuerpo.
        return _menciona_variable(nodo.origen, nombre)
    return is_dataclass(nodo) and any(_menciona_variable(getattr(nodo, f.name), nombre) for f in fields(nodo))


def _valor_con_entrada_nula(
    nodo: Any, nombre: str, no_nulos: set[str], iteradores: frozenset[str] = frozenset()
) -> bool | None:
    """Valor de verdad de una condicion cuando la entrada `nombre` es null; None si no se sabe (semantica de OclVoid)."""
    from services.ocl.sintaxis import Binaria, Coleccion, Literal, Llamada, Navegacion, Unaria, Variable

    def nunca_nulo(lado: Any) -> bool:
        if isinstance(lado, Variable):
            # El iterador de `E.allInstances()->exists(c | ...)`: una instancia nunca es null.
            return lado.nombre in iteradores
        if isinstance(lado, Literal):
            return lado.tipo != "nulo"
        if isinstance(lado, Navegacion):
            return lado.nombre in no_nulos
        return isinstance(lado, Coleccion) and lado.operacion in ("size", "sum", "isEmpty", "notEmpty")

    if not _menciona_variable(nodo, nombre):
        return True if isinstance(nodo, Literal) and nodo.valor is True else None
    if isinstance(nodo, Binaria):
        operador = nodo.operador
        if operador in ("and", "or", "implies"):
            a = _valor_con_entrada_nula(nodo.izquierda, nombre, no_nulos, iteradores)
            b = _valor_con_entrada_nula(nodo.derecha, nombre, no_nulos, iteradores)
            if operador == "and":
                return False if False in (a, b) else (True if a is True and b is True else None)
            if operador == "or":
                return True if True in (a, b) else (False if a is False and b is False else None)
            if a is False or b is True:
                return True
            return False if a is True and b is False else None
        for lado, otro in ((nodo.izquierda, nodo.derecha), (nodo.derecha, nodo.izquierda)):
            if not (isinstance(lado, Variable) and lado.nombre == nombre):
                continue
            if isinstance(otro, Literal) and otro.tipo == "nulo":
                return operador == "="
            if (
                operador == "=" and isinstance(otro, Navegacion) and not otro.pre
                and isinstance(otro.origen, Variable) and otro.origen.nombre == "self"
            ):
                # `self.x = x`: el motor asigna solo si la entrada llega (y en un alta,
                # si no llega, el valor inicial). Es la convencion de la actualizacion parcial.
                return None
            if operador in ("<", "<=", ">", ">="):
                return False
            if operador in ("=", "<>") and nunca_nulo(otro):
                return operador == "<>"
        return None
    if isinstance(nodo, Unaria) and nodo.operador == "not":
        valor = _valor_con_entrada_nula(nodo.operando, nombre, no_nulos, iteradores)
        return None if valor is None else not valor
    if isinstance(nodo, Coleccion) and nodo.operacion in ("forAll", "exists") and nodo.argumento is not None:
        if _menciona_variable(nodo.origen, nombre):
            return None
        de_instancias = isinstance(nodo.origen, Llamada) and nodo.origen.nombre == "allInstances"
        return _valor_con_entrada_nula(
            nodo.argumento, nombre, no_nulos,
            iteradores | {nodo.iterador} if de_instancias and nodo.iterador else iteradores,
        )
    return None


# «o parte del nombre», «parcial», «que contenga», «fragmento»: busca por una parte del texto.
_PARTE_DEL_TEXTO = re.compile(r"\b(parte del|parte de el|parcial\w*|conteng\w*|contien\w*|fragmento)\b", re.IGNORECASE)


# Credenciales y su manejo (ADR-054): son de la plataforma, no del PIM. `token` solo como
# credencial (access_token, ...): el `token_number` de un turno es del negocio.
_ES_CREDENCIAL = re.compile(
    r"(^|_)(password|passwd|passcode|contrasena|pin|secret|clave_hash)(_|$)"
    r"|(^|_)(access|auth|refresh|session|api|reset)_token(_|$)|^(token|hashed_password|password_hash|api_key|clave)$"
)
_ES_INICIO_DE_SESION = re.compile(
    r"(^|_)(login|logout|log_in|log_out|sign_in|sign_out|signin|signout|authenticate|autenticar|iniciar_sesion)(_|$)"
)


def _analizar_o_nada(ocl: str | None, analizar: Any, error: type[Exception]) -> Any:
    """El arbol de una condicion OCL, o None si no hay OCL o no parsea (lo reporta _ocl_coherente)."""
    if not (ocl or "").strip():
        return None
    try:
        return analizar(ocl)
    except error:
        return None


def _nodos(nodo: Any) -> list[Any]:
    """Todos los nodos del arbol, en preorden."""
    from dataclasses import fields, is_dataclass

    from services.ocl.sintaxis import Nodo

    if not isinstance(nodo, Nodo):
        return []
    hijos = [getattr(nodo, f.name) for f in fields(nodo)] if is_dataclass(nodo) else []
    return [nodo] + [n for hijo in hijos for n in _nodos(hijo)]


def _cuenta_un_collect(nodo: Any) -> bool:
    """Si el arbol contiene `...->collect(...)->size()`."""
    from dataclasses import fields, is_dataclass

    from services.ocl.sintaxis import Coleccion

    if (
        isinstance(nodo, Coleccion) and nodo.operacion == "size"
        and isinstance(nodo.origen, Coleccion) and nodo.origen.operacion == "collect"
    ):
        return True
    return is_dataclass(nodo) and any(_cuenta_un_collect(getattr(nodo, f.name)) for f in fields(nodo))


def _mostrar_ruta(nodo: Any) -> str:
    from services.ocl.sintaxis import Navegacion, Variable

    if isinstance(nodo, Navegacion):
        return f"{_mostrar_ruta(nodo.origen)}.{nodo.nombre}"
    if isinstance(nodo, Variable):
        return nodo.nombre
    return "?"


def contexto_pim(cim: dict[str, Any]) -> dict[str, Any]:
    """Contexto de validacion que el Micro-QA del PIM necesita."""
    return {"cim": cim}
