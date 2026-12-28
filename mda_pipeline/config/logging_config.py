"""Configuracion de logging trazable por ejecucion, capa e intento."""

from __future__ import annotations

import logging
import sys

from config.settings import get_settings

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | run=%(run_id)s layer=%(layer)s attempt=%(attempt)s | %(message)s"

# Valores usados cuando se registra algo fuera del contexto de una ejecucion
_DEFAULTS = {"run_id": "-", "layer": "-", "attempt": "-"}


class _ContextFilter(logging.Filter):
    """Rellena los campos de contexto ausentes para no romper el formato."""

    def filter(self, record: logging.LogRecord) -> bool:
        for key, value in _DEFAULTS.items():
            if not hasattr(record, key):
                setattr(record, key, value)
        return True


def setup_logging(level: str | None = None) -> None:
    """Instala el handler raiz. Idempotente: se puede llamar varias veces."""
    settings = get_settings()
    resolved = (level or settings.log_level).upper()

    root = logging.getLogger()
    root.setLevel(resolved)

    # Reinstalar en cada llamada evita handlers duplicados cuando uvicorn recarga el modulo en modo --reload.
    for handler in list(root.handlers):
        root.removeHandler(handler)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler.addFilter(_ContextFilter())
    root.addHandler(handler)

    # Silenciar el ruido de librerias de red que no aporta a la trazabilidad.
    logging.getLogger("pymongo").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Logger estandar del proyecto."""
    return logging.getLogger(name)


def layer_context(
    run_id: str | None = None,
    layer: str | None = None,
    attempt: int | None = None,
) -> dict[str, object]:
    """Construye el `extra` de contexto para las llamadas de logging.

    Uso: `logger.info("mensaje", extra=layer_context(run_id, "CIM", 2))`.
    """
    return {
        "run_id": run_id or _DEFAULTS["run_id"],
        "layer": layer or _DEFAULTS["layer"],
        "attempt": attempt if attempt is not None else _DEFAULTS["attempt"],
    }
