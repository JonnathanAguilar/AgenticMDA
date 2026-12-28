"""Ensayos por agente de la evaluacion empirica, en MongoDB Atlas (Fases 8 y 9).

Un ensayo es la ejecucion aislada de un agente sobre una entrada de referencia congelada,
identificado por (experimento, agente, modelo, caso, repeticion).
"""

from __future__ import annotations

from typing import Any

from pymongo import ASCENDING
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError

from services.state_repository import get_database

ENSAYOS_COLLECTION = "ensayos"

CLAVE = ("experimento", "agente", "modelo", "caso", "repeticion")


def _ensayos() -> Collection:
    return get_database()[ENSAYOS_COLLECTION]


def ensure_indexes() -> None:
    _ensayos().create_index(
        [(campo, ASCENDING) for campo in CLAVE], unique=True, name="uq_ensayo"
    )


def existe(clave: dict[str, Any]) -> bool:
    return _ensayos().find_one(clave, {"_id": True}) is not None


def guardar(documento: dict[str, Any]) -> bool:
    """Inserta un ensayo; devuelve False si ya existia (otro proceso lo termino)."""
    try:
        _ensayos().insert_one(dict(documento))
    except DuplicateKeyError:
        return False
    return True


def listar(experimento: str, sin_artefacto: bool = True) -> list[dict[str, Any]]:
    """Ensayos de un experimento. Sin el artefacto por defecto: pesa y no siempre hace falta."""
    proyeccion: dict[str, Any] = {"_id": False}
    if sin_artefacto:
        proyeccion["artefacto"] = False
    return list(_ensayos().find({"experimento": experimento}, proyeccion))


def eliminar_experimento(experimento: str) -> int:
    """Borra un experimento completo. Uso en pruebas y en pilotos descartados."""
    return _ensayos().delete_many({"experimento": experimento}).deleted_count
