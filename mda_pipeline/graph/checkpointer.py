"""Checkpointer del grafo sobre MongoDB Atlas."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

from config.logging_config import get_logger
from config.settings import get_settings

logger = get_logger(__name__)


class CheckpointerNotConfiguredError(RuntimeError):
    """No hay URI de MongoDB para construir el checkpointer."""


TIPOS_DEL_ESTADO = [("schemas.state", "RunStatus"), ("schemas.state", "LayerName")]


def serializador():
    """Serializador del checkpointer con los enums del estado registrados."""
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

    return JsonPlusSerializer(allowed_msgpack_modules=TIPOS_DEL_ESTADO)


@contextmanager
def mongo_checkpointer(db_name: str | None = None):
    """Checkpointer de MongoDB como gestor de contexto."""
    from langgraph.checkpoint.mongodb import MongoDBSaver

    from services.state_repository import nuevo_cliente

    settings = get_settings()
    uri = settings.resolved_mongodb_uri
    if not uri:
        raise CheckpointerNotConfiguredError(
            "Falta MONGODB_URI en el archivo .env: no se puede construir el "
            "checkpointer del grafo."
        )
    cliente = nuevo_cliente(uri)
    try:
        saver = MongoDBSaver(
            cliente, db_name or settings.mongodb_db, serde=serializador()
        )
        logger.info("Checkpointer de MongoDB activo")
        yield saver
    finally:
        cliente.close()


def describe_checkpoint(run_id: str) -> dict[str, Any] | None:
    """Resumen del ultimo checkpoint de una ejecucion, para verificacion."""
    with mongo_checkpointer() as saver:
        punto = saver.get_tuple({"configurable": {"thread_id": run_id}})
        if punto is None:
            return None
        canales = punto.checkpoint.get("channel_values", {})
        return {
            "thread_id": run_id,
            "paso": punto.metadata.get("step") if punto.metadata else None,
            "capa": str(canales.get("current_layer")),
            "intentos": canales.get("attempts"),
            "es_valido": canales.get("is_valid"),
            "claves": sorted(canales),
        }
