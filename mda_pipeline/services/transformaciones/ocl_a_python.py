"""Traduce una expresion OCL del PIM a una de Python, sin IA (R2-F3).

Es la otra mitad de `services/ocl/sql.py`: aquella pasa las invariantes de una fila a un CHECK; esta pasa las pre y postcondiciones de las operaciones a guardas y efectos del codigo.
"""

from __future__ import annotations

import keyword
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from services.ocl.sintaxis import (
    Binaria,
    Coleccion,
    ErrorOCL,
    Literal,
    Llamada,
    Navegacion,
    Nodo,
    Unaria,
    Variable,
    analizar,
)


class NoTraducible(Exception):
    """La expresion no tiene una traduccion unica a Python: decide el agente de codigo."""


# Tipos

@dataclass(frozen=True)
class Obj:
    entidad: str


@dataclass(frozen=True)
class Fila:
    entidad: str


@dataclass(frozen=True)
class Col:
    elemento: Any


@dataclass(frozen=True)
class Val:
    tipo: str


NUMERICOS = {"entero", "decimal", "numero", "referencia"}
TEXTUALES = {"texto", "enumeracion", "cadena"}


def _categoria(tipo: Val) -> str:
    if tipo.tipo in NUMERICOS:
        return "numero"
    if tipo.tipo in TEXTUALES:
        return "texto"
    return tipo.tipo  # booleano, fecha, fecha_hora, nulo


# Precedencia de Python, de menor a mayor: decide donde hacen falta parentesis.
OR, AND, NOT, CMP, SUMA, PROD, SIGNO, ATOMO = 1, 2, 3, 4, 5, 6, 7, 9


@dataclass(frozen=True)
class Expr:
    """Codigo de Python ya traducido, su tipo y su precedencia."""

    codigo: str
    tipo: Any
    prec: int = ATOMO

    def en(self, nivel: int, estricto: bool = False) -> str:
        """El codigo como operando de un operador de ese nivel, con parentesis si hacen falta."""
        if self.prec < nivel or (estricto and self.prec == nivel):
            return f"({self.codigo})"
        return self.codigo


VERDADERO = Expr("True", Val("booleano"))


# --------------------------------------------------------------------------
# Modelo: lo que el traductor necesita saber del PIM y del PSM
# --------------------------------------------------------------------------


@dataclass
class Modelo:
    """Entidades, columnas y claves foraneas, indexadas para la traduccion."""

    # entidad -> atributo -> tipo logico
    atributos: dict[str, dict[str, str]]
    # entidad -> tabla principal
    tablas: dict[str, str]
    # entidad -> clase (por capas, la del ORM; en la hexagonal, la entidad de dominio)
    clases: dict[str, str]
    # entidad -> modulo de la clase
    modulos: dict[str, str]
    # entidad -> columnas de su tabla principal, en orden
    columnas: dict[str, list[str]]
    # entidad -> columnas que no admiten nulo
    obligatorias: dict[str, set[str]]
    # entidad -> columnas con valor por defecto
    con_defecto: dict[str, set[str]]
    # (entidad, destino) -> columna de la clave foranea en la tabla de la entidad,
    # solo si es la unica que apunta a ese destino
    foraneas: dict[tuple[str, str], str]
    # (entidad, rol) -> True si el rol es una coleccion (comprobador OCL)
    roles: dict[tuple[str, str], bool]
    # entidad -> atributos de su identificador natural (unico por invariante del PIM)
    naturales: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def de(cls, pim: dict[str, Any], psm: dict[str, Any]) -> Modelo:
        from services.m2t_filtros import mapa_de_modelos
        from services.ocl.comprobador import Contexto

        contexto = Contexto.del_pim(pim)
        modelos = mapa_de_modelos(psm)
        principal: dict[str, dict[str, Any]] = {}
        for tabla in psm.get("tablas", []):
            principal.setdefault(tabla["origen_pim"], tabla)
        de_tabla = {t["nombre"]: e for e, t in principal.items()}

        foraneas: dict[tuple[str, str], str] = {}
        repetidas: set[tuple[str, str]] = set()
        for entidad, tabla in principal.items():
            for clave in tabla.get("claves_foraneas", []):
                destino = de_tabla.get(clave["tabla_referenciada"])
                if destino is None:
                    continue
                par = (entidad, destino)
                if par in foraneas:
                    repetidas.add(par)
                foraneas[par] = clave["columna"]
        for par in repetidas:
            foraneas.pop(par)

        return cls(
            atributos={
                e["identificador"]: {a["nombre"]: str(a["tipo_logico"]) for a in e.get("atributos", [])}
                for e in pim.get("entidades", [])
            },
            tablas={e: t["nombre"] for e, t in principal.items()},
            clases={e: modelos[t["nombre"]]["clase"] for e, t in principal.items()},
            modulos={e: modelos[t["nombre"]]["modulo"] for e, t in principal.items()},
            columnas={e: [c["nombre"] for c in t.get("columnas", [])] for e, t in principal.items()},
            obligatorias={
                e: {c["nombre"] for c in t.get("columnas", []) if not c.get("nulable")}
                for e, t in principal.items()
            },
            con_defecto={
                e: {c["nombre"] for c in t.get("columnas", []) if c.get("valor_por_defecto")}
                for e, t in principal.items()
            },
            foraneas=foraneas,
            roles={
                (entidad, rol): coleccion
                for entidad, roles in contexto.roles.items()
                for rol, coleccion in roles.items()
            },
            naturales={
                e["identificador"]: list(e.get("identificador_natural") or []) for e in pim.get("entidades", [])
            },
        )

    def tipo_columna(self, entidad: str, columna: str) -> str | None:
        """Tipo logico de una columna: atributo, clave primaria o clave foranea."""
        if columna in self.atributos.get(entidad, {}):
            return self.atributos[entidad][columna]
        if columna == "id" or columna in self.columnas.get(entidad, []):
            return "referencia"
        return None


# --------------------------------------------------------------------------
# Acceso a los datos segun el estilo
# --------------------------------------------------------------------------


@dataclass
class Acceso:
    """Como se leen los datos en el estilo arquitectonico (ADR-020)."""

    hexagonal: bool
    modelo: Modelo
    # Clases que el cuerpo necesita importar (entidad) y si usa `select`.
    clases_usadas: set[str] = field(default_factory=set)
    usa_select: bool = False

    def obtener(self, entidad: str, clave: str) -> str:
        if self.hexagonal:
            return f"uow.{self.modelo.tablas[entidad]}.obtener({clave})"
        self.clases_usadas.add(entidad)
        return f"session.get({self.modelo.clases[entidad]}, {clave})"

    def obtener_por(self, entidad: str, columna: str, valor: str) -> str:
        """La instancia cuyo identificador natural (unico) vale `valor`, o None (M6b)."""
        if self.hexagonal:
            return f"next(iter(uow.{self.modelo.tablas[entidad]}.listar({columna}={valor})), None)"
        self.clases_usadas.add(entidad)
        self.usa_select = True
        return f"session.scalars(select({self.modelo.clases[entidad]}).filter_by({columna}={valor})).first()"

    def listar(self, entidad: str, filtros: dict[str, str] | None = None) -> str:
        argumentos = ", ".join(f"{k}={v}" for k, v in (filtros or {}).items())
        if self.hexagonal:
            return f"uow.{self.modelo.tablas[entidad]}.listar({argumentos})"
        self.clases_usadas.add(entidad)
        self.usa_select = True
        consulta = f"select({self.modelo.clases[entidad]})"
        if argumentos:
            consulta += f".filter_by({argumentos})"
        return f"session.scalars({consulta}).all()"

    def hay(self, entidad: str, filtros: dict[str, str], negado: bool = False) -> str:
        """Expresion booleana: existe (o, negada, no existe) una instancia con esos valores."""
        if self.hexagonal:
            lista = self.listar(entidad, filtros)
            return f"not {lista}" if negado else f"len({lista}) > 0"
        self.clases_usadas.add(entidad)
        self.usa_select = True
        argumentos = ", ".join(f"{k}={v}" for k, v in filtros.items())
        consulta = f"session.scalars(select({self.modelo.clases[entidad]}).filter_by({argumentos})).first()"
        return f"{consulta} is None" if negado else f"{consulta} is not None"


# --------------------------------------------------------------------------
# Enlaces: instancias cargadas por su clave antes de las guardas
# --------------------------------------------------------------------------


@dataclass
class Enlace:
    variable: str
    entidad: str
    clave: str  # codigo de la expresion de la clave
    # La carga se comprueba al cargarla (la instancia objetivo); si no, cada guarda
    # que la use antepone `variable is not None`.
    exigida: bool = False
    # Si la clave es el identificador natural y no la primaria: su columna (M6b).
    columna: str | None = None


@dataclass
class Enlaces:
    """Registro de las instancias cargadas por clave, compartido por todas las expresiones."""

    reservados: set[str]
    lista: list[Enlace] = field(default_factory=list)

    def de(self, entidad: str, clave: str) -> Enlace | None:
        return next((e for e in self.lista if e.entidad == entidad and e.clave == clave), None)

    def obtener(self, entidad: str, clave: str, exigida: bool = False) -> Enlace:
        existente = self.de(entidad, clave)
        if existente is not None:
            existente.exigida = existente.exigida or exigida
            return existente
        nombre, numero = entidad, 2
        usados = self.reservados | {e.variable for e in self.lista}
        while nombre in usados or keyword.iskeyword(nombre):
            nombre, numero = f"{entidad}_{numero}", numero + 1
        enlace = Enlace(nombre, entidad, clave, exigida)
        self.lista.append(enlace)
        return enlace


# --------------------------------------------------------------------------
# Traductor
# --------------------------------------------------------------------------

_COMPARADORES = {"=": "==", "<>": "!=", "<": "<", "<=": "<=", ">": ">", ">=": ">="}


@dataclass
class Traductor:
    """Traduce expresiones OCL de UNA operacion; acumula enlaces, imports y lecturas previas."""

    modelo: Modelo
    acceso: Acceso
    enlaces: Enlaces
    # nombre OCL -> (codigo, tipo): entradas, `self` y los iteradores en curso
    variables: dict[str, tuple[str, Any]]
    # Instancia objetivo (la de `self`), si ya existe antes de la operacion.
    objetivo: Enlace | None = None
    postcondicion: bool = False
    # El oraculo evalua postcondiciones; no genera el codigo del servicio. Admite formas que
    # en un cuerpo no tendrian una traduccion unica pero si una evaluacion fiel: `->any()`
    # con un predicado general y `@pre` sobre la instancia de cada linea (M5b).
    oraculo: bool = False
    # La entidad cuya fila nueva crea la operacion (un alta), si la hay: una suma sobre sus
    # instancias la incluye (M6b).
    entidad_nueva: str | None = None
    # Si alguna expresion usa `ahora` (el codigo importa datetime), M6b.
    usa_ahora: bool = False
    # Valores previos (`x@pre`) que la operacion debe leer antes de modificar nada.
    previos: dict[str, str] = field(default_factory=dict)
    usa_decimal: bool = False
    # Enlaces no exigidos que la expresion en curso navega: la guarda los protege.
    _no_nulos: list[str] = field(default_factory=list)
    # Enlaces cuya existencia ya comprueba la expresion en curso (`->exists`).
    _protegidos: set[str] = field(default_factory=set)
    # Variables OCL (entradas) que alguna expresion traducida nombro.
    nombradas: set[str] = field(default_factory=set)
    # Cabecera–detalle (C2): filas que el recorrido de las lineas ya cargo, por
    # (entidad, codigo de su clave): `("product", "elemento['product_id']") -> "product"`.
    locales: dict[tuple[str, str], str] = field(default_factory=dict)
    # Lecturas en linea por su clave (`session.get(Material, l['material_id'])`): su entidad
    # y la expresion de la clave, para que el oraculo resuelva su `@pre`.
    _cargas_en_linea: dict[str, tuple[str, str]] = field(default_factory=dict)
    # Variables de Python de los recorridos en curso (`p` en `result->forAll(p | ...)`):
    # una clave que las nombra no se puede cargar antes de las guardas.
    _iteradores: list[str] = field(default_factory=list)
    # Lecturas de atributos numericos que admiten nulo, en el orden en que se tradujeron:
    # un `->collect()` numerico omite los elementos donde alguno es nulo (como SUM en SQL).
    _nulables: list[str] = field(default_factory=list)
    # `x@pre` sobre una fila local: se lee dentro del recorrido, antes de modificarla.
    previos_locales: dict[str, str] = field(default_factory=dict)
    # Codigo de las filas obtenidas desde un elemento de la lista (`l.product`).
    _desde_fila: set[str] = field(default_factory=set)

    # ---- API ---------------------------------------------------------------

    def condicion(self, ocl: str) -> str:
        """Una precondicion como expresion booleana; los enlaces no exigidos se protegen."""
        self._no_nulos = []
        expresion = self.traducir(self.arbol(ocl))
        if expresion.tipo != Val("booleano"):
            raise NoTraducible(f"'{ocl}' no es una condicion booleana")
        partes = [f"{v} is not None" for v in dict.fromkeys(self._no_nulos)]
        if expresion.codigo != "True":
            partes.append(expresion.en(AND) if partes else expresion.codigo)
        return " and ".join(partes) or "True"

    def arbol(self, ocl: str) -> Nodo:
        try:
            return analizar(ocl)
        except ErrorOCL as exc:
            raise NoTraducible(f"OCL no analizable: {exc}") from exc

    def traducir(self, nodo: Nodo) -> Expr:
        metodo = getattr(self, f"_{type(nodo).__name__.lower()}", None)
        if metodo is None:
            raise NoTraducible(f"construccion OCL no admitida: {type(nodo).__name__}")
        return metodo(nodo)

    # ---- hojas -------------------------------------------------------------

    def _variable(self, nodo: Variable) -> Expr:
        if nodo.nombre in self.variables:
            codigo, tipo = self.variables[nodo.nombre]
            self.nombradas.add(nodo.nombre)
            return Expr(codigo, tipo)
        if nodo.nombre == "ahora":
            # M6b: el momento de la operacion, en la zona horaria del negocio (TZ del contenedor).
            self.usa_ahora = True
            return Expr("datetime.now()", Val("fecha_hora"))
        raise NoTraducible(f"'{nodo.nombre}' no se puede traducir fuera de allInstances()")

    def _literal(self, nodo: Literal) -> Expr:
        if nodo.tipo == "cadena":
            return Expr(repr(nodo.valor), Val("texto"))
        if nodo.tipo == "booleano":
            return Expr("True" if nodo.valor else "False", Val("booleano"))
        if nodo.tipo == "nulo":
            return Expr("None", Val("nulo"))
        if isinstance(nodo.valor, float):
            # Un float multiplicado por un Decimal es un TypeError en ejecucion.
            self.usa_decimal = True
            return Expr(f'Decimal("{Decimal(str(nodo.valor))}")', Val("decimal"))
        return Expr(str(nodo.valor), Val("entero"))

    # ---- navegacion --------------------------------------------------------

    def _navegacion(self, nodo: Navegacion) -> Expr:
        origen = self._objeto_de(nodo.origen)
        if isinstance(origen.tipo, Fila):
            entidad_fila = origen.tipo.entidad
            if not nodo.pre and self.modelo.roles.get((entidad_fila, nodo.nombre)) is False:
                # Cabecera–detalle (C2): `l.product` es la fila que la linea referencia.
                columna = self.modelo.foraneas.get((entidad_fila, nodo.nombre))
                if columna is None:
                    raise NoTraducible(f"el rol '{entidad_fila}.{nodo.nombre}' no tiene una clave foranea unica")
                codigo = self._carga_local(nodo.nombre, f"{origen.codigo}['{columna}']")
                self._desde_fila.add(codigo)
                return Expr(codigo, Obj(nodo.nombre))
            if (
                not nodo.pre
                and entidad_fila not in self.modelo.tablas
                and nodo.nombre not in self.modelo.atributos.get(entidad_fila, {})
            ):
                # Una fila que no es de una tabla (la respuesta de una ruta) trae las claves
                # foraneas como columnas: `r.category` es su `category_id` si esa es la unica
                # columna de la fila que referencia el rol `category`.
                columnas = {
                    columna for (_, rol), columna in self.modelo.foraneas.items() if rol == nodo.nombre
                } & set(self.modelo.atributos.get(entidad_fila, {}))
                if len(columnas) == 1:
                    return Expr(f'{origen.codigo}.get("{columnas.pop()}")', Val("entero"))
            if nodo.pre or nodo.nombre not in self.modelo.atributos.get(entidad_fila, {}):
                raise NoTraducible(f"'{nodo.nombre}' no es un atributo de un elemento de '{entidad_fila}'")
            tipo = self.modelo.atributos[entidad_fila][nodo.nombre]
            return Expr(f'{origen.codigo}.get("{nodo.nombre}")', Val(tipo))
        if not isinstance(origen.tipo, Obj):
            raise NoTraducible(f"no se puede navegar '{nodo.nombre}' desde una coleccion o un valor")

        entidad = origen.tipo.entidad
        tipo = self.modelo.tipo_columna(entidad, nodo.nombre)
        if tipo is not None:
            if nodo.pre:
                return self._previo(origen, nodo.nombre, tipo)
            codigo = f"{origen.codigo}.{nodo.nombre}"
            if (
                _categoria(Val(tipo)) == "numero"
                and nodo.nombre not in self.modelo.obligatorias.get(entidad, set())
                and nodo.nombre not in self.modelo.con_defecto.get(entidad, set())
            ):
                self._nulables.append(codigo)
            return Expr(codigo, Val(tipo))
        if nodo.pre:
            raise NoTraducible(f"'{nodo.nombre}@pre' solo se traduce sobre un atributo")

        coleccion = self.modelo.roles.get((entidad, nodo.nombre))
        if coleccion is None:
            raise NoTraducible(f"'{nodo.nombre}' no es atributo ni rol de '{entidad}'")
        if not coleccion:
            columna = self.modelo.foraneas.get((entidad, nodo.nombre))
            if columna is None:
                raise NoTraducible(f"el rol '{entidad}.{nodo.nombre}' no tiene una clave foranea unica")
            clave = f"{origen.codigo}.{columna}"
            if columna not in self.modelo.obligatorias.get(entidad, set()) and not self._depende_de_un_iterador(clave):
                # Un rol opcional (la venta sin cliente): en OCL navegar un nulo deja la
                # condicion indefinida, o sea incumplida. La guarda exige el enlace antes de
                # leerlo; antes `obtener(None).full_name` era un 500 (F9, OE4).
                self._no_nulos.append(clave)
            return Expr(self.acceso.obtener(nodo.nombre, clave), Obj(nodo.nombre))
        columna = self.modelo.foraneas.get((nodo.nombre, entidad))
        if columna is None:
            raise NoTraducible(f"el rol '{entidad}.{nodo.nombre}' no tiene una clave foranea unica")
        return Expr(
            self.acceso.listar(nodo.nombre, {columna: f"{origen.codigo}.id"}), Col(Obj(nodo.nombre))
        )

    def _objeto_de(self, nodo: Nodo) -> Expr:
        """El origen de una navegacion; un enlace no exigido queda protegido en la guarda."""
        origen = self.traducir(nodo)
        enlace = next((e for e in self.enlaces.lista if e.variable == origen.codigo), None)
        if enlace is not None and not enlace.exigida and enlace.variable not in self._protegidos:
            self._no_nulos.append(enlace.variable)
        return origen

    def _carga_local(self, entidad: str, clave: str) -> str:
        """La fila de una linea: la variable del recorrido, o una lectura en linea."""
        if entidad not in self.modelo.tablas:
            raise NoTraducible(f"'{entidad}' no es una entidad con tabla")
        local = self.locales.get((entidad, clave))
        if local is not None:
            return local
        codigo = self.acceso.obtener(entidad, clave)
        self._cargas_en_linea[codigo] = (entidad, clave)
        return codigo

    def _previo(self, origen: Expr, atributo: str, tipo: str) -> Expr:
        if not self.postcondicion:
            raise NoTraducible("'@pre' solo puede usarse en una postcondicion")
        if origen.codigo in self.locales.values():
            variable = f"{origen.codigo}_{atributo}_previo"
            self.previos_locales[variable] = f"{origen.codigo}.{atributo}"
            return Expr(variable, Val(tipo))
        if self.objetivo is not None and origen.codigo == self.objetivo.variable:
            variable = f"{atributo}_previo"
            self.previos[variable] = f"{origen.codigo}.{atributo}"
            return Expr(variable, Val(tipo))
        # M2 (D11): una instancia cargada por su clave antes de las guardas, como el
        # material de un movimiento (`material.allInstances()->any(m | m = material_id)
        # .stock@pre`). Se carga antes de modificar nada, asi que su valor previo es el
        # que tiene al cargarla.
        enlace = next((e for e in self.enlaces.lista if e.variable == origen.codigo), None)
        if enlace is None:
            # La misma fila cargada por su clave con otra expresion: `obtener(sale_line.product_id)`
            # es el enlace `product` de la devolucion (OE4, corrida 2).
            enlace = next(
                (e for e in self.enlaces.lista
                 if not e.columna and self.acceso.obtener(e.entidad, e.clave) == origen.codigo),
                None,
            )
        if enlace is None and self.oraculo and origen.codigo in self._cargas_en_linea:
            # La instancia de cada linea (`material.allInstances()->any(m | m = l.material)
            # .stock@pre`): antes de la operacion se fotografia el atributo de todas las
            # instancias por su `id`, y cada linea lee el suyo con su clave.
            entidad, clave = self._cargas_en_linea[origen.codigo]
            variable = f"previo_{entidad}_{atributo}_por_id"
            self.previos[variable] = f"{{x.id: x.{atributo} for x in {self.acceso.listar(entidad)}}}"
            return Expr(f"({variable} or {{}}).get({clave})", Val(tipo))
        if enlace is None:
            raise NoTraducible("'@pre' solo se traduce sobre una instancia cargada por su clave")
        variable = f"{enlace.variable}_{atributo}_previo"
        self.previos[variable] = f"{origen.codigo}.{atributo}"
        return Expr(variable, Val(tipo))

    def _llamada(self, nodo: Llamada) -> Expr:
        if nodo.nombre == "allInstances" and isinstance(nodo.origen, Variable):
            entidad = nodo.origen.nombre
            if entidad not in self.modelo.tablas:
                raise NoTraducible(f"'{entidad}' no es una entidad con tabla")
            return Expr(self.acceso.listar(entidad), Col(Obj(entidad)))
        raise NoTraducible(f"operacion '{nodo.nombre}()' no admitida")

    # ---- colecciones -------------------------------------------------------

    def _coleccion(self, nodo: Coleccion) -> Expr:
        entidad = _entidad_de_todas(nodo.origen)
        if entidad is not None and entidad in self.modelo.tablas:
            especial = self._sobre_todas(entidad, nodo)
            if especial is not None:
                return especial

        origen = self.traducir(nodo.origen)
        if not isinstance(origen.tipo, Col):
            raise NoTraducible(f"'->{nodo.operacion}' se aplica a algo que no es una coleccion")
        elemento = origen.tipo.elemento
        lista = origen.codigo
        operacion = nodo.operacion

        if operacion == "size":
            return Expr(f"len({lista})", Val("entero"))
        if operacion == "isEmpty":
            return Expr(f"len({lista}) == 0", Val("booleano"), CMP)
        if operacion == "notEmpty":
            return Expr(f"len({lista}) > 0", Val("booleano"), CMP)
        if operacion == "sum":
            if not (isinstance(elemento, Val) and _categoria(elemento) == "numero"):
                raise NoTraducible("->sum() sobre elementos no numericos")
            return Expr(f"sum({lista})", elemento)
        if operacion in ("includes", "excludes"):
            buscado = self.traducir(nodo.argumento) if nodo.argumento else None
            if buscado is None:
                raise NoTraducible(f"->{operacion}() sin argumento")
            if isinstance(elemento, Obj):
                prueba = Expr(f"any(elemento.id == {self._clave(buscado)} for elemento in {lista})", Val("booleano"))
            elif isinstance(elemento, Fila) and (
                isinstance(buscado.tipo, Obj)
                or (isinstance(buscado.tipo, Val) and _categoria(buscado.tipo) == "numero")
            ):
                # Una fila (la respuesta de una ruta, una linea de la entrada) es un dict: la
                # instancia se busca por su `id`. Comparar el objeto del ORM con los dicts daba
                # siempre False (falso negativo del oraculo en los listados filtrados, M5).
                prueba = self._pertenece_a_filas(elemento.entidad, buscado, lista)
            else:
                prueba = Expr(f"{buscado.en(SUMA)} in {lista}", Val("booleano"), CMP)
            if operacion == "excludes":
                return Expr(f"not {prueba.en(NOT)}", Val("booleano"), NOT)
            return prueba

        if nodo.iterador is None or nodo.argumento is None:
            raise NoTraducible(f"->{operacion}() necesita un iterador y una expresion")
        iterador = _nombre_python(nodo.iterador)
        marca = len(self._nulables)
        cuerpo = self._con_variable(nodo.iterador, iterador, elemento, nodo.argumento, bucle=True)
        nulables = sorted({n for n in self._nulables[marca:] if re.match(rf"{re.escape(iterador)}\.", n)})
        if operacion == "forAll":
            return Expr(f"all({cuerpo.codigo} for {iterador} in {lista})", Val("booleano"))
        if operacion == "exists":
            return Expr(f"any({cuerpo.codigo} for {iterador} in {lista})", Val("booleano"))
        if operacion == "select":
            return Expr(f"[{iterador} for {iterador} in {lista} if {cuerpo.codigo}]", origen.tipo)
        if operacion == "reject":
            return Expr(f"[{iterador} for {iterador} in {lista} if not {cuerpo.en(NOT)}]", origen.tipo)
        if operacion == "collect":
            if nulables and isinstance(cuerpo.tipo, Val) and _categoria(cuerpo.tipo) == "numero":
                # `m.stock * m.average_cost` con un costo que admite nulo (un material sin
                # compras): el elemento no suma, como en SUM de SQL (M5b, complejo c1).
                filtro = " and ".join(f"{n} is not None" for n in nulables)
                return Expr(f"[{cuerpo.codigo} for {iterador} in {lista} if {filtro}]", Col(cuerpo.tipo))
            return Expr(f"[{cuerpo.codigo} for {iterador} in {lista}]", Col(cuerpo.tipo))
        if operacion == "isUnique":
            return Expr(
                f"len({{{cuerpo.codigo} for {iterador} in {lista}}}) == len({lista})",
                Val("booleano"),
                CMP,
            )
        if operacion == "any" and self.oraculo:
            # En una postcondicion, `->any(v | p)` nombra el elemento que cumple p (el
            # proveedor con ese nombre); si no hay ninguno, la condicion que lo usa falla.
            return Expr(f"next(({iterador} for {iterador} in {lista} if {cuerpo.codigo}), None)", elemento)
        raise NoTraducible(f"->{operacion}() no tiene una traduccion unica")

    def _con_variable(self, nombre_ocl: str, nombre: str, tipo: Any, nodo: Nodo, bucle: bool = False) -> Expr:
        anterior = self.variables.get(nombre_ocl)
        self.variables[nombre_ocl] = (nombre, tipo)
        if bucle:
            self._iteradores.append(nombre)
        try:
            return self.traducir(nodo)
        finally:
            if bucle:
                self._iteradores.pop()
            if anterior is None:
                self.variables.pop(nombre_ocl, None)
            else:
                self.variables[nombre_ocl] = anterior

    def _depende_de_un_iterador(self, codigo: str) -> bool:
        return any(re.search(rf"\b{re.escape(nombre)}\b", codigo) for nombre in self._iteradores)

    def _sobre_todas(self, entidad: str, nodo: Coleccion) -> Expr | None:
        """Formas sobre `E.allInstances()` que se traducen a una consulta y no a un recorrido."""
        if nodo.iterador is None or nodo.argumento is None:
            return None
        atomos = conjuncion(nodo.argumento)
        if nodo.operacion == "any":
            misma = self._por_clave_natural(entidad, nodo.iterador, atomos)
            if misma is not None:
                return misma
        clave = next((a for a in atomos if _es_igualdad_de_instancia(a, nodo.iterador)), None)
        if clave is not None and nodo.operacion in ("exists", "any"):
            otro = clave.derecha if _es_iterador(clave.izquierda, nodo.iterador) else clave.izquierda
            valor = self.traducir(otro)
            if nodo.operacion == "any" and len(atomos) == 1 and valor.codigo in self._desde_fila:
                # `E.allInstances()->any(p | p = l.product)`: la fila de la linea (C2).
                return valor
            if nodo.operacion == "any" and len(atomos) == 1 and valor.tipo == Obj(entidad):
                # La instancia de E igual a una instancia de E es ella misma: no se carga nada
                # (`product.allInstances()->any(q | q = p)` con `p` un producto, M5b).
                return valor
            if self._depende_de_un_iterador(valor.codigo):
                # La clave sale de un recorrido (`any(q | q = p)` dentro de `forAll(p | ...)`):
                # no es un enlace, que se carga antes de las guardas (M5b, simple c1). La
                # instancia igual a `p` es `p`; si no, se lee dentro del recorrido.
                if nodo.operacion != "any" or len(atomos) > 1:
                    return None
                if valor.tipo == Obj(entidad):
                    return valor
                return Expr(self._carga_local(entidad, self._clave(valor)), Obj(entidad))
            enlace = self.enlaces.obtener(entidad, self._clave(valor))
            if nodo.operacion == "any":
                if len(atomos) > 1:
                    return None
                return Expr(enlace.variable, Obj(entidad))
            resto = [a for a in atomos if a is not clave]
            partes = [] if enlace.exigida else [Expr(f"{enlace.variable} is not None", Val("booleano"), CMP)]
            protegido = enlace.variable not in self._protegidos
            self._protegidos.add(enlace.variable)
            try:
                for atomo in resto:
                    traducido = self._con_variable(nodo.iterador, enlace.variable, Obj(entidad), atomo)
                    partes.append(traducido)
            finally:
                if protegido:
                    self._protegidos.discard(enlace.variable)
            if not partes:
                return VERDADERO
            if len(partes) == 1:
                return partes[0]
            return Expr(" and ".join(p.en(AND) for p in partes), Val("booleano"), AND)

        if nodo.operacion == "exists":
            filtros = self._filtros(entidad, nodo.iterador, atomos, "=")
            if filtros is not None:
                return Expr(self.acceso.hay(entidad, filtros), Val("booleano"), CMP)
        if nodo.operacion == "forAll" and len(atomos) == 1:
            filtros = self._filtros(entidad, nodo.iterador, atomos, "<>")
            if filtros is not None:
                return Expr(self.acceso.hay(entidad, filtros, negado=True), Val("booleano"), NOT)
        return None

    def _por_clave_natural(self, entidad: str, iterador: str, atomos: list[Nodo]) -> Expr | None:
        """Busqueda de una instancia por su identificador natural (M6b)."""
        natural = self.modelo.naturales.get(entidad) or []
        if not natural or len(atomos) != len(natural):
            return None
        columnas = self.modelo.columnas.get(entidad, {})
        instancia: Expr | None = None
        cubiertos: set[str] = set()
        for atomo in atomos:
            if not (isinstance(atomo, Binaria) and atomo.operador == "="):
                return None
            for lado, otro in ((atomo.izquierda, atomo.derecha), (atomo.derecha, atomo.izquierda)):
                if (
                    isinstance(lado, Navegacion) and not lado.pre and _es_iterador(lado.origen, iterador)
                    and isinstance(otro, Navegacion) and not otro.pre
                    # El mismo atributo, o el campo de la fila con el prefijo de la entidad
                    # (`r.product_code` frente a `p.code`), que no es columna (M5b, mascotas).
                    and (otro.nombre == lado.nombre or (
                        otro.nombre == f"{entidad}_{lado.nombre}" and otro.nombre not in columnas
                    ))
                    and not _menciona(otro, iterador)
                ):
                    origen = self.traducir(otro.origen)
                    if origen.tipo != Obj(entidad) or (instancia is not None and origen.codigo != instancia.codigo):
                        return None
                    instancia = origen
                    cubiertos.add(lado.nombre)
                    break
            else:
                return None
        return instancia if cubiertos == set(natural) else None

    def _filtros(self, entidad: str, iterador: str, atomos: list[Nodo], operador: str) -> dict[str, str] | None:
        """`v.a = x and v.rol = y` -> {a: x, rol_id: y}; None si alguno no tiene esa forma."""
        filtros: dict[str, str] = {}
        for atomo in atomos:
            if not (isinstance(atomo, Binaria) and atomo.operador == operador):
                return None
            lado, otro = atomo.izquierda, atomo.derecha
            if not _navega_iterador(lado, iterador):
                lado, otro = otro, lado
            if not _navega_iterador(lado, iterador) or _menciona(otro, iterador):
                return None
            columna = self._columna_de(entidad, lado.nombre)  # type: ignore[union-attr]
            if columna is None:
                return None
            valor = self.traducir(otro)
            tipo_columna = self.modelo.atributos.get(entidad, {}).get(columna)
            tipos = {str(tipo_columna), getattr(valor.tipo, "tipo", None)}
            if len(tipos) == 2 and tipos <= {"mes", "fecha", "fecha_hora"}:
                # Una fecha contra un mes (o contra una fecha y hora) no es una igualdad de
                # columna: la comparacion general la convierte (`strftime('%Y-%m')`, `.date()`).
                return None
            filtros[columna] = self._clave(valor) if columna.endswith("_id") or columna == "id" else valor.codigo
        return filtros or None

    def _columna_de(self, entidad: str, nombre: str) -> str | None:
        if nombre in self.modelo.atributos.get(entidad, {}):
            return nombre
        if self.modelo.roles.get((entidad, nombre)) is False:
            return self.modelo.foraneas.get((entidad, nombre))
        return None

    # ---- operadores --------------------------------------------------------

    def _con_guardas_locales(self, nodo: Nodo) -> Expr:
        """Un lado de un `or` o un `implies` protege dentro de si los enlaces que usa (R4).

        `customer_id = null or customer...is_active = true` se traducia como `customer is not None
        and (customer_id is None or ...)`: la guarda quedaba fuera de la disyuncion y una venta sin
        cliente registrado se rechazaba siempre. La guarda va con el lado que navega.
        """
        previos = len(self._no_nulos)
        expresion = self.traducir(nodo)
        nuevos = [v for v in dict.fromkeys(self._no_nulos[previos:]) if v not in self._no_nulos[:previos]]
        if not nuevos or expresion.tipo != Val("booleano"):
            return expresion
        del self._no_nulos[previos:]
        guardas = " and ".join(f"{v} is not None" for v in nuevos)
        return Expr(f"{guardas} and {expresion.en(AND)}", Val("booleano"), AND)

    def _binaria(self, nodo: Binaria) -> Expr:
        if nodo.operador == "or":
            izquierda, derecha = self._con_guardas_locales(nodo.izquierda), self._con_guardas_locales(nodo.derecha)
            self._booleanos(izquierda, derecha)
            return Expr(f"{izquierda.en(OR)} or {derecha.en(OR)}", Val("booleano"), OR)
        if nodo.operador == "implies":
            izquierda, derecha = self.traducir(nodo.izquierda), self._con_guardas_locales(nodo.derecha)
            self._booleanos(izquierda, derecha)
            return Expr(f"not {izquierda.en(NOT)} or {derecha.en(OR)}", Val("booleano"), OR)
        if nodo.operador in ("and", "or"):
            izquierda, derecha = self.traducir(nodo.izquierda), self.traducir(nodo.derecha)
            self._booleanos(izquierda, derecha)
            if nodo.operador == "and":
                if izquierda.codigo == "True":
                    return derecha
                if derecha.codigo == "True":
                    return izquierda
            nivel = AND if nodo.operador == "and" else OR
            return Expr(f"{izquierda.en(nivel)} {nodo.operador} {derecha.en(nivel)}", Val("booleano"), nivel)
        if nodo.operador == "implies":
            izquierda, derecha = self.traducir(nodo.izquierda), self.traducir(nodo.derecha)
            self._booleanos(izquierda, derecha)
            return Expr(f"not {izquierda.en(NOT)} or {derecha.en(OR)}", Val("booleano"), OR)
        if nodo.operador in _COMPARADORES:
            return self._comparacion(nodo)
        return self._aritmetica(nodo)

    def _booleanos(self, *expresiones: Expr) -> None:
        for expresion in expresiones:
            if expresion.tipo != Val("booleano"):
                raise NoTraducible(f"'{expresion.codigo}' no es booleana")

    def _comparacion(self, nodo: Binaria) -> Expr:
        foranea = self._comparacion_de_rol(nodo)
        if foranea is not None:
            return foranea
        izquierda, derecha = self.traducir(nodo.izquierda), self.traducir(nodo.derecha)
        operador = _COMPARADORES[nodo.operador]
        ahora = [isinstance(lado, Variable) and lado.nombre == "ahora" and lado.nombre not in self.variables
                 for lado in (nodo.izquierda, nodo.derecha)]
        if self.oraculo and any(ahora) and operador in ("==", "!=") and Val("nulo") not in (izquierda.tipo, derecha.tipo):
            # M6b: el oraculo evalua despues de la operacion; `x = ahora` es «x es el momento en
            # que se ejecuto», con cinco minutos de margen.
            otro = derecha if ahora[0] else izquierda
            if otro.tipo == Val("fecha"):
                cerca = f"{otro.en(ATOMO)} == datetime.now().date()"
            else:
                cerca = f"abs(({otro.en(SUMA)} - datetime.now()).total_seconds()) <= 300"
            return Expr(cerca if operador == "==" else f"not ({cerca})", Val("booleano"), CMP)
        if Val("nulo") in (izquierda.tipo, derecha.tipo):
            if operador not in ("==", "!="):
                raise NoTraducible("solo se compara con null por igualdad")
            valor = izquierda if derecha.tipo == Val("nulo") else derecha
            negacion = "is not" if operador == "!=" else "is"
            return Expr(f"{valor.en(SUMA)} {negacion} None", Val("booleano"), CMP)
        if isinstance(izquierda.tipo, Obj) or isinstance(derecha.tipo, Obj):
            if operador not in ("==", "!="):
                raise NoTraducible("una instancia solo se compara por igualdad")
            return Expr(f"{self._clave(izquierda)} {operador} {self._clave(derecha)}", Val("booleano"), CMP)
        if not (isinstance(izquierda.tipo, Val) and isinstance(derecha.tipo, Val)):
            raise NoTraducible("comparacion entre colecciones")
        tipos = {izquierda.tipo.tipo, derecha.tipo.tipo}
        if "mes" in tipos and tipos <= {"mes", "fecha", "fecha_hora"} and tipos != {"mes"}:
            # M2: una fecha contra un mes es «cae en ese mes» (el periodo de un informe
            # mensual). En el codigo un mes es la fecha de su primer dia (`Mes`), asi que
            # se comparan los dos como AAAA-MM, cuyo orden es el del texto.
            izquierda, derecha = (
                Expr(f"{lado.en(ATOMO)}.strftime('%Y-%m')", Val("mes")) for lado in (izquierda, derecha)
            )
        if tipos == {"fecha", "fecha_hora"}:
            # M2: una fecha y hora contra una fecha compara el dia calendario
            # (`s.sale_datetime = report_date` es "las ventas de ese dia"). Es la unica
            # lectura posible; en Python, comparar datetime con date es un TypeError.
            izquierda, derecha = (
                Expr(f"{lado.en(ATOMO)}.date()", Val("fecha")) if lado.tipo == Val("fecha_hora") else lado
                for lado in (izquierda, derecha)
            )
        if _categoria(izquierda.tipo) != _categoria(derecha.tipo):
            # Comparar una fecha con una fecha y hora, o un texto con un numero, es un
            # TypeError en Python: la intencion la tiene que decidir el agente.
            raise NoTraducible(
                f"se comparan tipos distintos ({izquierda.tipo.tipo} y {derecha.tipo.tipo})"
            )
        if operador == "==" and izquierda.codigo == derecha.codigo:
            # `p.stock = product.allInstances()->any(q | q = p).stock`: el mismo valor a los dos
            # lados es verdadero; el codigo generado no repite `x == x`.
            return VERDADERO
        return Expr(f"{izquierda.en(SUMA)} {operador} {derecha.en(SUMA)}", Val("booleano"), CMP)

    def _comparacion_de_rol(self, nodo: Binaria) -> Expr | None:
        """`a.dentist = dentist_id` compara la clave foranea, sin cargar la doctora."""
        if nodo.operador not in ("=", "<>"):
            return None
        for lado, otro in ((nodo.izquierda, nodo.derecha), (nodo.derecha, nodo.izquierda)):
            if not isinstance(lado, Navegacion) or lado.pre:
                continue
            origen = self._objeto_de(lado.origen)
            if not isinstance(origen.tipo, Obj):
                continue
            if self.modelo.roles.get((origen.tipo.entidad, lado.nombre)) is not False:
                continue
            columna = self.modelo.foraneas.get((origen.tipo.entidad, lado.nombre))
            if columna is None:
                return None
            valor = self.traducir(otro)
            if isinstance(valor.tipo, Col):
                return None
            operador = _COMPARADORES[nodo.operador]
            if valor.tipo == Val("nulo"):
                negacion = "is not" if operador == "!=" else "is"
                return Expr(f"{origen.codigo}.{columna} {negacion} None", Val("booleano"), CMP)
            return Expr(f"{origen.codigo}.{columna} {operador} {self._clave(valor)}", Val("booleano"), CMP)
        return None

    def _pertenece_a_filas(self, entidad_fila: str, buscado: Expr, lista: str) -> Expr:
        """Si la instancia `buscado` esta entre las filas (dicts) de `lista`; compara por `id` si las filas lo traen."""
        columnas = self.modelo.atributos.get(entidad_fila, {})
        if not self.oraculo or "id" in columnas or not isinstance(buscado.tipo, Obj):
            return Expr(f'any(elemento.get("id") == {self._clave(buscado)} for elemento in {lista})', Val("booleano"))
        natural = self.modelo.naturales.get(buscado.tipo.entidad) or []
        if natural and all(a in columnas for a in natural):
            iguales = " and ".join(f'elemento.get("{a}") == {buscado.en(ATOMO)}.{a}' for a in natural)
            return Expr(f"any({iguales} for elemento in {lista})", Val("booleano"))
        raise NoTraducible(f"las filas de la respuesta no traen el id ni el identificador natural de '{buscado.tipo.entidad}'")

    def _clave(self, valor: Expr) -> str:
        """Lo que identifica a una instancia: su `id`, o el valor de una referencia."""
        if isinstance(valor.tipo, Obj):
            return f"{valor.en(ATOMO)}.id"
        if isinstance(valor.tipo, Val) and _categoria(valor.tipo) == "numero":
            return valor.codigo
        if isinstance(valor.tipo, Fila) and "id" in self.modelo.atributos.get(valor.tipo.entidad, {}):
            # Una fila de la respuesta que trae su `id` (un elemento de `result`).
            return f'{valor.en(ATOMO)}.get("id")'
        raise NoTraducible(f"'{valor.codigo}' no identifica una instancia")

    def _aritmetica(self, nodo: Binaria) -> Expr:
        izquierda, derecha = self.traducir(nodo.izquierda), self.traducir(nodo.derecha)
        for lado in (izquierda, derecha):
            if not (isinstance(lado.tipo, Val) and _categoria(lado.tipo) == "numero"):
                raise NoTraducible(f"aritmetica sobre algo que no es un numero ('{lado.codigo}')")
        if (
            nodo.operador == "/" and not self.oraculo
            and isinstance(nodo.derecha, Coleccion) and nodo.derecha.operacion in ("sum", "size")
            and _entidad_recorrida(nodo.derecha) != self.entidad_nueva
        ):
            # M6b: dividir por una suma o un conteo que puede ser cero (el costo promedio de un
            # material sin compras) es `invalid` en OCL y un 500 en el codigo: el PIM no dice que
            # vale en ese caso, asi que el cuerpo no se deriva. Si suma sobre la entidad que la
            # operacion da de alta, la fila nueva ya esta en la suma (M3).
            raise NoTraducible(f"divide por '{derecha.codigo}', que puede ser cero")
        decimal = "decimal" in (izquierda.tipo.tipo, derecha.tipo.tipo) or nodo.operador == "/"
        nivel = SUMA if nodo.operador in ("+", "-") else PROD
        return Expr(
            f"{izquierda.en(nivel)} {nodo.operador} {derecha.en(nivel, estricto=True)}",
            Val("decimal" if decimal else "entero"),
            nivel,
        )

    def _unaria(self, nodo: Unaria) -> Expr:
        operando = self.traducir(nodo.operando)
        if nodo.operador == "not":
            self._booleanos(operando)
            return Expr(f"not {operando.en(NOT)}", Val("booleano"), NOT)
        if not (isinstance(operando.tipo, Val) and _categoria(operando.tipo) == "numero"):
            raise NoTraducible("signo negativo sobre algo que no es un numero")
        return Expr(f"-{operando.en(SIGNO)}", operando.tipo, SIGNO)


# --------------------------------------------------------------------------
# Utilidades sobre el arbol (las comparte el compilador de operaciones)
# --------------------------------------------------------------------------


def _entidad_recorrida(nodo: Nodo) -> str | None:
    """La entidad de `E.allInstances()->select(...)->collect(...)->sum()`, o None."""
    while isinstance(nodo, Coleccion):
        nodo = nodo.origen
    if isinstance(nodo, Llamada) and nodo.nombre == "allInstances" and isinstance(nodo.origen, Variable):
        return nodo.origen.nombre
    return None


def conjuncion(nodo: Nodo) -> list[Nodo]:
    """Los terminos de una conjuncion: `a and (b and c)` -> [a, b, c]."""
    if isinstance(nodo, Binaria) and nodo.operador == "and":
        return conjuncion(nodo.izquierda) + conjuncion(nodo.derecha)
    return [nodo]


def _entidad_de_todas(nodo: Nodo) -> str | None:
    """`E.allInstances()` -> 'E'."""
    if isinstance(nodo, Llamada) and nodo.nombre == "allInstances" and isinstance(nodo.origen, Variable):
        return nodo.origen.nombre
    return None


entidad_de_todas = _entidad_de_todas


def _es_iterador(nodo: Nodo, iterador: str) -> bool:
    return isinstance(nodo, Variable) and nodo.nombre == iterador


def _navega_iterador(nodo: Nodo, iterador: str) -> bool:
    return isinstance(nodo, Navegacion) and not nodo.pre and _es_iterador(nodo.origen, iterador)


navega_iterador = _navega_iterador


def _es_igualdad_de_instancia(nodo: Nodo, iterador: str) -> bool:
    """`v = clave` (o `clave = v`) donde la clave no menciona al iterador."""
    if not (isinstance(nodo, Binaria) and nodo.operador == "="):
        return False
    if _es_iterador(nodo.izquierda, iterador):
        return not _menciona(nodo.derecha, iterador)
    if _es_iterador(nodo.derecha, iterador):
        return not _menciona(nodo.izquierda, iterador)
    return False


es_igualdad_de_instancia = _es_igualdad_de_instancia


def _menciona(nodo: Nodo | None, nombre: str) -> bool:
    if nodo is None:
        return False
    if isinstance(nodo, Variable):
        return nodo.nombre == nombre
    hijos = [getattr(nodo, a, None) for a in ("origen", "izquierda", "derecha", "operando", "argumento")]
    return any(_menciona(h, nombre) for h in hijos if isinstance(h, Nodo))


menciona = _menciona


def _nombre_python(nombre: str) -> str:
    return f"{nombre}_" if keyword.iskeyword(nombre) else nombre
