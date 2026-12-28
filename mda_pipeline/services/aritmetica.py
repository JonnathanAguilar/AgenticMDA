"""Cuentas explicitas de los textos del plan de aceptacion (F11 de la primera corrida del OE4).

En la corrida del 9-nov el agente de aceptacion escribio «un solo total de 5.60 (0.40 + 0.70 +
5.00)»: la suma da 6.10, el sistema respondio 6.10 y el criterio quedo como fallo del PIM. Un
oraculo con una cuenta mal hecha mide al oraculo, no al sistema. Aqui se recalculan, sin LLM,
las cuentas que el propio texto escribe entre parentesis despues de un valor.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

# Un numero (1.50, 1,50, 12) seguido de una cuenta entre parentesis.
_VALOR_CON_CUENTA = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*\(")
_CARACTERES_DE_CUENTA = re.compile(r"^[\d\s.,+\-*/x×()]+$")
_OPERADOR = re.compile(r"[+\-*/x×]")
TOLERANCIA = Decimal("0.005")


@dataclass(frozen=True)
class Cuenta:
    """Un valor declarado y la cuenta que lo justifica en el mismo texto."""

    declarado: Decimal
    expresion: str
    calculado: Decimal

    @property
    def coincide(self) -> bool:
        return abs(self.declarado - self.calculado) <= TOLERANCIA

    def describir(self) -> str:
        return f"{_texto(self.declarado)} ({self.expresion}) da {_texto(self.calculado)}"


def cuentas(texto: str) -> list[Cuenta]:
    """Las cuentas explicitas del texto que se pueden evaluar."""
    encontradas: list[Cuenta] = []
    for coincidencia in _VALOR_CON_CUENTA.finditer(texto or ""):
        inicio = coincidencia.end() - 1
        fin = _cierre(texto, inicio)
        if fin is None:
            continue
        expresion = texto[inicio + 1 : fin].strip()
        if not _CARACTERES_DE_CUENTA.match(expresion) or not _OPERADOR.search(expresion):
            continue
        declarado = _numero(coincidencia.group(1))
        calculado = evaluar(expresion)
        if declarado is None or calculado is None:
            continue
        encontradas.append(Cuenta(declarado, expresion, calculado))
    return encontradas


def inconsistentes(*textos: str) -> list[Cuenta]:
    """Las cuentas cuyo resultado no es el valor que el texto declara."""
    return [c for texto in textos for c in cuentas(texto) if not c.coincide]


def recalculado_coincide(textos: list[str], obtenido: object) -> Cuenta | None:
    """La cuenta mal hecha cuyo resultado correcto es justo lo que respondio el sistema."""
    valor = _numero(str(obtenido))
    if valor is None:
        return None
    for cuenta in inconsistentes(*textos):
        if abs(cuenta.calculado - valor) <= TOLERANCIA:
            return cuenta
    return None


def evaluar(expresion: str) -> Decimal | None:
    """Evalua + - * / y parentesis con Decimal; None si no es una cuenta bien formada."""
    fichas = _fichas(expresion)
    if fichas is None:
        return None
    posicion = 0

    def suma() -> Decimal:
        nonlocal posicion
        valor = producto()
        while posicion < len(fichas) and fichas[posicion] in ("+", "-"):
            operador = fichas[posicion]
            posicion += 1
            derecho = producto()
            valor = valor + derecho if operador == "+" else valor - derecho
        return valor

    def producto() -> Decimal:
        nonlocal posicion
        valor = factor()
        while posicion < len(fichas) and fichas[posicion] in ("*", "/"):
            operador = fichas[posicion]
            posicion += 1
            derecho = factor()
            valor = valor * derecho if operador == "*" else valor / derecho
        return valor

    def factor() -> Decimal:
        nonlocal posicion
        if posicion >= len(fichas):
            raise ValueError("cuenta incompleta")
        ficha = fichas[posicion]
        posicion += 1
        if ficha == "(":
            valor = suma()
            if posicion >= len(fichas) or fichas[posicion] != ")":
                raise ValueError("parentesis sin cerrar")
            posicion += 1
            return valor
        if ficha == "-":
            return -factor()
        if isinstance(ficha, Decimal):
            return ficha
        raise ValueError(f"ficha inesperada {ficha!r}")

    try:
        resultado = suma()
    except (ValueError, ArithmeticError, InvalidOperation):
        return None
    return resultado if posicion == len(fichas) else None


def _fichas(expresion: str) -> list[object] | None:
    fichas: list[object] = []
    for parte in re.findall(r"\d+(?:[.,]\d+)?|[+\-*/x×()]|\S", expresion):
        if parte in ("x", "×"):
            fichas.append("*")
        elif parte in ("+", "-", "*", "/", "(", ")"):
            fichas.append(parte)
        else:
            numero = _numero(parte)
            if numero is None:
                return None
            fichas.append(numero)
    return fichas


def _numero(texto: str) -> Decimal | None:
    texto = texto.strip()
    if re.fullmatch(r"-?\d+,\d+", texto):
        texto = texto.replace(",", ".")
    try:
        return Decimal(texto)
    except InvalidOperation:
        return None


def _cierre(texto: str, inicio: int) -> int | None:
    profundidad = 0
    for i in range(inicio, len(texto)):
        if texto[i] == "(":
            profundidad += 1
        elif texto[i] == ")":
            profundidad -= 1
            if profundidad == 0:
                return i
    return None


def _texto(valor: Decimal) -> str:
    return f"{valor:.2f}"
