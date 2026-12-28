"""Punto de entrada del servidor FastAPI del pipeline Agentic MDA."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import ExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.ejecuciones import GestorEjecuciones
from api.routes import router
from config.logging_config import get_logger, setup_logging
from config.settings import get_settings
from services import corpus_repository, prompts_repository, state_repository

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Arranque y apagado ordenado del servicio."""
    setup_logging()
    settings = get_settings()
    logger.info(
        "Iniciando %s v%s (LLM: %s/%s)",
        settings.app_name,
        settings.app_version,
        settings.llm_provider.value,
        settings.llm_model,
    )
    try:
        state_repository.ensure_indexes()
        corpus_repository.ensure_indexes()
        prompts_repository.ensure_indexes()
        # Verificar que los indices de MongoDB esten correctos y loggear un warning si no lo estan
    except Exception as exc:  # noqa: BLE001
        logger.warning("No se pudieron verificar los indices de MongoDB: %s", exc)

    recursos = ExitStack()
    fabrica = app.state.fabrica_gestor
    if fabrica:
        app.state.gestor = fabrica()
    else:
        app.state.gestor = GestorEjecuciones(
            settings.max_concurrent_runs, checkpointer=_checkpointer(recursos)
        )
    try:
        yield
    finally:
        logger.info("Deteniendo %s", settings.app_name)
        app.state.gestor.cerrar()
        recursos.close()


def _checkpointer(recursos: ExitStack):
    """Checkpointer de Atlas para la revision humana."""
    from graph.checkpointer import mongo_checkpointer

    try:
        return recursos.enter_context(mongo_checkpointer())
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Sin checkpointer: la revision humana no estara disponible: %s", exc
        )
        return None


def create_app(
    fabrica_gestor: Callable[[], GestorEjecuciones] | None = None,
) -> FastAPI:
    """Construye la aplicacion. Factory explicita para facilitar los tests."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "AgenticMDA: Pipeline multi-agente basado en Arquitectura Dirigida por Modelos"
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.fabrica_gestor = fabrica_gestor
    app.include_router(router)
    return app


app = create_app()
