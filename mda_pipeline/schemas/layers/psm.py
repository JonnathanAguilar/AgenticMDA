"""Capa PSM: el modelo fisico para la plataforma (FastAPI + PostgreSQL).

Convierte el PIM en tablas con tipos SQL, claves, restricciones y rutas de la API. Hoy lo deriva
`pim_a_psm` y no un LLM; aqui estan las reglas que lo validan.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Annotated, Any

from pydantic import BaseModel, Field, ValidationInfo, model_validator

from schemas.layers.pim import (
    MARCA_DEFECTO_ORIGEN,
    EntidadLogica,
    OperacionDominio,
    Relacion,
    RolAcceso,
    TipoLogico,
)
from schemas.layers.requisitos import PATRON_RNF, CategoriaCalidad

PATRON_IDENTIFICADOR = r"^[a-z][a-z0-9_]*$"
PATRON_REGLA = r"^RN-\d{2}$"
# Debe coincidir exactamente con el patron de operacion del PIM, que es la capa
# que lo define; aqui solo se referencia.
PATRON_OPERACION = r"^OP-\d{1,3}$"
# Ruta REST con segmentos en minusculas y parametros entre llaves.
PATRON_RUTA = r"^/[a-z0-9\-_/{}]*$"

# Nombre de campo de un contrato de API. Debe ser un identificador simple porque el
# generador de codigo lo escribe como atributo de una clase de Python.
NombreDeCampo = Annotated[str, Field(pattern=PATRON_IDENTIFICADOR)]


class PilaTecnologica(str, Enum):
    """Pilas declaradas por el esquema.

    Declarada aqui no significa disponible: la disponibilidad real la determina el
    registro de plantillas de `services.m2t_service`, que es el unico que sabe si
    existen plantillas para una combinacion. `EXPRESS_POSTGRESQL` permanece
    declarada como ampliacion prevista pero no es elegible en el prototipo.

    Ambas usan PostgreSQL, de modo que un unico conjunto de tipos SQL sirve para
    las dos.
    """

    FASTAPI_POSTGRESQL = "fastapi_postgresql"
    EXPRESS_POSTGRESQL = "express_postgresql"


class EstiloArquitectonico(str, Enum):
    """Organizacion interna del proyecto generado, ortogonal a la pila.

    Desde la reunion 01 (ADR-020) el estilo lo recomienda el agente arquitecto y lo
    elige el usuario, entre los dos declarados. La variante hexagonal comparte la pila
    Python —y con ella el Micro-QA basado en `ast`—: demuestra que un mismo PIM produce
    PSM distintos segun la arquitectura elegida.
    """

    POR_CAPAS = "por_capas"
    HEXAGONAL = "hexagonal"


class TipoSQL(str, Enum):
    """Tipos de columna de PostgreSQL admitidos.

    Subconjunto deliberadamente acotado: cubre lo que los dominios
    administrativos del corpus necesitan y evita que el modelo proponga tipos
    exoticos que las plantillas no sabrian mapear al ORM.
    """

    TEXT = "TEXT"
    VARCHAR = "VARCHAR"
    INTEGER = "INTEGER"
    BIGINT = "BIGINT"
    SERIAL = "SERIAL"
    NUMERIC = "NUMERIC"
    BOOLEAN = "BOOLEAN"
    DATE = "DATE"
    TIMESTAMP = "TIMESTAMP"
    UUID = "UUID"
    JSONB = "JSONB"


class AccionIntegridad(str, Enum):
    """Comportamiento de una clave foranea al borrar la fila referenciada."""

    RESTRICT = "RESTRICT"
    CASCADE = "CASCADE"
    SET_NULL = "SET NULL"
    NO_ACTION = "NO ACTION"


class TipoRestriccion(str, Enum):
    """Clase de restriccion declarativa sobre una tabla."""

    UNICA = "unica"
    VERIFICACION = "verificacion"


class MetodoHTTP(str, Enum):
    """Verbos HTTP admitidos en las rutas generadas."""

    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"


class ClaseDefecto(str, Enum):
    """Naturaleza de un valor por defecto: dato o expresion del motor."""

    LITERAL = "literal"
    FUNCION = "funcion"
    # El siguiente numero de una secuencia propia de la columna (F5, OE4): el valor
    # 'consecutivo' del PIM. `valor` es el nombre de la secuencia.
    SECUENCIA = "secuencia"


class FuncionDefecto(str, Enum):
    """Expresiones de PostgreSQL admitidas como valor por defecto.

    Enumeracion cerrada: cualquier otra expresion seria texto SQL libre, que es
    exactamente lo que produjo `DEFAULT owner` —un literal sin comillas que
    PostgreSQL interpreto como referencia a una columna— (Fase 7, hallazgo 3).
    """

    CURRENT_TIMESTAMP = "CURRENT_TIMESTAMP"
    CURRENT_DATE = "CURRENT_DATE"
    GEN_RANDOM_UUID = "gen_random_uuid()"


# Tipo de columna que produce cada funcion.
_TIPO_DE_FUNCION: dict[FuncionDefecto, str] = {
    FuncionDefecto.CURRENT_TIMESTAMP: "TIMESTAMP",
    FuncionDefecto.CURRENT_DATE: "DATE",
    FuncionDefecto.GEN_RANDOM_UUID: "UUID",
}


class ValorPorDefecto(BaseModel):
    """Valor por defecto de una columna, estructurado para que no sea SQL libre.

    Un literal es un DATO: la plantilla lo escribe entre comillas cuando el tipo lo
    exige, de modo que el modelo nunca decide la sintaxis SQL. Una funcion es una
    expresion de una lista cerrada.
    """

    clase: ClaseDefecto = Field(
        description="'literal' para un dato fijo, 'funcion' para una expresion del motor."
    )
    valor: str = Field(
        min_length=1,
        description=(
            "Si es literal, el dato SIN comillas, en el formato del tipo de la "
            "columna: '0', '19.99', 'true', 'emitida', '2024-01-31'. Si es funcion, "
            "una de: CURRENT_TIMESTAMP, CURRENT_DATE, gen_random_uuid()."
        ),
    )


def literal_admitido(valor: str, tipo: TipoSQL) -> bool:
    """Comprueba que un literal se pueda escribir como valor del tipo de columna."""
    try:
        if tipo in (TipoSQL.INTEGER, TipoSQL.BIGINT):
            int(valor)
        elif tipo is TipoSQL.NUMERIC:
            Decimal(valor)
        elif tipo is TipoSQL.BOOLEAN:
            return valor.lower() in {"true", "false"}
        elif tipo is TipoSQL.DATE:
            date.fromisoformat(valor)
        elif tipo is TipoSQL.TIMESTAMP:
            datetime.fromisoformat(valor)
        elif tipo is TipoSQL.UUID:
            uuid.UUID(valor)
        elif tipo is TipoSQL.JSONB:
            json.loads(valor)
    except (ValueError, InvalidOperation):
        return False
    return True


class Columna(BaseModel):
    """Columna fisica de una tabla."""

    nombre: str = Field(
        pattern=PATRON_IDENTIFICADOR, description="Nombre de la columna en snake_case."
    )
    tipo_sql: TipoSQL = Field(description="Tipo de PostgreSQL.")
    longitud: int | None = Field(
        default=None,
        gt=0,
        description="Longitud para VARCHAR. Nulo en los demas tipos.",
    )
    precision: str | None = Field(
        default=None,
        description="Precision y escala para NUMERIC, en formato '12,2'. Nulo si no aplica.",
    )
    nulable: bool = Field(description="True si la columna admite NULL.")
    clave_primaria: bool = Field(
        default=False, description="True si forma parte de la clave primaria."
    )
    valor_por_defecto: ValorPorDefecto | None = Field(
        default=None,
        description=(
            "Valor por defecto, si existe. Nulo en las columnas SERIAL, que ya se "
            "autoincrementan."
        ),
    )
    descripcion: str = Field(min_length=5, description="Que almacena la columna.")

    @model_validator(mode="after")
    def _defecto_coherente_con_el_tipo(self) -> Columna:
        defecto = self.valor_por_defecto
        if defecto is None:
            return self
        if self.tipo_sql is TipoSQL.SERIAL:
            raise ValueError(
                f"La columna '{self.nombre}' es SERIAL y declara valor_por_defecto: "
                "SERIAL ya se autoincrementa. Deja valor_por_defecto nulo."
            )
        if defecto.clase is ClaseDefecto.SECUENCIA:
            if self.tipo_sql not in (TipoSQL.INTEGER, TipoSQL.BIGINT):
                raise ValueError(
                    f"La columna '{self.nombre}' numera con una secuencia pero es "
                    f"{self.tipo_sql.value}: una secuencia solo da enteros."
                )
            if not re.fullmatch(PATRON_IDENTIFICADOR, defecto.valor):
                raise ValueError(
                    f"La secuencia de '{self.nombre}' se llama '{defecto.valor}', que no es un "
                    "identificador valido."
                )
            return self
        if defecto.clase is ClaseDefecto.FUNCION:
            try:
                funcion = FuncionDefecto(defecto.valor)
            except ValueError:
                raise ValueError(
                    f"La columna '{self.nombre}' declara la funcion por defecto "
                    f"'{defecto.valor}', que no esta admitida. Funciones admitidas: "
                    f"{[f.value for f in FuncionDefecto]}. Para un dato fijo usa "
                    "clase 'literal'."
                ) from None
            if self.tipo_sql.value != _TIPO_DE_FUNCION[funcion]:
                raise ValueError(
                    f"La funcion '{funcion.value}' produce un valor "
                    f"{_TIPO_DE_FUNCION[funcion]}, no {self.tipo_sql.value} "
                    f"(columna '{self.nombre}')."
                )
            return self
        if not literal_admitido(defecto.valor, self.tipo_sql):
            raise ValueError(
                f"El literal por defecto '{defecto.valor}' de la columna '{self.nombre}' "
                f"no es un valor valido de tipo {self.tipo_sql.value}. Escribe el dato "
                "sin comillas y en el formato del tipo (ej. '0', '19.99', 'true', "
                "'2024-01-31')."
            )
        if (
            self.tipo_sql is TipoSQL.VARCHAR
            and self.longitud is not None
            and len(defecto.valor) > self.longitud
        ):
            raise ValueError(
                f"El literal por defecto de '{self.nombre}' excede su longitud "
                f"VARCHAR({self.longitud})."
            )
        return self


class ClaveForanea(BaseModel):
    """Referencia de integridad hacia otra tabla del mismo esquema."""

    columna: str = Field(
        pattern=PATRON_IDENTIFICADOR, description="Columna local que referencia."
    )
    tabla_referenciada: str = Field(
        pattern=PATRON_IDENTIFICADOR, description="Tabla destino, declarada en este PSM."
    )
    columna_referenciada: str = Field(
        pattern=PATRON_IDENTIFICADOR, description="Columna destino, existente en esa tabla."
    )
    al_borrar: AccionIntegridad = Field(
        description="Comportamiento al eliminar la fila referenciada."
    )


class Restriccion(BaseModel):
    """Restriccion declarativa que materializa una regla del negocio."""

    nombre: str = Field(
        pattern=PATRON_IDENTIFICADOR, description="Nombre de la restriccion en snake_case."
    )
    tipo: TipoRestriccion = Field(description="Clase de restriccion.")
    expresion: str = Field(
        min_length=3,
        description=(
            "Para 'unica', las columnas separadas por coma. Para 'verificacion', "
            "la condicion SQL del CHECK."
        ),
    )
    origen_cim: str | None = Field(
        default=None,
        pattern=PATRON_REGLA,
        description=(
            "Identificador de la regla de negocio del CIM que esta restriccion "
            "hace cumplir, si proviene de una. Ej: 'RN-05'. Nulo en las "
            "restricciones puramente tecnicas."
        ),
    )
    # F8 (OE4): una unicidad de varias columnas con alguna opcional (nombre, talla, color)
    # trata los nulos como iguales; si no, dos «Arroz» sin talla ni color no chocan.
    nulos_iguales: bool = Field(
        default=False,
        description="Solo para 'unica': true para que dos filas con nulo en la misma columna choquen.",
    )
    # F13 (OE4): lo que la API responde cuando la base rechaza los datos; antes el usuario
    # leia «incumplen la restriccion 'ck_suppliers_name_longitud'».
    mensaje: str | None = Field(
        default=None, max_length=400, description="El rechazo en el idioma del negocio. Se deriva del PIM."
    )


class Indice(BaseModel):
    """Indice de consulta: la tactica de un RNF de eficiencia de desempeno (M6d, ADR-048)."""

    nombre: str = Field(pattern=PATRON_IDENTIFICADOR)
    columnas: list[str] = Field(min_length=1)
    origen_rnf: str = Field(pattern=PATRON_RNF, description="RNF del CIM que lo motiva.")


class Tabla(BaseModel):
    """Tabla fisica derivada de una entidad logica del PIM."""

    nombre: str = Field(
        pattern=PATRON_IDENTIFICADOR,
        description="Nombre de la tabla en snake_case, normalmente en plural.",
    )
    origen_pim: str = Field(
        pattern=PATRON_IDENTIFICADOR,
        description=(
            "OBLIGATORIO. Identificador de la entidad logica del PIM que esta tabla "
            "materializa. No crear tablas sin entidad de origen."
        ),
    )
    columnas: list[Columna] = Field(min_length=1, description="Columnas de la tabla.")
    claves_foraneas: list[ClaveForanea] = Field(
        default_factory=list, description="Referencias de integridad."
    )
    restricciones: list[Restriccion] = Field(
        default_factory=list, description="Restricciones declarativas."
    )
    # Desde M6d: solo los deriva la tactica de un RNF; vacios en los PSM anteriores.
    indices: list[Indice] = Field(default_factory=list)

    @model_validator(mode="after")
    def _coherencia_interna(self) -> Tabla:
        nombres = [columna.nombre for columna in self.columnas]
        duplicados = sorted({n for n in nombres if nombres.count(n) > 1})
        if duplicados:
            raise ValueError(
                f"La tabla '{self.nombre}' tiene columnas duplicadas: {duplicados}."
            )

        # Sin clave primaria el ORM no puede mapear la tabla ni las plantillas
        # generar las operaciones de lectura por identificador.
        if not any(columna.clave_primaria for columna in self.columnas):
            raise ValueError(
                f"La tabla '{self.nombre}' no declara ninguna columna con "
                "clave_primaria=true. Toda tabla necesita clave primaria."
            )

        sin_columna = sorted({c for i in self.indices for c in i.columnas} - set(nombres))
        if sin_columna:
            raise ValueError(
                f"La tabla '{self.nombre}' declara indices sobre columnas que no existen: {sin_columna}."
            )

        ausentes = sorted(
            {clave.columna for clave in self.claves_foraneas} - set(nombres)
        )
        if ausentes:
            raise ValueError(
                f"La tabla '{self.nombre}' declara claves foraneas sobre columnas "
                f"que no existen: {ausentes}. Columnas declaradas: {sorted(nombres)}."
            )

        # Clave primaria que la base debe generar. Con una sola columna de clave que
        # no es a la vez clave foranea, nadie mas le asigna valor: si es entera y no
        # es SERIAL, o UUID sin gen_random_uuid(), el primer INSERT falla con
        # NotNullViolation (Fase 6, hallazgo 4). Las claves de texto se admiten: son
        # identificadores naturales que aporta el cliente.
        primarias = [c for c in self.columnas if c.clave_primaria]
        columnas_fk = {clave.columna for clave in self.claves_foraneas}
        if len(primarias) == 1 and primarias[0].nombre not in columnas_fk:
            pk = primarias[0]
            if pk.tipo_sql in (TipoSQL.INTEGER, TipoSQL.BIGINT):
                raise ValueError(
                    f"La clave primaria '{self.nombre}.{pk.nombre}' es {pk.tipo_sql.value} "
                    "y nada le asigna valor al insertar. Usa tipo_sql SERIAL para que "
                    "la base la autoincremente."
                )
            if pk.tipo_sql is TipoSQL.UUID and (
                pk.valor_por_defecto is None
                or pk.valor_por_defecto.valor != FuncionDefecto.GEN_RANDOM_UUID.value
            ):
                raise ValueError(
                    f"La clave primaria UUID '{self.nombre}.{pk.nombre}' necesita "
                    "valor_por_defecto con clase 'funcion' y valor 'gen_random_uuid()'."
                )

        for columna in self.columnas:
            if columna.tipo_sql is TipoSQL.VARCHAR and columna.longitud is None:
                raise ValueError(
                    f"La columna '{self.nombre}.{columna.nombre}' es VARCHAR pero no "
                    "declara 'longitud'."
                )
            if columna.tipo_sql is TipoSQL.NUMERIC and not columna.precision:
                raise ValueError(
                    f"La columna '{self.nombre}.{columna.nombre}' es NUMERIC pero no "
                    "declara 'precision' (formato '12,2')."
                )
        return self


class CampoDerivado(BaseModel):
    """Campo de salida calculado que no es columna ni entrada: un total, un conteo."""

    nombre: str = Field(pattern=PATRON_IDENTIFICADOR, description="Nombre en snake_case.")
    tipo_logico: TipoLogico = Field(
        description="Tipo del valor calculado: entero, decimal, texto, fecha..."
    )
    descripcion: str = Field(min_length=5, description="Como se calcula.")

    @model_validator(mode="after")
    def _escalar(self) -> CampoDerivado:
        if self.tipo_logico is TipoLogico.LISTA:
            raise ValueError(
                f"El campo derivado '{self.nombre}' no puede ser de tipo 'lista': la "
                "salida de una ruta es un objeto con campos escalares."
            )
        return self


class DetalleRuta(BaseModel):
    """Las lineas que una ruta de cabecera devuelve dentro de su respuesta (F10, OE4).

    En la primera corrida del OE4 la consulta de una venta no traia sus lineas: la
    devolucion pedia un identificador de linea que ninguna pantalla mostraba.
    """

    campo: str = Field(pattern=PATRON_IDENTIFICADOR, description="Campo de la respuesta: 'sale_lines'.")
    entidad: str = Field(pattern=PATRON_IDENTIFICADOR, description="Entidad del PIM de cada linea.")
    tabla: str = Field(pattern=PATRON_IDENTIFICADOR, description="Tabla de las lineas.")
    foranea: str = Field(pattern=PATRON_IDENTIFICADOR, description="Columna de la linea que apunta a la cabecera.")


class RutaAPI(BaseModel):
    """Endpoint que expone una operacion de dominio del PIM."""

    metodo: MetodoHTTP = Field(description="Verbo HTTP.")
    ruta: str = Field(
        pattern=PATRON_RUTA,
        description="Ruta en minusculas, con parametros entre llaves. Ej: '/invoices/{id}'.",
    )
    origen_pim: str = Field(
        pattern=PATRON_OPERACION,
        description=(
            "OBLIGATORIO. Identificador de la operacion de dominio del PIM que esta "
            "ruta expone. Ej: 'OP-03'. No crear rutas sin operacion de origen."
        ),
    )
    descripcion: str = Field(min_length=10, description="Que hace el endpoint.")
    # El patron se aplica a cada ELEMENTO de la lista y viaja en el JSON Schema como
    # `items.pattern`. Sin el, el modelo puede devolver nombres compuestos del estilo
    # 'invoice.number', que el generador de codigo escribe tal cual como atributo de
    # una clase y producen un archivo que no compila. Es una restriccion sintactica y
    # por tanto su lugar es el esquema, no el validador ni la plantilla: asi el error
    # se vuelve imposible en lugar de detectable.
    esquema_entrada: list[NombreDeCampo] = Field(
        default_factory=list,
        description=(
            "Campos que el cuerpo o los parametros aceptan, en snake_case simple. "
            "Cada uno debe ser una ENTRADA de la operacion de origen en el PIM. "
            "Vacio si no recibe. No usar nombres compuestos con punto ni corchetes."
        ),
    )
    esquema_salida: list[NombreDeCampo] = Field(
        min_length=1,
        description=(
            "Campos que el endpoint devuelve, en snake_case simple. Cada uno debe ser "
            "una entrada de la operacion, una columna de la tabla de su entidad "
            "propietaria o un campo declarado en 'campos_derivados'."
        ),
    )
    campos_derivados: list[CampoDerivado] = Field(
        default_factory=list,
        description=(
            "Campos de salida calculados (totales, conteos) que no son columna ni "
            "entrada, con su tipo. Vacio si la salida solo devuelve columnas."
        ),
    )
    codigo_exito: int = Field(
        ge=200, le=299, description="Codigo HTTP de respuesta satisfactoria."
    )
    detalles: list[DetalleRuta] = Field(
        default_factory=list,
        description="Lineas que la respuesta incluye (consulta o alta de una cabecera). Se derivan del PIM.",
    )


class MarcaColumna(BaseModel):
    """Detalle fisico de una columna que el usuario fijo a mano (ADR-029)."""

    tipo_sql: TipoSQL | None = None
    longitud: int | None = Field(default=None, gt=0)
    precision: str | None = Field(default=None, pattern=r"^\d{1,2},\d{1,2}$")


class MarcaClave(BaseModel):
    """Comportamiento de una clave foranea que el usuario fijo a mano."""

    al_borrar: AccionIntegridad


class MarcasPSM(BaseModel):
    """Marcas del PSM en el sentido de MDA: anotaciones de plataforma sobre el PIM.

    El PSM se deriva del PIM sin LLM (ADR-029). Lo unico que el usuario decide en
    esta capa son detalles fisicos, y quedan aqui para que sobrevivan a cada nueva
    derivacion. Las claves usan la identidad del PIM, `entidad.columna`, y no el
    nombre de la tabla: asi siguen valiendo si el nombre de la tabla cambia.
    """

    columnas: dict[str, MarcaColumna] = Field(default_factory=dict)
    claves: dict[str, MarcaClave] = Field(default_factory=dict)
    # Desde M6d: las tacticas derivadas que el usuario retiro, como 'RNF-02:bitacora_de_auditoria'.
    tacticas_retiradas: list[str] = Field(default_factory=list)


class Tactica(str, Enum):
    """Catalogo cerrado de tacticas de calidad (Bass et al.) que la plataforma realiza (M6d)."""

    INDICES_DE_CONSULTA = "indices_de_consulta"
    TIEMPO_DE_RESPUESTA = "tiempo_de_respuesta"
    BITACORA_DE_AUDITORIA = "bitacora_de_auditoria"
    CONTROL_DE_ACCESO = "control_de_acceso"
    CLAVES_CIFRADAS = "claves_cifradas"
    TRANSACCION_POR_OPERACION = "transaccion_por_operacion"
    VALIDACION_DE_ENTRADAS = "validacion_de_entradas"
    MENSAJES_DEL_NEGOCIO = "mensajes_del_negocio"
    CONTRATO_OPENAPI = "contrato_openapi"
    CONTENEDORES = "contenedores"
    ESTILO_ARQUITECTONICO = "estilo_arquitectonico"
    CRITERIOS_DE_ACEPTACION = "criterios_de_aceptacion"


class RealizacionTactica(str, Enum):
    """Como se cumple una tactica en el sistema generado."""

    # Cambia el PSM y el codigo: indices, tabla y registro de la bitacora.
    DERIVADA = "derivada"
    # La garantiza la plataforma en toda aplicacion generada; se cita la evidencia.
    PLATAFORMA = "plataforma"
    # La comprueba la Macro-QA con la cifra del criterio medible.
    VERIFICADA = "verificada"


class TacticaPSM(BaseModel):
    """Un RNF del CIM llevado a una tactica de la plataforma (RNF -> tactica, M6d)."""

    rnf: str = Field(pattern=PATRON_RNF)
    categoria: CategoriaCalidad
    tactica: Tactica
    realizacion: RealizacionTactica
    descripcion: str = Field(min_length=10)
    # Lo que la materializa o la evidencia: indices, tablas o archivos generados.
    elementos: list[str] = Field(default_factory=list)
    umbral_segundos: float | None = Field(default=None, gt=0)

    @property
    def clave(self) -> str:
        return f"{self.rnf}:{self.tactica.value}"


class RNFSinTactica(BaseModel):
    """Un RNF que ninguna tactica del catalogo cubre: se informa, no se oculta."""

    rnf: str = Field(pattern=PATRON_RNF)
    categoria: CategoriaCalidad
    motivo: str = Field(min_length=10)


class ModeloLogicoPSM(BaseModel):
    """Los contratos del PIM refinados para la plataforma (M1).

    El PSM no es solo el esquema fisico y la superficie HTTP: el M2T necesita tambien la
    firma y el contrato de cada operacion (entradas, resultado, pre y postcondiciones en
    OCL), los atributos de cada entidad (valores admitidos, valor inicial) y sus
    relaciones. La transformacion PIM -> PSM los lleva aqui, junto con las tablas y las
    rutas que los materializan, para que el codigo se genere leyendo SOLO el PSM: es el
    PSM como PIM marcado y refinado para la plataforma (MDA Guide, perfiles).
    """

    resumen: str
    entidades: list[EntidadLogica]
    relaciones: list[Relacion]
    operaciones: list[OperacionDominio]


class DuenoPSM(BaseModel):
    """Un rol cuyos usuarios son filas de una entidad: actua sobre la suya (M6g, P4)."""

    entidad: str = Field(pattern=PATRON_IDENTIFICADOR)
    tabla: str = Field(pattern=PATRON_IDENTIFICADOR)
    # Columna del identificador natural: el usuario inicia sesion con su valor.
    columna: str = Field(pattern=PATRON_IDENTIFICADOR)
    # operacion -> entradas que la sesion pone cuando la ejecuta este rol (p. ej. client_id).
    entradas: dict[str, list[str]] = Field(default_factory=dict)


class SeguridadPSM(BaseModel):
    """El modelo de acceso del PIM mapeado al mecanismo de la plataforma (M1)."""

    mecanismo: str = Field(
        default="token_hmac",
        description="Inicio de sesion con usuario y clave; token firmado con HMAC; 401 y 403.",
    )
    roles: list[RolAcceso] = Field(min_length=1)
    # operacion del PIM -> roles; la ruta que la expone lleva su `origen_pim`.
    permisos: dict[str, list[str]] = Field(default_factory=dict)
    # M6g: rol -> como se liga cada usuario a su fila y que entradas pone la sesion.
    duenos: dict[str, DuenoPSM] = Field(default_factory=dict)


class PresentacionPSM(BaseModel):
    """Lo que la interfaz muestra del negocio: nombre, descripcion y etiquetas (M1)."""

    dominio: str = ""
    resumen: str = ""
    # entidad del PIM -> termino del glosario del CIM, que el PIM ya trae.
    etiquetas: dict[str, str] = Field(default_factory=dict)


class PoliticaPSM(BaseModel):
    """Una regla de calculo intercambiable (Strategy): una marca sobre el PIM (M1)."""

    regla: str = Field(pattern=r"^RN-\d{2}$")
    operaciones: list[str] = Field(min_length=1)
    enunciado: str | None = None
    variantes: list[str] = Field(default_factory=list)


class PSMArtifact(BaseModel):
    """Modelo Especifico de la Plataforma completo."""

    # Desde R2-F2. Vacias en los PSM anteriores y en los que nadie anoto.
    marcas: MarcasPSM = Field(
        default_factory=MarcasPSM,
        description="Detalles fisicos fijados por el usuario. No los escribe ningun modelo.",
    )

    pila: PilaTecnologica = Field(
        description=(
            "Pila tecnologica. NO la eliges: viene dada en la peticion y debes "
            "reproducirla literalmente."
        )
    )
    estilo_arquitectonico: EstiloArquitectonico = Field(
        default=EstiloArquitectonico.POR_CAPAS,
        description=(
            "Organizacion interna del proyecto. NO la eliges: viene dada en la "
            "peticion. Tiene valor por defecto para no invalidar los artefactos "
            "producidos antes de la Fase 5."
        ),
    )
    justificacion_pila: str = Field(
        min_length=30,
        description=(
            "Por que el mapeo fisico que propones se ajusta a esa pila y a ese "
            "dominio, en espanol. No justifica la eleccion de la pila, que no es "
            "tuya, sino las decisiones de mapeo que si lo son."
        ),
    )
    tablas: list[Tabla] = Field(min_length=2, description="Esquema fisico de datos.")
    rutas: list[RutaAPI] = Field(min_length=3, description="Superficie de la API.")
    estructura_directorios: list[str] = Field(
        min_length=3,
        description=(
            "Rutas relativas de los directorios y archivos del proyecto generado. "
            "Ej: 'app/models/invoice.py'."
        ),
    )

    # Desde M1: lo que el M2T leia del PIM, del CIM y de la capa PATRONES. Vacias en
    # los PSM anteriores; el codigo de un PSM sin `modelo_logico` no se puede generar.
    modelo_logico: ModeloLogicoPSM | None = None
    seguridad: SeguridadPSM | None = None
    presentacion: PresentacionPSM = Field(default_factory=PresentacionPSM)
    politicas: list[PoliticaPSM] = Field(default_factory=list)

    # Desde M6d: los RNF del CIM como tacticas de la plataforma (ADR-048). Vacias en
    # los PSM anteriores y en los que se derivaron sin los RNF.
    tacticas: list[TacticaPSM] = Field(default_factory=list)
    rnf_sin_tactica: list[RNFSinTactica] = Field(default_factory=list)

    # ----------------------------------------------------------------------
    # Coherencia interna
    # ----------------------------------------------------------------------

    @model_validator(mode="after")
    def _nombres_unicos(self) -> PSMArtifact:
        nombres = [tabla.nombre for tabla in self.tablas]
        duplicados = sorted({n for n in nombres if nombres.count(n) > 1})
        if duplicados:
            raise ValueError(f"Hay tablas con nombre duplicado: {duplicados}.")

        endpoints = [(ruta.metodo.value, ruta.ruta) for ruta in self.rutas]
        repetidos = sorted({f"{m} {r}" for m, r in endpoints if endpoints.count((m, r)) > 1})
        if repetidos:
            raise ValueError(
                f"Hay rutas duplicadas (mismo metodo y ruta): {repetidos}."
            )
        return self

    @model_validator(mode="after")
    def _tacticas_coherentes(self) -> PSMArtifact:
        """Cada indice traza a una tactica de su RNF, y cada tactica aparece una vez."""
        claves = [t.clave for t in self.tacticas]
        repetidas = sorted({c for c in claves if claves.count(c) > 1})
        if repetidas:
            raise ValueError(f"Tacticas repetidas: {repetidas}.")
        con_indices = {t.rnf for t in self.tacticas if t.tactica is Tactica.INDICES_DE_CONSULTA}
        huerfanos = sorted({i.nombre for tabla in self.tablas for i in tabla.indices if i.origen_rnf not in con_indices})
        if huerfanos:
            raise ValueError(f"Indices sin la tactica de su RNF: {huerfanos}.")
        return self

    @model_validator(mode="after")
    def _claves_foraneas_resuelven(self) -> PSMArtifact:
        """Toda clave foranea apunta a una tabla y columna que existen."""
        columnas_por_tabla = {
            tabla.nombre: {columna.nombre for columna in tabla.columnas}
            for tabla in self.tablas
        }

        problemas: list[str] = []
        for tabla in self.tablas:
            for clave in tabla.claves_foraneas:
                destino = f"{clave.tabla_referenciada}.{clave.columna_referenciada}"
                if clave.tabla_referenciada not in columnas_por_tabla:
                    problemas.append(
                        f"{tabla.nombre}.{clave.columna} -> tabla '{clave.tabla_referenciada}' inexistente"
                    )
                elif clave.columna_referenciada not in columnas_por_tabla[clave.tabla_referenciada]:
                    problemas.append(
                        f"{tabla.nombre}.{clave.columna} -> columna '{destino}' inexistente"
                    )

        if problemas:
            raise ValueError(
                f"Estas claves foraneas no resuelven: {problemas}. Tablas y columnas "
                f"disponibles: { {t: sorted(c) for t, c in columnas_por_tabla.items()} }."
            )
        return self

    # ----------------------------------------------------------------------
    # Conformidad con la plataforma objetivo
    # ----------------------------------------------------------------------

    @model_validator(mode="after")
    def _respeta_la_plataforma_objetivo(self, info: ValidationInfo) -> PSMArtifact:
        """La pila y el estilo del PSM deben ser los configurados."""
        objetivo = (info.context or {}).get("objetivo") if info.context else None
        if not objetivo:
            return self

        pila_esperada = objetivo.get("pila")
        if pila_esperada is not None and self.pila.value != str(
            getattr(pila_esperada, "value", pila_esperada)
        ):
            raise ValueError(
                f"La pila '{self.pila.value}' no es la solicitada. La pila viene dada "
                f"en la peticion y no se elige: debe ser "
                f"'{getattr(pila_esperada, 'value', pila_esperada)}'."
            )

        estilo_esperado = objetivo.get("estilo")
        if estilo_esperado is not None and self.estilo_arquitectonico.value != str(
            getattr(estilo_esperado, "value", estilo_esperado)
        ):
            raise ValueError(
                f"El estilo arquitectonico '{self.estilo_arquitectonico.value}' no es "
                f"el solicitado. Debe ser "
                f"'{getattr(estilo_esperado, 'value', estilo_esperado)}'."
            )
        return self

    # ----------------------------------------------------------------------
    # Coherencia con el PIM (trazabilidad simetrica)
    # ----------------------------------------------------------------------

    @model_validator(mode="after")
    def _trazabilidad_con_el_pim(self, info: ValidationInfo) -> PSMArtifact:
        pim = (info.context or {}).get("pim") if info.context else None
        if not pim:
            # Sin PIM en el contexto solo se valida la coherencia interna. El
            # grafo siempre provee el contexto.
            return self

        entidades = {entidad["identificador"] for entidad in pim.get("entidades", [])}
        operaciones = {op["identificador"] for op in pim.get("operaciones", [])}

        # 1. Ninguna tabla inventada.
        tablas_ajenas = sorted({t.origen_pim for t in self.tablas} - entidades)
        if tablas_ajenas:
            raise ValueError(
                f"Estas tablas declaran un origen_pim que no es una entidad del PIM: "
                f"{tablas_ajenas}. Entidades disponibles: {sorted(entidades)}."
            )

        # 2. TOTALIDAD: ninguna entidad logica sin materializar.
        materializadas = {tabla.origen_pim for tabla in self.tablas}
        sin_tabla = sorted(entidades - materializadas)
        if sin_tabla:
            raise ValueError(
                f"Estas entidades del PIM no tienen ninguna tabla que las "
                f"materialice: {sin_tabla}. Cada entidad logica debe tener al menos "
                "una tabla."
            )

        # 3. Ninguna ruta inventada.
        rutas_ajenas = sorted({r.origen_pim for r in self.rutas} - operaciones)
        if rutas_ajenas:
            raise ValueError(
                f"Estas rutas declaran un origen_pim que no es una operacion del PIM: "
                f"{rutas_ajenas}. Operaciones disponibles: {sorted(operaciones)}."
            )

        # 4. TOTALIDAD: ninguna operacion sin exponer.
        expuestas = {ruta.origen_pim for ruta in self.rutas}
        sin_ruta = sorted(operaciones - expuestas)
        if sin_ruta:
            raise ValueError(
                f"Estas operaciones del PIM no se exponen en ninguna ruta: "
                f"{sin_ruta}. Cada operacion de dominio debe tener al menos una ruta."
            )

        # 5. Todo campo de una ruta tiene procedencia, y por tanto tipo. Antes un
        # campo sin procedencia se tipaba como texto en silencio y la respuesta
        # fallaba en ejecucion (Fase 6, hallazgo 3); y un campo de entrada que no es
        # entrada de la operacion se aceptaba y se descartaba sin llegar al servicio.
        self._campos_con_procedencia(pim)
        return self

    @model_validator(mode="after")
    def _invariantes_como_check(self, info: ValidationInfo) -> PSMArtifact:
        """Cada invariante OCL simple del PIM tiene su CHECK en la tabla (ADR-022)."""
        from services.ocl.sql import a_check, normalizar

        pim = (info.context or {}).get("pim") if info.context else None
        if not pim:
            return self
        faltan: list[str] = []
        for entidad in pim.get("entidades", []):
            for tabla in (t for t in self.tablas if t.origen_pim == entidad["identificador"]):
                columnas = {c.nombre for c in tabla.columnas}
                escritas = {
                    normalizar(r.expresion)
                    for r in tabla.restricciones
                    if r.tipo is TipoRestriccion.VERIFICACION
                }
                for invariante in entidad.get("invariantes", []):
                    expresion = a_check(invariante.get("ocl", ""), columnas)
                    if expresion is not None and normalizar(expresion) not in escritas:
                        faltan.append(f"{tabla.nombre}: {expresion} ({invariante.get('origen_cim')})")
        if faltan:
            raise ValueError(f"Estas invariantes del PIM no tienen su CHECK en el PSM: {faltan}.")
        return self

    @model_validator(mode="after")
    def _modelo_logico_del_pim(self, info: ValidationInfo) -> PSMArtifact:
        """Los contratos que lleva el PSM son los del PIM, sin agregar ni quitar (M1)."""
        pim = (info.context or {}).get("pim") if info.context else None
        if not pim or self.modelo_logico is None:
            return self
        problemas: list[str] = []
        for seccion in ("entidades", "relaciones", "operaciones"):
            del_pim = sorted(e["identificador"] for e in pim.get(seccion, []))
            del_psm = sorted(e.identificador for e in getattr(self.modelo_logico, seccion))
            if del_pim != del_psm:
                problemas.append(f"{seccion}: PIM {del_pim}, PSM {del_psm}")
        if problemas:
            raise ValueError("El modelo logico del PSM no es el del PIM: " + "; ".join(problemas) + ".")
        return self

    @model_validator(mode="after")
    def _conforme_a_su_derivacion(self, info: ValidationInfo) -> PSMArtifact:
        """El PSM es el que se deriva del PIM con sus marcas, en lo que el PIM decide (R4).

        El PSM se obtiene sin LLM (ADR-029); el usuario solo cambia detalles fisicos, que
        quedan como marcas. Por eso un tipo, una accion al borrar o un verbo HTTP distintos
        de los que da la derivacion con esas mismas marcas no son una decision: son un
        defecto. Solo se comparan los elementos que existen en ambos (las tacticas de los RNF
        pueden agregar tablas o columnas que esta comprobacion no reconstruye).
        """
        contexto = info.context or {}
        pim, derivacion = contexto.get("pim"), contexto.get("derivacion")
        if not pim or derivacion is None:
            return self
        try:
            from services.transformaciones.pim_a_psm import pim_a_psm

            derivado, _ = pim_a_psm(
                pim,
                estilo=self.estilo_arquitectonico,
                pila=self.pila,
                marcas=self.marcas.model_dump(mode="json"),
                patrones=derivacion.get("patrones"),
                no_funcionales=derivacion.get("no_funcionales"),
            )
        except Exception:  # noqa: BLE001 - un PIM que no se deriva lo reportan las otras reglas
            return self
        problemas: list[str] = []
        tablas = {t["nombre"]: t for t in derivado.get("tablas", [])}
        for tabla in self.tablas:
            esperada = tablas.get(tabla.nombre)
            if not esperada:
                continue
            columnas = {c["nombre"]: c for c in esperada.get("columnas", [])}
            for columna in tabla.columnas:
                otra = columnas.get(columna.nombre)
                if otra and (columna.tipo_sql.value, columna.precision) != (otra["tipo_sql"], otra.get("precision")):
                    tiene = columna.tipo_sql.value + (f"({columna.precision})" if columna.precision else "")
                    debe = otra["tipo_sql"] + (f"({otra['precision']})" if otra.get("precision") else "")
                    problemas.append(f"{tabla.nombre}.{columna.nombre} es {tiene}; del PIM se deriva {debe}")
            claves = {fk["columna"]: fk for fk in esperada.get("claves_foraneas", [])}
            for fk in tabla.claves_foraneas:
                otra = claves.get(fk.columna)
                if otra and fk.al_borrar.value != otra["al_borrar"]:
                    problemas.append(
                        f"{tabla.nombre}.{fk.columna} borra con {fk.al_borrar.value}; del PIM se deriva {otra['al_borrar']}"
                    )
        metodos = {r["origen_pim"]: r["metodo"] for r in derivado.get("rutas", [])}
        for ruta in self.rutas:
            esperado = metodos.get(ruta.origen_pim)
            if esperado and ruta.metodo.value != esperado:
                problemas.append(f"{ruta.origen_pim} usa {ruta.metodo.value} {ruta.ruta}; del PIM se deriva {esperado}")
        if problemas:
            raise ValueError(
                "El PSM no coincide con el que se deriva del PIM y sus marcas: " + "; ".join(problemas)
                + ". Un detalle fisico que el usuario cambia se registra como marca (marcas.columnas o "
                "marcas.claves); lo demas lo decide el PIM."
            )
        return self

    def _campos_con_procedencia(self, pim: dict[str, Any]) -> None:
        operaciones = {op["identificador"]: op for op in pim.get("operaciones", [])}
        columnas_de_entidad: dict[str, set[str]] = {}
        for tabla in self.tablas:
            columnas_de_entidad.setdefault(tabla.origen_pim, set()).update(
                c.nombre for c in tabla.columnas
            )

        problemas: list[str] = []
        # Una operacion del PIM sin ninguna entrada no puede recibir datos por HTTP, y
        # el PSM no puede anadirselas: el pipeline es unidireccional. Es un defecto del
        # artefacto de entrada, no un fallo de convergencia de esta capa, y se marca
        # como tal para que el grafo lo clasifique en lugar de agotar la cota.
        mudas: set[str] = set()
        for ruta in self.rutas:
            operacion = operaciones[ruta.origen_pim]
            entradas = {e["nombre"] for e in operacion.get("entradas", [])}
            columnas = columnas_de_entidad.get(operacion.get("entidad_propietaria", ""), set())
            derivados = {c.nombre for c in ruta.campos_derivados} | {d.campo for d in ruta.detalles}
            endpoint = f"{ruta.metodo.value} {ruta.ruta}"

            for campo in ruta.esquema_entrada:
                if campo not in entradas:
                    problemas.append(
                        f"{endpoint}: el campo de entrada '{campo}' no es una entrada de "
                        f"{ruta.origen_pim} (entradas: {sorted(entradas)})"
                    )
                    if not entradas:
                        mudas.add(ruta.origen_pim)
            for campo in ruta.esquema_salida:
                if campo not in entradas | columnas | derivados:
                    problemas.append(
                        f"{endpoint}: el campo de salida '{campo}' no es entrada de "
                        f"{ruta.origen_pim}, ni columna de su tabla ({sorted(columnas)}), "
                        "ni campo_derivado declarado"
                    )
        if problemas:
            aviso = (
                f"{MARCA_DEFECTO_ORIGEN} Estas operaciones del PIM no declaran ninguna "
                f"entrada, de modo que sus rutas no pueden recibir datos: {sorted(mudas)}. "
                "Corrige el PIM: una operacion que recibe datos debe declararlos en "
                "'entradas'. "
                if mudas
                else ""
            )
            raise ValueError(
                f"{aviso}Estos campos de las rutas no tienen procedencia: {problemas}. En "
                "'esquema_entrada' usa solo entradas de la operacion; en "
                "'esquema_salida', entradas, columnas de la tabla de la entidad "
                "propietaria o valores calculados declarados en 'campos_derivados' con "
                "su tipo."
            )


def contexto_psm(
    pim: dict[str, Any],
    pila: PilaTecnologica | None = None,
    estilo: EstiloArquitectonico | None = None,
    derivacion: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Contexto de validacion del PSM: el PIM aprobado y, si se pasan, la pila y el estilo objetivo.

    `derivacion` ({'patrones': ..., 'no_funcionales': ...}) activa la conformidad con la
    derivacion (R4): el PSM debe ser el que da pim_a_psm con esas entradas y sus marcas.
    """
    contexto: dict[str, Any] = {"pim": pim}
    if derivacion is not None:
        contexto["derivacion"] = derivacion
    if pila is not None or estilo is not None:
        contexto["objetivo"] = {"pila": pila, "estilo": estilo}
    return contexto
