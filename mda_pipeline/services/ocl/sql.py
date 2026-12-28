"""Traduce una invariante OCL simple a un CHECK de SQL (ADR-022).

Es simple si solo compara atributos de la propia instancia entre si o con literales, combinados con
and, or, not e implies.
"""

from __future__ import annotations

from services.ocl.sintaxis import Binaria, ErrorOCL, Literal, Navegacion, Nodo, Unaria, Variable, analizar

_COMPARADORES = {"=", "<>", "<", "<=", ">", ">="}


class _NoTraducible(Exception):
    pass


def a_check(expresion: str, columnas: set[str]) -> str | None:
    """La condicion SQL equivalente, o None si la invariante no es simple."""
    try:
        return _sql(analizar(expresion), columnas)
    except (ErrorOCL, _NoTraducible):
        return None


def _sql(nodo: Nodo, columnas: set[str]) -> str:
    if isinstance(nodo, Binaria):
        if nodo.operador in ("and", "or"):
            return f"({_sql(nodo.izquierda, columnas)} {nodo.operador.upper()} {_sql(nodo.derecha, columnas)})"
        if nodo.operador == "implies":
            return f"(NOT {_sql(nodo.izquierda, columnas)} OR {_sql(nodo.derecha, columnas)})"
        if nodo.operador in _COMPARADORES:
            izquierda, derecha = _termino(nodo.izquierda, columnas), _termino(nodo.derecha, columnas)
            if derecha == "NULL" or izquierda == "NULL":
                if nodo.operador not in ("=", "<>"):
                    raise _NoTraducible
                columna = izquierda if derecha == "NULL" else derecha
                return f"{columna} IS {'NOT ' if nodo.operador == '<>' else ''}NULL"
            return f"{izquierda} {nodo.operador} {derecha}"
    if isinstance(nodo, Unaria) and nodo.operador == "not":
        return f"NOT {_sql(nodo.operando, columnas)}"
    raise _NoTraducible


def _termino(nodo: Nodo, columnas: set[str]) -> str:
    if (
        isinstance(nodo, Navegacion)
        and not nodo.pre
        and isinstance(nodo.origen, Variable)
        and nodo.origen.nombre == "self"
        and nodo.nombre in columnas
    ):
        return nodo.nombre
    if isinstance(nodo, Literal):
        if nodo.tipo == "cadena":
            return "'" + str(nodo.valor).replace("'", "''") + "'"
        if nodo.tipo == "booleano":
            return "TRUE" if nodo.valor else "FALSE"
        if nodo.tipo == "nulo":
            return "NULL"
        return str(nodo.valor)
    if isinstance(nodo, Unaria) and nodo.operador == "-" and isinstance(nodo.operando, Literal):
        return f"-{_termino(nodo.operando, columnas)}"
    # Sin aritmetica: `total = subtotal * 1.15` sobre NUMERIC redondeado rechazaria filas
    # correctas por un centavo. Esas invariantes las hace cumplir el codigo, no la base.
    raise _NoTraducible


def normalizar(expresion: str) -> str:
    """Forma comparable de una condicion SQL: sin espacios, mayusculas ni parentesis externos."""
    texto = " ".join(expresion.split()).lower()
    while texto.startswith("(") and texto.endswith(")") and _equilibrado(texto[1:-1]):
        texto = texto[1:-1].strip()
    return texto


def _equilibrado(texto: str) -> bool:
    nivel = 0
    for caracter in texto:
        nivel += {"(": 1, ")": -1}.get(caracter, 0)
        if nivel < 0:
            return False
    return nivel == 0
