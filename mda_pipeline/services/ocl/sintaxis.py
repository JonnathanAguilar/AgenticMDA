"""Gramatica del subconjunto de OCL que usa el proyecto (ADR-022) y su arbol sintactico.

Cubre lo necesario para las reglas tipicas de una PYME: navegacion, comparaciones, totales y
estados.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from lark import Lark, Token, Transformer, v_args
from lark.exceptions import LarkError, UnexpectedCharacters, UnexpectedInput

GRAMATICA = r"""
?start: expr

?expr: expr "implies" disj        -> implica
     | disj
?disj: disj "or" conj             -> o
     | conj
?conj: conj "and" neg             -> y
     | neg
?neg: "not" neg                   -> no
    | comp
?comp: arit COMP arit             -> comparacion
     | arit
?arit: arit SUMA term             -> aritmetica
     | term
?term: term PROD factor           -> aritmetica
     | factor
?factor: "-" factor               -> negativo
       | postfijo

?postfijo: postfijo "." NOMBRE PRE?            -> navegacion
         | postfijo "." NOMBRE "(" ")"         -> llamada
         | postfijo "->" NOMBRE "(" [iterador] [expr] ")" -> coleccion
         | atomo

iterador: NOMBRE "|"

?atomo: NOMBRE                    -> variable
      | NUMERO                    -> numero
      | CADENA                    -> cadena
      | "true"                    -> verdadero
      | "false"                   -> falso
      | "null"                    -> nulo
      | "(" expr ")"

PRE: "@pre"
COMP: "<>" | "<=" | ">=" | "=" | "<" | ">"
SUMA: "+" | "-"
PROD: "*" | "/"
CADENA: /'[^']*'/
NUMERO: /\d+(\.\d+)?/
NOMBRE: /[A-Za-z_][A-Za-z0-9_]*/

%import common.WS
%ignore WS
"""


# --------------------------------------------------------------------------
# Arbol sintactico
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Nodo:
    """Base de los nodos; `columna` situa el error en la expresion."""


@dataclass(frozen=True)
class Variable(Nodo):
    nombre: str


@dataclass(frozen=True)
class Literal(Nodo):
    tipo: str  # numero, cadena, booleano, nulo
    valor: object


@dataclass(frozen=True)
class Navegacion(Nodo):
    origen: Nodo
    nombre: str
    pre: bool = False


@dataclass(frozen=True)
class Llamada(Nodo):
    origen: Nodo
    nombre: str


@dataclass(frozen=True)
class Coleccion(Nodo):
    origen: Nodo
    operacion: str
    iterador: str | None = None
    argumento: Nodo | None = None


@dataclass(frozen=True)
class Binaria(Nodo):
    operador: str
    izquierda: Nodo
    derecha: Nodo


@dataclass(frozen=True)
class Unaria(Nodo):
    operador: str
    operando: Nodo


@dataclass
class ErrorOCL(Exception):
    """La expresion no pertenece al subconjunto: no parsea o nombra algo inexistente."""

    mensaje: str
    detalles: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        return self.mensaje


@v_args(inline=True)
class _Construir(Transformer):
    def variable(self, nombre: Token) -> Variable:
        return Variable(str(nombre))

    def numero(self, valor: Token) -> Literal:
        texto = str(valor)
        return Literal("numero", float(texto) if "." in texto else int(texto))

    def cadena(self, valor: Token) -> Literal:
        return Literal("cadena", str(valor)[1:-1])

    def verdadero(self) -> Literal:
        return Literal("booleano", True)

    def falso(self) -> Literal:
        return Literal("booleano", False)

    def nulo(self) -> Literal:
        return Literal("nulo", None)

    def navegacion(self, origen: Nodo, nombre: Token, pre: Token | None = None) -> Navegacion:
        return Navegacion(origen, str(nombre), pre is not None)

    def llamada(self, origen: Nodo, nombre: Token) -> Llamada:
        return Llamada(origen, str(nombre))

    def iterador(self, nombre: Token) -> str:
        return str(nombre)

    def coleccion(
        self, origen: Nodo, operacion: Token, iterador: str | None, argumento: Nodo | None
    ) -> Coleccion:
        return Coleccion(origen, str(operacion), iterador, argumento)

    def comparacion(self, izquierda: Nodo, operador: Token, derecha: Nodo) -> Binaria:
        return Binaria(str(operador), izquierda, derecha)

    def aritmetica(self, izquierda: Nodo, operador: Token, derecha: Nodo) -> Binaria:
        return Binaria(str(operador), izquierda, derecha)

    def y(self, izquierda: Nodo, derecha: Nodo) -> Binaria:
        return Binaria("and", izquierda, derecha)

    def o(self, izquierda: Nodo, derecha: Nodo) -> Binaria:
        return Binaria("or", izquierda, derecha)

    def implica(self, izquierda: Nodo, derecha: Nodo) -> Binaria:
        return Binaria("implies", izquierda, derecha)

    def no(self, operando: Nodo) -> Unaria:
        return Unaria("not", operando)

    def negativo(self, operando: Nodo) -> Unaria:
        return Unaria("-", operando)


@lru_cache(maxsize=1)
def _parser() -> Lark:
    return Lark(GRAMATICA, parser="lalr", maybe_placeholders=True)


def analizar(expresion: str) -> Nodo:
    """El arbol de una expresion, o `ErrorOCL` con la posicion del fallo."""
    texto = (expresion or "").strip()
    if not texto:
        raise ErrorOCL("La expresion OCL esta vacia.")
    try:
        return _Construir().transform(_parser().parse(texto))
    except UnexpectedCharacters as exc:
        raise ErrorOCL(
            f"caracter inesperado {texto[exc.pos_in_stream]!r} en la columna {exc.column}"
        ) from exc
    except UnexpectedInput as exc:
        columna = getattr(exc, "column", "?")
        raise ErrorOCL(f"sintaxis no valida cerca de la columna {columna}") from exc
    except LarkError as exc:
        raise ErrorOCL(f"sintaxis no valida: {exc}") from exc
