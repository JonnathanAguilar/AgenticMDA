"""Decide que hacer despues del Micro-QA: avanzar, reparar o abortar.

Es una funcion pura sobre el estado, sin red ni IA, para probarla facilmente.
"""

from __future__ import annotations

from typing import Literal

from config.logging_config import get_logger, layer_context
from config.settings import get_settings
from schemas.state import LayerName, MDAPipelineState, attempts_for

logger = get_logger(__name__)

AVANZAR = "avanzar"
REPARAR = "reparar"
ABORTAR = "abortar"

Decision = Literal["avanzar", "reparar", "abortar"]


def route_after_qa(state: MDAPipelineState) -> Decision:
    """Devuelve `avanzar` si la capa es valida, `reparar` si quedan intentos y `abortar` si se agotaron."""
    capa = state.get("current_layer", LayerName.CIM)
    # Solo cuentan los intentos posteriores a la ultima regeneracion pedida por el
    # revisor humano (ADR-019): la cota mide la capacidad del motor para repararse.
    intentos = attempts_for(state, capa) - (state.get("intentos_base") or {}).get(
        capa.value, 0
    )
    cota = get_settings().max_self_healing_attempts
    contexto = layer_context(state.get("run_id"), capa.value, intentos)

    if state.get("is_valid"):
        logger.info("Router: capa %s aprobada, avanzar", capa.value, extra=contexto)
        return AVANZAR

    if intentos < cota:
        logger.info(
            "Router: capa %s rechazada, reparar (intento %d de %d)",
            capa.value,
            intentos,
            cota,
            extra=contexto,
        )
        return REPARAR

    logger.error(
        "Router: capa %s agoto la cota de %d intentos, abortar",
        capa.value,
        cota,
        extra=contexto,
    )
    return ABORTAR
