"""Comprueba que una expresion OCL se refiere a cosas que existen en el PIM (ADR-022).

No la evalua: verifica entidades, atributos, roles y tipos, que es lo que el Micro-QA puede
garantizar sin datos.
"""

from __future__ import annotations

from dataclasses import dataclass, field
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

ITERADORAS = {"forAll", "exists", "select", "reject", "collect", "isUnique", "any"}
SIN_ARGUMENTO = {"size", "isEmpty", "notEmpty", "sum"}
CON_ARGUMENTO = {"includes", "excludes"}
OPERACIONES = ITERADORAS | SIN_ARGUMENTO | CON_ARGUMENTO

# Variable reservada: el momento en que se ejecuta la operacion (fecha y hora), M6b.
AHORA = "ahora"

ESCALARES = {"texto", "entero", "decimal", "booleano", "fecha", "fecha_hora", "mes", "referencia", "enumeracion"}


# --------------------------------------------------------------------------
# Tipos
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Objeto:
    entidad: str


@dataclass(frozen=True)
class ColeccionDe:
    elemento: Any


@dataclass(frozen=True)
class Valor:
    tipo: str
    admitidos: tuple[str, ...] = ()
    origen: str = ""


@dataclass(frozen=True)
class Opaco:
    pass


OPACO = Opaco()
BOOLEANO = Valor("booleano")
NUMERO = Valor("decimal")


# --------------------------------------------------------------------------
# Contexto: que existe en el PIM y que variables ve la expresion
# --------------------------------------------------------------------------


@dataclass
class Contexto:
    """El PIM indexado y las variables visibles en una expresion."""

    atributos: dict[str, dict[str, dict[str, Any]]]
    roles: dict[str, dict[str, bool]]  # entidad -> rol -> es_coleccion
    variables: dict[str, Any] = field(default_factory=dict)
    postcondicion: bool = False

    @classmethod
    def del_pim(cls, pim: dict[str, Any]) -> Contexto:
        atributos = {
            e["identificador"]: {a["nombre"]: a for a in e.get("atributos", [])}
            for e in pim.get("entidades", [])
        }
        roles: dict[str, dict[str, bool]] = {e: {} for e in atributos}
        for r in pim.get("relaciones", []):
            origen, destino, cardinalidad = r.get("origen"), r.get("destino"), str(r.get("cardinalidad"))
            cardinalidad = cardinalidad.rsplit(".", 1)[-1].lower()
            hacia_destino = cardinalidad in ("uno_a_muchos", "muchos_a_muchos")
            hacia_origen = cardinalidad in ("muchos_a_uno", "muchos_a_muchos")
            if origen in roles:
                roles[origen][destino] = hacia_destino
            if destino in roles:
                roles[destino][origen] = hacia_origen
        return cls(atributos=atributos, roles=roles)

    def con(self, variables: dict[str, Any]) -> Contexto:
        return Contexto(self.atributos, self.roles, {**self.variables, **variables}, self.postcondicion)


def contexto_de_invariante(pim: dict[str, Any], entidad: str) -> Contexto:
    """Una invariante se evalua sobre cada instancia: `self` es la entidad."""
    return Contexto.del_pim(pim).con({"self": Objeto(entidad)})


def contexto_de_operacion(
    pim: dict[str, Any], operacion: dict[str, Any], postcondicion: bool = False
) -> Contexto:
    """Pre y postcondiciones ven `self` (la entidad propietaria) y las entradas.

    Las postcondiciones ven ademas `result`, cuyo tipo el PIM describe en texto y por
    eso no se comprueba.
    """
    contexto = Contexto.del_pim(pim)
    variables: dict[str, Any] = {"self": Objeto(operacion.get("entidad_propietaria", ""))}
    for entrada in operacion.get("entradas", []):
        tipo = _valor_de_tipo(entrada.get("tipo_logico"))
        if tipo == "lista":
            elemento = entrada.get("tipo_elemento") or ""
            variables[entrada["nombre"]] = ColeccionDe(
                Objeto(elemento) if elemento in contexto.atributos else Valor(elemento)
            )
        else:
            variables[entrada["nombre"]] = Valor(tipo, origen=entrada["nombre"])
    if postcondicion:
        variables["result"] = OPACO
    # M6b: el momento de la operacion (la fecha de anulacion, un lote no caducado). Solo en
    # pre y postcondiciones: una invariante con «ahora» cambiaria de valor sin que nada cambie.
    variables.setdefault(AHORA, Valor("fecha_hora", origen=AHORA))
    contexto.variables = variables
    contexto.postcondicion = postcondicion
    return contexto


def _valor_de_tipo(tipo: Any) -> str:
    return str(getattr(tipo, "value", tipo) or "")


# --------------------------------------------------------------------------
# Comprobacion
# --------------------------------------------------------------------------


def comprobar(expresion: str, contexto: Contexto) -> Nodo:
    """Analiza y comprueba la expresion; `ErrorOCL` con lo que falta y lo disponible."""
    arbol = analizar(expresion)
    _Comprobador(contexto).tipo(arbol)
    return arbol


def errores_de(expresion: str, contexto: Contexto) -> str | None:
    """El motivo por el que la condicion no es valida, o None si lo es.

    Una invariante, una precondicion o una postcondicion es una condicion: desde M2
    (D10) su tipo tiene que ser booleano. `self.stock + 1` no dice nada que se cumpla.
    """
    try:
        tipo = _Comprobador(contexto).tipo(analizar(expresion))
    except ErrorOCL as exc:
        return str(exc)
    categoria = _categoria(tipo)
    if categoria not in (None, "booleano"):
        return f"La expresion es un {categoria}, no una condicion: compara su valor con algo (p. ej. '... > 0')."
    return None


class _Comprobador:
    """Recorre el arbol OCL y comprueba nombres y tipos."""
    def __init__(self, contexto: Contexto) -> None:
        self.contexto = contexto

    def tipo(self, nodo: Nodo) -> Any:
        metodo = getattr(self, f"_{type(nodo).__name__.lower()}")
        return metodo(nodo)

    # ---- hojas -------------------------------------------------------------

    def _variable(self, nodo: Variable) -> Any:
        if nodo.nombre in self.contexto.variables:
            return self.contexto.variables[nodo.nombre]
        if nodo.nombre in self.contexto.atributos:
            # Solo como origen de allInstances(); _llamada lo resuelve.
            return ("entidad", nodo.nombre)
        visibles = sorted(self.contexto.variables)
        raise ErrorOCL(
            f"'{nodo.nombre}' no es una variable visible ni una entidad del PIM. "
            f"Visibles: {visibles}"
            + ("" if self.contexto.postcondicion else " ('result' solo existe en las postcondiciones)")
            + f". Entidades (con allInstances()): {sorted(self.contexto.atributos)}."
        )

    def _literal(self, nodo: Literal) -> Any:
        return Valor({"numero": "decimal", "cadena": "texto"}.get(nodo.tipo, nodo.tipo))

    # ---- navegacion ---------------------------------------------------------

    def _navegacion(self, nodo: Navegacion) -> Any:
        if nodo.pre and not self.contexto.postcondicion:
            raise ErrorOCL(f"'{nodo.nombre}@pre' solo puede usarse en una postcondicion.")
        origen = self.tipo(nodo.origen)
        if isinstance(origen, tuple):
            raise ErrorOCL(
                f"La entidad '{origen[1]}' no tiene propiedades propias: usa "
                f"{origen[1]}.allInstances() o navega desde self."
            )
        if isinstance(origen, Opaco):
            return OPACO
        if isinstance(origen, ColeccionDe):
            # Navegar sobre una coleccion es el collect implicito de OCL.
            return ColeccionDe(self._propiedad(origen.elemento, nodo.nombre))
        return self._propiedad(origen, nodo.nombre)

    def _propiedad(self, origen: Any, nombre: str) -> Any:
        if isinstance(origen, Opaco):
            return OPACO
        if not isinstance(origen, Objeto):
            raise ErrorOCL(
                f"No se puede navegar a '{nombre}' desde un valor escalar"
                + (f" ('{origen.origen}')" if isinstance(origen, Valor) and origen.origen else "")
                + "."
            )
        entidad = origen.entidad
        atributos = self.contexto.atributos.get(entidad)
        if atributos is None:
            raise ErrorOCL(f"La entidad '{entidad}' no existe en el PIM.")
        if nombre in atributos:
            atributo = atributos[nombre]
            return Valor(
                _valor_de_tipo(atributo.get("tipo_logico")),
                tuple(atributo.get("valores_admitidos") or ()),
                origen=f"{entidad}.{nombre}",
            )
        roles = self.contexto.roles.get(entidad, {})
        if nombre in roles:
            return ColeccionDe(Objeto(nombre)) if roles[nombre] else Objeto(nombre)
        raise ErrorOCL(
            f"'{entidad}' no tiene el atributo ni el rol '{nombre}'. "
            f"Atributos: {sorted(atributos)}. Roles (por sus relaciones): {sorted(roles) or 'ninguno'}."
        )

    def _llamada(self, nodo: Llamada) -> Any:
        origen = self.tipo(nodo.origen)
        if nodo.nombre != "allInstances" or not isinstance(origen, tuple):
            raise ErrorOCL(
                f"Llamada no admitida: '.{nodo.nombre}()'. Solo existe "
                "<entidad>.allInstances(); las operaciones de coleccion se escriben con '->'."
            )
        return ColeccionDe(Objeto(origen[1]))

    # ---- colecciones ----------------------------------------------------------

    def _coleccion(self, nodo: Coleccion) -> Any:
        if nodo.operacion not in OPERACIONES:
            raise ErrorOCL(
                f"Operacion de coleccion no admitida: '->{nodo.operacion}()'. "
                f"Admitidas: {sorted(OPERACIONES)}."
            )
        origen = self.tipo(nodo.origen)
        if isinstance(origen, Opaco):
            elemento = OPACO
        elif isinstance(origen, ColeccionDe):
            elemento = origen.elemento
        else:
            raise ErrorOCL(
                f"'->{nodo.operacion}()' se aplica a colecciones, y su origen no lo es. "
                "Una coleccion sale de un rol a muchos, de una entrada de tipo lista o de "
                "<entidad>.allInstances()."
            )

        if nodo.operacion in SIN_ARGUMENTO:
            if nodo.argumento is not None or nodo.iterador:
                raise ErrorOCL(f"'->{nodo.operacion}()' no lleva argumentos.")
            return NUMERO if nodo.operacion in ("size", "sum") else BOOLEANO

        if nodo.argumento is None:
            raise ErrorOCL(f"'->{nodo.operacion}(...)' necesita un argumento.")
        if nodo.operacion in CON_ARGUMENTO:
            self.tipo(nodo.argumento)
            return BOOLEANO

        # Iteradoras: el cuerpo ve el elemento con el nombre del iterador.
        if not nodo.iterador:
            raise ErrorOCL(
                f"'->{nodo.operacion}' necesita un iterador con nombre: "
                f"->{nodo.operacion}(x | ...)."
            )
        cuerpo = _Comprobador(self.contexto.con({nodo.iterador: elemento})).tipo(nodo.argumento)
        if nodo.operacion in ("select", "reject"):
            return origen
        if nodo.operacion == "collect":
            return ColeccionDe(cuerpo)
        if nodo.operacion == "any":
            return elemento
        return BOOLEANO

    # ---- operadores --------------------------------------------------------------

    def _binaria(self, nodo: Binaria) -> Any:
        izquierda, derecha = self.tipo(nodo.izquierda), self.tipo(nodo.derecha)
        if nodo.operador in ("=", "<>"):
            self._valor_admitido(izquierda, nodo.derecha)
            self._valor_admitido(derecha, nodo.izquierda)
        self._operandos(nodo, izquierda, derecha)
        if nodo.operador in ("+", "-", "*", "/"):
            return NUMERO
        return BOOLEANO

    def _operandos(self, nodo: Binaria, izquierda: Any, derecha: Any) -> None:
        """Los operandos deben tener el tipo que pide el operador (M2)."""
        a, b = _categoria(izquierda), _categoria(derecha)
        if None in (a, b):
            return  # `result`, o un tipo que no se conoce: no se juzga.
        texto = f"'{_mostrar(nodo.izquierda)} {nodo.operador} {_mostrar(nodo.derecha)}'"
        operador = nodo.operador
        if operador in ("and", "or", "implies"):
            if a != "booleano" or b != "booleano":
                raise ErrorOCL(f"{texto}: '{operador}' une condiciones, y aqui une {a} con {b}.")
        elif operador in ("+", "-", "*", "/"):
            if a != "numero" or b != "numero":
                raise ErrorOCL(f"{texto}: la aritmetica es entre numeros, y aqui opera {a} con {b}.")
        elif operador in ("<", "<=", ">", ">="):
            if a != b or a not in ("numero", "texto", "temporal"):
                raise ErrorOCL(f"{texto}: solo se ordenan numeros, textos o fechas del mismo tipo; aqui {a} y {b}.")
        elif operador in ("=", "<>"):
            if "nulo" in (a, b):
                return
            # Una instancia se compara con otra o con una referencia (su clave).
            if "instancia" in (a, b) and {a, b} <= {"instancia", "numero"}:
                return
            if a != b:
                raise ErrorOCL(f"{texto}: se compara {a} con {b}.")

    def _valor_admitido(self, tipo: Any, otro: Nodo) -> None:
        """Comparar una enumeracion con un texto exige que el texto sea un valor admitido."""
        if (
            isinstance(tipo, Valor)
            and tipo.tipo == "enumeracion"
            and tipo.admitidos
            and isinstance(otro, Literal)
            and otro.tipo == "cadena"
            and otro.valor not in tipo.admitidos
        ):
            raise ErrorOCL(
                f"'{otro.valor}' no es un valor admitido de {tipo.origen}. "
                f"Admitidos: {list(tipo.admitidos)}."
            )

    def _unaria(self, nodo: Unaria) -> Any:
        categoria = _categoria(self.tipo(nodo.operando))
        esperada = "booleano" if nodo.operador == "not" else "numero"
        if categoria is not None and categoria != esperada:
            raise ErrorOCL(f"'{nodo.operador}' se aplica a un {esperada}, y aqui a un {categoria}.")
        return BOOLEANO if nodo.operador == "not" else NUMERO


_CATEGORIAS = {
    "entero": "numero",
    "decimal": "numero",
    "referencia": "numero",
    "texto": "texto",
    "enumeracion": "texto",
    "booleano": "booleano",
    # Fecha, fecha y hora y mes se comparan entre si: el dia o el mes (M2).
    "fecha": "temporal",
    "fecha_hora": "temporal",
    "mes": "temporal",
    "nulo": "nulo",
}


def _categoria(tipo: Any) -> str | None:
    """Categoria de un tipo para los operadores; None si no se juzga."""
    if isinstance(tipo, Objeto):
        return "instancia"
    if isinstance(tipo, ColeccionDe):
        return "coleccion"
    if isinstance(tipo, Valor):
        return _CATEGORIAS.get(tipo.tipo)
    return None


def _mostrar(nodo: Nodo) -> str:
    """Un operando, para el mensaje: el nombre si lo tiene."""
    if isinstance(nodo, Variable):
        return nodo.nombre
    if isinstance(nodo, Navegacion):
        return f"{_mostrar(nodo.origen)}.{nodo.nombre}{'@pre' if nodo.pre else ''}"
    if isinstance(nodo, Literal):
        return repr(nodo.valor) if nodo.tipo == "cadena" else str(nodo.valor).lower()
    return "..."
