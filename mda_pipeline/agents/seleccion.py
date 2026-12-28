"""Mejor de N con seleccion determinista (M3, ADR-041).

Cada intento genera K candidatos y todos pasan por el mismo Micro-QA. Se elige con una regla fija,
sin otro LLM de juez: primero uno valido, luego el de mejor puntaje y, a igualdad, el de menor
indice.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from typing import Any, Protocol

from agents.base import AttemptResult


class Puntaje(Protocol):
    """Lo que una capa sabe de un candidato valido, ordenable: mayor es mejor."""

    def clave(self) -> tuple[Any, ...]: ...

    def como_dict(self) -> dict[str, Any]: ...


@dataclass
class Candidato:
    """Un candidato de la ronda: la llamada, lo que dijo el Micro-QA y su puntaje."""

    indice: int
    llamada: AttemptResult
    artefacto: dict[str, Any] | None = None
    feedback: str | None = None
    puntaje: Puntaje | None = None

    @property
    def valido(self) -> bool:
        return self.artefacto is not None

    @property
    def errores(self) -> int:
        return contar_errores(self.feedback)

    def clave(self) -> tuple[Any, ...]:
        if self.valido:
            return (1, *(self.puntaje.clave() if self.puntaje else ()), -self.indice)
        # 2: rechazado con candidato; 1: sin candidato (truncado); 0: fallo de transporte.
        nivel = 0 if self.llamada.transport_error else 2 if self.llamada.candidate is not None else 1
        return (0, nivel, -self.errores, -self.indice)

    def resumen(self) -> dict[str, Any]:
        """Para el evento: que paso con cada candidato y por que se eligio uno."""
        return {
            "indice": self.indice,
            "valido": self.valido,
            "errores": self.errores,
            "transporte": self.llamada.transport_error is not None,
            "tokens": dict(self.llamada.token_usage),
            "puntaje": self.puntaje.como_dict() if self.puntaje else None,
            "feedback": (self.feedback or self.llamada.transport_error or "")[:600] or None,
        }


def contar_errores(feedback: str | None) -> int:
    """Cuantos problemas senala el Micro-QA: una linea `- ...` por error."""
    if not feedback:
        return 0
    return max(1, sum(1 for linea in feedback.splitlines() if linea.startswith("- ")))


def elegir(candidatos: list[Candidato]) -> Candidato:
    """El mejor candidato de la ronda segun la regla del modulo."""
    if not candidatos:
        raise ValueError("No hay candidatos que elegir.")
    return max(candidatos, key=Candidato.clave)


def variantes(llm: Any, k: int, temperatura: float) -> list[Any]:
    """K motores: el configurado y K-1 copias con mas temperatura, para que los candidatos no salgan iguales."""
    actual = getattr(llm, "temperature", None)
    copiar = getattr(llm, "model_copy", None)
    if isinstance(actual, (int, float)) and actual < temperatura and callable(copiar):
        otro = copiar(update={"temperature": temperatura})
    else:
        otro = llm
    return [llm] + [otro] * (k - 1)


def mejor_de_n(
    k: int,
    invocar: Callable[[Any, int], AttemptResult],
    validar: Callable[[AttemptResult], tuple[dict[str, Any] | None, str | None]],
    llm: Any,
    temperatura: float,
    puntuar: Callable[[dict[str, Any]], Puntaje] | None = None,
) -> tuple[AttemptResult, list[Candidato], Candidato]:
    """Genera K candidatos en paralelo, los valida y devuelve el elegido."""
    inicio = time.perf_counter()
    motores = variantes(llm, k, temperatura)
    with ThreadPoolExecutor(max_workers=k) as hilos:
        llamadas = list(hilos.map(invocar, motores, range(k)))

    candidatos: list[Candidato] = []
    for indice, llamada in enumerate(llamadas):
        if llamada.transport_error:
            candidatos.append(Candidato(indice, llamada))
            continue
        artefacto, feedback = validar(llamada)
        puntaje = puntuar(artefacto) if artefacto is not None and puntuar else None
        candidatos.append(Candidato(indice, llamada, artefacto, feedback, puntaje))

    elegido = elegir(candidatos)
    tokens: dict[str, int] = {}
    for llamada in llamadas:
        for clave, valor in llamada.token_usage.items():
            tokens[clave] = tokens.get(clave, 0) + int(valor)
    ronda = replace(elegido.llamada, token_usage=tokens, elapsed=time.perf_counter() - inicio)
    return ronda, candidatos, elegido
