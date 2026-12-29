"""Corpus de casos de estudio, tal como lo ven las pruebas."""

from __future__ import annotations

from services.corpus_repository import leer_semilla

CASOS: dict[str, str] = {caso.nombre: caso.requisitos for caso in leer_semilla()}


def cargar_caso(nombre: str) -> str:
    """Devuelve los requisitos en lenguaje natural de un caso de la semilla."""
    if nombre not in CASOS:
        disponibles = ", ".join(sorted(CASOS))
        raise KeyError(f"Caso '{nombre}' inexistente. Disponibles: {disponibles}.")
    return CASOS[nombre]


def nombres_casos() -> list[str]:
    """Nombres cortos de todos los casos, en orden estable."""
    return sorted(CASOS)
