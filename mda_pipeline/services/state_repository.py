"""Persistencia de artefactos y bitacora del pipeline en MongoDB Atlas.

Guarda lo que pasa en cada ejecución, y lo devuelve a la interfaz para que el usuario pueda ver el progreso y los resultados.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import certifi
from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import PyMongoError

from config.logging_config import get_logger
from config.settings import get_settings
from schemas.state import LayerName, RunStatus, utc_now_iso

logger = get_logger(__name__)

RUNS_COLLECTION = "runs"
EVENTS_COLLECTION = "events"


class PersistenceNotConfiguredError(RuntimeError):
    """No hay URI de MongoDB en la configuracion."""


def nuevo_cliente(uri: str, **opciones: Any) -> MongoClient:
    """Cliente de MongoDB con las opciones comunes del proyecto."""
    settings = get_settings()
    return MongoClient(
        uri,
        tlsCAFile=certifi.where(),
        serverSelectionTimeoutMS=settings.mongodb_timeout_ms,
        connectTimeoutMS=settings.mongodb_timeout_ms,
        appname=settings.app_name,
        **opciones,
    )


@lru_cache(maxsize=1)
def get_client() -> MongoClient:
    """Crea una sola conexión a MongoDB Atlas para todo el proceso. Idempotente."""
    uri = get_settings().resolved_mongodb_uri
    if not uri:
        raise PersistenceNotConfiguredError()
    return nuevo_cliente(uri, tz_aware=True)


def get_database() -> Database:
    """Base de datos activa del pipeline."""
    return get_client()[get_settings().mongodb_db]


def _runs() -> Collection:
    """Guarda un documento por ejecucion, con sus artefactos y metricas."""
    return get_database()[RUNS_COLLECTION]


def _events() -> Collection:
    """Bitacora inmutable de cada ejecucion."""
    return get_database()[EVENTS_COLLECTION]


def ping() -> bool:
    """Verifica conectividad real contra Atlas."""
    try:
        get_client().admin.command("ping")
        return True
    except (PyMongoError, PersistenceNotConfiguredError) as exc:
        logger.warning("Ping a MongoDB fallido: %s", exc)
        return False


def ensure_indexes() -> None:
    """Crea los indices requeridos. Idempotente, se llama al arrancar la API."""
    _runs().create_index([("run_id", ASCENDING)], unique=True, name="uq_run_id")
    _runs().create_index([("created_at", DESCENDING)], name="ix_runs_created_at")
    # Recuperar la bitacora de una ejecucion en orden cronologico es la
    # consulta dominante (reproduccion del stream y analisis de bucles).
    _events().create_index(
        [("run_id", ASCENDING), ("timestamp", ASCENDING)], name="ix_events_run_ts"
    )
    logger.info("Indices de MongoDB verificados")


def create_run(
    run_id: str, nl_requirements: str, metadata: dict[str, Any] | None = None
) -> str:
    """Registra una nueva ejecucion y devuelve su `run_id`."""
    documento = {
        "run_id": run_id,
        "nl_requirements": nl_requirements,
        "status": RunStatus.PENDING.value,
        "created_at": utc_now_iso(),
        "updated_at": utc_now_iso(),
        "artifacts": {},
        "metrics": {"token_usage": {}, "timings": {}, "attempts": {}},
        "validation_errors": [],
        "metadata": metadata or {},
    }
    _runs().insert_one(documento)
    logger.info("Ejecucion registrada: %s", run_id)
    return run_id


def save_artifact(run_id: str, layer: LayerName | str, payload: dict[str, Any]) -> None:
    """Guarda (o reemplaza) el artefacto validado de una capa."""
    nombre = layer.value if isinstance(layer, LayerName) else str(layer)
    _runs().update_one(
        {"run_id": run_id},
        {
            "$set": {
                f"artifacts.{nombre}": payload,
                f"artifacts_saved_at.{nombre}": utc_now_iso(),
                "updated_at": utc_now_iso(),
            }
        },
    )
    logger.info("Artefacto %s persistido para %s", nombre, run_id)


def append_event(run_id: str, event: dict[str, Any]) -> None:
    """Anade un evento a la bitacora inmutable."""
    _events().insert_one({"run_id": run_id, **event})


def update_run_status(run_id: str, status: RunStatus | str) -> None:
    """Actualiza el estado global de la ejecucion."""
    valor = status.value if isinstance(status, RunStatus) else str(status)
    _runs().update_one(
        {"run_id": run_id},
        {"$set": {"status": valor, "updated_at": utc_now_iso()}},
    )


def save_metrics(
    run_id: str,
    token_usage: dict[str, Any] | None = None,
    timings: dict[str, Any] | None = None,
    attempts: dict[str, int] | None = None,
    validation_errors: list[str] | None = None,
) -> None:
    """Consolida las metricas de la ejecucion."""
    cambios: dict[str, Any] = {"updated_at": utc_now_iso()}
    if token_usage is not None:
        cambios["metrics.token_usage"] = token_usage
    if timings is not None:
        cambios["metrics.timings"] = timings
    if attempts is not None:
        cambios["metrics.attempts"] = attempts
    if validation_errors is not None:
        cambios["validation_errors"] = validation_errors
    _runs().update_one({"run_id": run_id}, {"$set": cambios})


def set_metadata(run_id: str, clave: str, valor: Any) -> None:
    """Fija un dato de la metadata de la ejecucion (p. ej. la carpeta del proyecto)."""
    _runs().update_one(
        {"run_id": run_id},
        {"$set": {f"metadata.{clave}": valor, "updated_at": utc_now_iso()}},
    )


def set_revision_pendiente(run_id: str, pendiente: dict[str, Any] | None) -> None:
    """Fija (o limpia, con None) la revision que la ejecucion espera (ADR-019).

    Vive en el documento de la ejecucion y no solo en el checkpointer: la interfaz
    la consulta sin conocer el formato interno de LangGraph.
    """
    _runs().update_one(
        {"run_id": run_id},
        {"$set": {"revision_pendiente": pendiente, "updated_at": utc_now_iso()}},
    )


def append_revision(run_id: str, revision: dict[str, Any]) -> None:
    """Anade una revision resuelta al historial de la ejecucion."""
    _runs().update_one(
        {"run_id": run_id},
        {"$push": {"revisiones": revision}, "$set": {"updated_at": utc_now_iso()}},
    )


def append_mensaje_chat(
    run_id: str, layer: LayerName | str, mensaje: dict[str, Any]
) -> None:
    """Anade un mensaje al hilo del chat de refinamiento de una capa (C4).

    Los tokens del agente se suman a los de la ejecucion bajo `EDITOR`.
    """
    nombre = layer.value if isinstance(layer, LayerName) else str(layer)
    cambios: dict[str, Any] = {
        "$push": {f"conversaciones.{nombre}": mensaje},
        "$set": {"updated_at": utc_now_iso()},
    }
    tokens = mensaje.get("tokens") or {}
    if tokens:
        cambios["$inc"] = {
            f"metrics.token_usage.EDITOR.{k}": int(v) for k, v in tokens.items()
        }
    _runs().update_one({"run_id": run_id}, cambios)


def get_conversacion(run_id: str, layer: LayerName | str) -> list[dict[str, Any]]:
    nombre = layer.value if isinstance(layer, LayerName) else str(layer)
    documento = _runs().find_one(
        {"run_id": run_id}, {"_id": False, f"conversaciones.{nombre}": True}
    )
    return list(((documento or {}).get("conversaciones") or {}).get(nombre) or [])


def save_original_artifact(
    run_id: str, layer: LayerName | str, payload: dict[str, Any]
) -> None:
    """Conserva el artefacto que genero el pipeline antes de la primera edicion humana.

    Solo escribe si aun no existe: tras varias ediciones, el original sigue siendo el
    que produjo el motor, que es contra lo que se miden los cambios del revisor.
    """
    nombre = layer.value if isinstance(layer, LayerName) else str(layer)
    _runs().update_one(
        {"run_id": run_id, f"artefactos_originales.{nombre}": {"$exists": False}},
        {"$set": {f"artefactos_originales.{nombre}": payload}},
    )


def get_original_artifact(run_id: str, layer: LayerName | str) -> dict[str, Any] | None:
    """Artefacto generado antes de la primera edicion humana, si la hubo."""
    nombre = layer.value if isinstance(layer, LayerName) else str(layer)
    documento = _runs().find_one(
        {"run_id": run_id}, {"_id": False, f"artefactos_originales.{nombre}": True}
    )
    if documento is None:
        return None
    return (documento.get("artefactos_originales") or {}).get(nombre)


def get_artifacts(run_id: str) -> dict[str, Any]:
    """Todos los artefactos aprobados de una ejecucion, por capa."""
    documento = _runs().find_one({"run_id": run_id}, {"_id": False, "artifacts": True})
    return (documento or {}).get("artifacts") or {}


# --------------------------------------------------------------------------
# Lectura
# --------------------------------------------------------------------------


def get_run(run_id: str) -> dict[str, Any] | None:
    """Documento completo de una ejecucion, sin el `_id` interno de Mongo."""
    return _runs().find_one({"run_id": run_id}, {"_id": False})


def get_events(run_id: str, limit: int = 500) -> list[dict[str, Any]]:
    """Bitacora cronologica de una ejecucion."""
    cursor = (
        _events()
        .find({"run_id": run_id}, {"_id": False})
        .sort("timestamp", ASCENDING)
        .limit(limit)
    )
    return list(cursor)


def get_events_after(
    run_id: str, after_id: str | None = None, limit: int = 200
) -> list[dict[str, Any]]:
    """Eventos de una ejecucion posteriores a `after_id`, en orden de insercion.

    Es la consulta del stream SSE. Se ordena por `_id` y no por `timestamp`: el
    `ObjectId` crece con cada insercion y cada ejecucion tiene un unico escritor,
    de modo que el orden es exacto incluso entre eventos del mismo milisegundo. El
    `_id` se devuelve como `id` en texto: es el identificador del evento SSE y lo
    que el navegador reenvia en `Last-Event-ID` al reconectarse.

    Raises:
        ValueError: si `after_id` no es un identificador valido.
    """
    filtro: dict[str, Any] = {"run_id": run_id}
    if after_id:
        try:
            filtro["_id"] = {"$gt": ObjectId(after_id)}
        except InvalidId as exc:
            raise ValueError(f"Identificador de evento invalido: {after_id!r}") from exc

    cursor = _events().find(filtro).sort("_id", ASCENDING).limit(limit)
    eventos = []
    for documento in cursor:
        identificador = str(documento.pop("_id"))
        eventos.append({"id": identificador, **documento})
    return eventos


def get_run_summary(run_id: str) -> dict[str, Any] | None:
    """Ejecucion sin sus artefactos, que pesan: solo que capas tiene.

    Un artefacto de codigo trae el contenido de decenas de archivos; la interfaz
    necesita saber que existe, no descargarlo en cada consulta de estado.
    """
    documento = _runs().find_one({"run_id": run_id}, {"_id": False})
    if documento is None:
        return None
    artefactos = documento.pop("artifacts", None) or {}
    capas = list(artefactos.keys())
    # El dominio del CIM titula la ejecucion que no viene de un caso del corpus.
    documento["dominio"] = (artefactos.get("CIM") or {}).get("dominio") or None
    # Las propuestas del chat traen artefactos completos: se leen con `get_conversacion`.
    documento.pop("conversaciones", None)
    documento["capas"] = [c.value for c in LayerName.ordered() if c.value in capas]
    # Los originales pesan lo mismo que los artefactos: basta saber que capas edito
    # el revisor humano.
    editadas = list((documento.pop("artefactos_originales", None) or {}).keys())
    documento["capas_editadas"] = [
        c.value for c in LayerName.ordered() if c.value in editadas
    ]
    return documento


def get_artifact(run_id: str, layer: LayerName | str) -> dict[str, Any] | None:
    """Artefacto aprobado de una capa, o None si la ejecucion no lo tiene."""
    nombre = layer.value if isinstance(layer, LayerName) else str(layer)
    documento = _runs().find_one(
        {"run_id": run_id}, {"_id": False, f"artifacts.{nombre}": True}
    )
    if documento is None:
        return None
    return (documento.get("artifacts") or {}).get(nombre)


def list_runs(limit: int = 20) -> list[dict[str, Any]]:
    """Ejecuciones mas recientes, en forma resumida para la interfaz."""
    # Solo los subcampos que el historial muestra: el artefacto de codigo trae el
    # contenido de decenas de archivos, y del informe Docker basta el veredicto.
    proyeccion = {
        "_id": False,
        "run_id": True,
        "status": True,
        "created_at": True,
        "updated_at": True,
        "metadata.caso": True,
        "metadata.modelo": True,
        "metadata.origen": True,
        "metrics.token_usage": True,
        "metrics.attempts": True,
        "artifacts.DOCKER.veredicto": True,
        "artifacts.DOCKER.nivel_alcanzado": True,
        "artifacts.CIM.dominio": True,
    }
    cursor = _runs().find({}, proyeccion).sort("created_at", DESCENDING).limit(limit)
    return list(cursor)


def delete_run(run_id: str) -> None:
    """Elimina una ejecucion y su bitacora. Uso en pruebas y limpieza."""
    _runs().delete_one({"run_id": run_id})
    _events().delete_many({"run_id": run_id})
