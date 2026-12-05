"""Pruebas de humo del andamiaje."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from config.llm_factory import UnsupportedProviderError, get_llm
from config.settings import LLMProvider, get_settings
from schemas.state import (
    EventType,
    LayerName,
    RunStatus,
    attempts_for,
    bump_attempt,
    initial_state,
    make_event,
)
from services import state_repository


# --------------------------------------------------------------------------
# Configuracion
# --------------------------------------------------------------------------


def test_settings_defaults() -> None:
    settings = get_settings()
    assert settings.llm_provider is LLMProvider.DEEPSEEK
    assert settings.mongodb_db
    assert settings.max_self_healing_attempts >= 1


def test_settings_es_singleton() -> None:
    assert get_settings() is get_settings()


def test_uri_de_mongo_resuelve_credenciales() -> None:
    """Los marcadores de Atlas se sustituyen y la contrasena se URL-encodea."""
    from config.settings import Settings

    settings = Settings(
        mongodb_username="usuario",
        mongodb_password="p@ss:word/1",
        mongodb_uri="mongodb+srv://<db_username>:<db_password>@cluster.mongodb.net/",
    )
    uri = settings.resolved_mongodb_uri
    assert uri is not None
    assert "<db_password>" not in uri
    # Los caracteres reservados quedan escapados, no literales.
    assert "p%40ss%3Aword%2F1" in uri


# --------------------------------------------------------------------------
# Contrato de estado
# --------------------------------------------------------------------------


def test_estado_inicial_bien_formado() -> None:
    state = initial_state("Necesito un sistema de facturacion para mi tienda.")
    assert state["run_id"].startswith("run-")
    assert state["current_layer"] is LayerName.REQUISITOS
    assert state["status"] is RunStatus.PENDING
    assert state["is_valid"] is False
    assert state["validation_errors"] == []


def test_secuencia_de_capas() -> None:
    assert LayerName.CIM.next_layer() is LayerName.PIM
    assert LayerName.PIM.next_layer() is LayerName.ARQ
    # M1 (ADR-039): PATRONES marca el PIM antes del PSM.
    assert LayerName.ARQ.next_layer() is LayerName.PATRONES
    assert LayerName.PATRONES.next_layer() is LayerName.PSM
    assert LayerName.PSM.next_layer() is LayerName.CODE
    assert LayerName.DOCKER.next_layer() is None


def test_conteo_de_intentos_no_muta_el_estado() -> None:
    state = initial_state("requisitos")
    nuevo = bump_attempt(state, LayerName.CIM)
    assert nuevo["CIM"] == 1
    # El estado original permanece intacto: los nodos emiten copias.
    assert attempts_for(state, LayerName.CIM) == 0

    state["attempts"] = nuevo
    assert bump_attempt(state, LayerName.CIM)["CIM"] == 2


def test_evento_normalizado() -> None:
    evento = make_event(EventType.VALIDATION_FAILED, LayerName.CIM, attempt=2)
    # Se compara contra el valor de la enumeracion y no contra un literal:
    # traducir los valores de EventType no debe romper la suite.
    assert evento["type"] == EventType.VALIDATION_FAILED.value
    assert evento["layer"] == "CIM"
    assert evento["attempt"] == 2
    assert evento["timestamp"]


# --------------------------------------------------------------------------
# Factory de LLMs
# --------------------------------------------------------------------------


def test_factory_construye_el_motor_activo() -> None:
    """Construir el cliente no debe realizar ninguna llamada de red."""
    llm = get_llm()
    assert llm is not None


def test_factory_rechaza_proveedor_desconocido() -> None:
    with pytest.raises(UnsupportedProviderError):
        get_llm(provider="llama-local")


# --------------------------------------------------------------------------
# Capa expositiva
# --------------------------------------------------------------------------


def test_endpoint_health() -> None:
    from api.main import create_app

    with TestClient(create_app()) as client:
        respuesta = client.get("/health")
        assert respuesta.status_code == 200
        cuerpo = respuesta.json()
        assert cuerpo["status"] == "ok"
        assert cuerpo["llm"]["provider"] == "deepseek"


# --------------------------------------------------------------------------
# Persistencia (requiere MongoDB Atlas)
# --------------------------------------------------------------------------

requiere_mongo = pytest.mark.skipif(
    not state_repository.ping(),
    reason="Sin conexion a MongoDB Atlas: revisa .env y Network Access.",
)


@requiere_mongo
def test_ciclo_completo_de_persistencia() -> None:
    """Crear ejecucion, guardar artefacto y evento, leer y limpiar."""
    state = initial_state("Requisitos de prueba del andamiaje.")
    run_id = state["run_id"]

    try:
        state_repository.create_run(run_id, state["nl_requirements"])
        state_repository.save_artifact(run_id, LayerName.CIM, {"glosario": ["factura"]})
        state_repository.append_event(
            run_id, make_event(EventType.LAYER_COMPLETED, LayerName.CIM, attempt=1)
        )
        state_repository.update_run_status(run_id, RunStatus.COMPLETED)
        state_repository.save_metrics(
            run_id,
            token_usage={"CIM": {"input": 100, "output": 50}},
            timings={"CIM": 1.5},
            attempts={"CIM": 1},
        )

        documento = state_repository.get_run(run_id)
        assert documento is not None
        assert documento["status"] == RunStatus.COMPLETED.value
        assert documento["artifacts"]["CIM"] == {"glosario": ["factura"]}
        assert documento["metrics"]["timings"]["CIM"] == 1.5
        # El `_id` de Mongo no debe filtrarse hacia la API ni al frontend.
        assert "_id" not in documento

        eventos = state_repository.get_events(run_id)
        assert len(eventos) == 1
        assert eventos[0]["type"] == EventType.LAYER_COMPLETED.value
    finally:
        state_repository.delete_run(run_id)

    assert state_repository.get_run(run_id) is None
    assert state_repository.get_events(run_id) == []


@requiere_mongo
def test_indices_son_idempotentes() -> None:
    state_repository.ensure_indexes()
    state_repository.ensure_indexes()
