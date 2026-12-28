"""Ajusta los datos de prueba de las sondas para que cumplan las invariantes simples de la entidad (R2-F1).

Asi la sonda prueba la ruta y no un rechazo esperado de la base (CHECK de `services/ocl/sql.py`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from services.ocl.sintaxis import Binaria, ErrorOCL, Literal, Navegacion, Nodo, Unaria, Variable, analizar

_PASADAS = 8
_INVERSO = {"<": ">", "<=": ">=", ">": "<", ">=": "<=", "=": "=", "<>": "<>"}


@dataclass
class Resultado:
    """Valores ajustados y si todas las invariantes simples quedaron cumplidas."""

    valores: dict[str, Any]
    cumplidas: bool
    ajustados: list[str]


def satisfacer(
    valores: dict[str, Any],
    invariantes: list[str],
    anotaciones: dict[str, str],
) -> Resultado:
    """Ajusta `valores` para que cumplan las invariantes simples de la entidad."""
    tipados = {c: _a_python(v, anotaciones.get(c, "")) for c, v in valores.items()}
    arboles = [a for a in (_arbol(i) for i in invariantes) if a is not None]
    ajustados: list[str] = []

    for _ in range(_PASADAS):
        incumplida = next((a for a in arboles if _evaluar(a, tipados) is False), None)
        if incumplida is None:
            break
        if not _forzar(incumplida, tipados, ajustados):
            break

    cumplidas = all(_evaluar(a, tipados) is not False for a in arboles)
    salida = {
        c: _a_json(tipados[c], anotaciones.get(c, ""), valores[c]) for c in valores
    }
    return Resultado(salida, cumplidas, sorted(set(ajustados)))


# --------------------------------------------------------------------------
# Evaluacion
# --------------------------------------------------------------------------


def _arbol(expresion: str) -> Nodo | None:
    try:
        return analizar(expresion)
    except ErrorOCL:
        return None


def _campo(nodo: Nodo) -> str | None:
    if (
        isinstance(nodo, Navegacion)
        and not nodo.pre
        and isinstance(nodo.origen, Variable)
        and nodo.origen.nombre == "self"
    ):
        return nodo.nombre
    return None


def _literal(nodo: Nodo) -> tuple[bool, Any]:
    if isinstance(nodo, Literal):
        return True, nodo.valor
    if isinstance(nodo, Unaria) and nodo.operador == "-" and isinstance(nodo.operando, Literal):
        return True, -nodo.operando.valor  # type: ignore[operator]
    return False, None


def _termino(nodo: Nodo, valores: dict[str, Any]) -> tuple[bool, Any]:
    """(se conoce, valor) de un termino; desconocido si nombra algo fuera de la sonda."""
    campo = _campo(nodo)
    if campo is not None:
        return (campo in valores), valores.get(campo)
    return _literal(nodo)


def _evaluar(nodo: Nodo, valores: dict[str, Any]) -> bool | None:
    """True/False si la invariante se puede evaluar sobre los valores; None si no."""
    if isinstance(nodo, Binaria):
        if nodo.operador in ("and", "or", "implies"):
            izquierda = _evaluar(nodo.izquierda, valores)
            derecha = _evaluar(nodo.derecha, valores)
            if nodo.operador == "implies":
                izquierda = None if izquierda is None else not izquierda
            if izquierda is None or derecha is None:
                if nodo.operador == "and":
                    return False if False in (izquierda, derecha) else None
                return True if True in (izquierda, derecha) else None
            return (izquierda and derecha) if nodo.operador == "and" else (izquierda or derecha)
        if nodo.operador in _INVERSO:
            conocido_i, izquierda = _termino(nodo.izquierda, valores)
            conocido_d, derecha = _termino(nodo.derecha, valores)
            if not (conocido_i and conocido_d):
                return None
            return _comparar(nodo.operador, izquierda, derecha)
        return None
    if isinstance(nodo, Unaria) and nodo.operador == "not":
        valor = _evaluar(nodo.operando, valores)
        return None if valor is None else not valor
    return None


def _comparar(operador: str, izquierda: Any, derecha: Any) -> bool | None:
    try:
        izquierda, derecha = _comparables(izquierda, derecha)
        return {
            "=": izquierda == derecha,
            "<>": izquierda != derecha,
            "<": izquierda < derecha,
            "<=": izquierda <= derecha,
            ">": izquierda > derecha,
            ">=": izquierda >= derecha,
        }[operador]
    except TypeError:
        return None


def _comparables(a: Any, b: Any) -> tuple[Any, Any]:
    if a is None or b is None:
        return a, b
    if isinstance(a, (int, float, Decimal)) and not isinstance(a, bool) and isinstance(b, (int, float, Decimal)):
        return Decimal(str(a)), Decimal(str(b))
    return a, b


# --------------------------------------------------------------------------
# Ajuste
# --------------------------------------------------------------------------


def _forzar(nodo: Nodo, valores: dict[str, Any], ajustados: list[str]) -> bool:
    """Modifica un campo para que `nodo` se cumpla; False si no sabe como."""
    if isinstance(nodo, Binaria):
        if nodo.operador == "and":
            hecho = False
            for lado in (nodo.izquierda, nodo.derecha):
                if _evaluar(lado, valores) is False:
                    hecho = _forzar(lado, valores, ajustados) or hecho
            return hecho
        if nodo.operador == "or":
            return _forzar(nodo.izquierda, valores, ajustados) or _forzar(
                nodo.derecha, valores, ajustados
            )
        if nodo.operador == "implies":
            # Se cumple el consecuente: es lo que la regla quiere que sea cierto.
            return _forzar(nodo.derecha, valores, ajustados) or _forzar(
                Unaria("not", nodo.izquierda), valores, ajustados
            )
        if nodo.operador in _INVERSO:
            return _forzar_comparacion(nodo, valores, ajustados)
        return False
    if isinstance(nodo, Unaria) and nodo.operador == "not":
        operando = nodo.operando
        if isinstance(operando, Binaria) and operando.operador in _INVERSO:
            negado = {"=": "<>", "<>": "=", "<": ">=", "<=": ">", ">": "<=", ">=": "<"}
            return _forzar_comparacion(
                Binaria(negado[operando.operador], operando.izquierda, operando.derecha),
                valores,
                ajustados,
            )
    return False


def _forzar_comparacion(nodo: Binaria, valores: dict[str, Any], ajustados: list[str]) -> bool:
    """Asigna al campo de la izquierda (o de la derecha) un valor que cumple la comparacion."""
    for campo_nodo, otro, operador in (
        (nodo.izquierda, nodo.derecha, nodo.operador),
        (nodo.derecha, nodo.izquierda, _INVERSO[nodo.operador]),
    ):
        campo = _campo(campo_nodo)
        conocido, referencia = _termino(otro, valores)
        if campo is None or campo not in valores or not conocido or referencia is None:
            continue
        nuevo = _como(valores[campo], _valor_que_cumple(operador, referencia, valores[campo]))
        if nuevo is not None and _comparar(operador, nuevo, referencia):
            valores[campo] = nuevo
            ajustados.append(campo)
            return True
    return False


def _como(actual: Any, nuevo: Any) -> Any:
    """`nuevo` en el tipo numerico del valor actual del campo."""
    if nuevo is None or isinstance(nuevo, bool) or isinstance(actual, bool):
        return nuevo
    if isinstance(actual, Decimal) and isinstance(nuevo, (int, float, Decimal)):
        return Decimal(str(nuevo))
    if isinstance(actual, int) and isinstance(nuevo, (float, Decimal)):
        return int(nuevo) if Decimal(str(nuevo)) == int(nuevo) else nuevo
    return nuevo


def _valor_que_cumple(operador: str, referencia: Any, actual: Any) -> Any:
    """Un valor del tipo de `referencia` que cumple `valor <operador> referencia`."""
    if isinstance(referencia, float):
        referencia = Decimal(str(referencia))
    if operador in ("=", "<=", ">="):
        return referencia
    if isinstance(referencia, bool):
        return (not referencia) if operador == "<>" else None
    if isinstance(referencia, (int, Decimal, float)):
        paso = 1 if isinstance(referencia, int) else Decimal("1.00")
        if operador == "<":
            return referencia - paso
        if operador == ">" or operador == "<>":
            return referencia + paso
    if isinstance(referencia, datetime):
        return referencia + (timedelta(days=-1) if operador == "<" else timedelta(days=1))
    if isinstance(referencia, date):
        return referencia + (timedelta(days=-1) if operador == "<" else timedelta(days=1))
    if isinstance(referencia, str) and operador == "<>":
        return f"{actual}-otro" if actual == referencia else (actual or "valor")
    return None


# --------------------------------------------------------------------------
# Conversion entre JSON y Python
# --------------------------------------------------------------------------


def _a_python(valor: Any, anotacion: str) -> Any:
    try:
        if anotacion == "Decimal" and valor is not None:
            return Decimal(str(valor))
        if anotacion == "date" and isinstance(valor, str):
            return date.fromisoformat(valor)
        if anotacion == "datetime" and isinstance(valor, str):
            return datetime.fromisoformat(valor)
    except (InvalidOperation, ValueError):
        return valor
    return valor


def _a_json(valor: Any, anotacion: str, original: Any) -> Any:
    if isinstance(valor, Decimal):
        if anotacion == "Decimal" or isinstance(original, str):
            return f"{valor:.2f}"
        return int(valor) if valor == valor.to_integral_value() else float(valor)
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    return valor
