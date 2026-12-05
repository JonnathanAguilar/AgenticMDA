"""Pruebas de la API de revision humana (ADR-019), sin red."""

from __future__ import annotations

import functools
import time
from typing import Any

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from api.ejecuciones import GestorEjecuciones
from api.main import create_app
from graph.pipeline import build_layer_registry, reanudar_pipeline, run_pipeline
from schemas.state import RunStatus
from tests.dobles import LLMPorCapa
from tests.test_api import RepositorioEnMemoria, _respuestas, repo  # noqa: F401
from tests.test_cim_schema import cim_valido


def _cliente(checkpointer: Any | None = None) -> TestClient:
    motor = LLMPorCapa(_respuestas())
    registro = build_layer_registry(macro_qa=False)
    app = create_app(
        lambda: GestorEjecuciones(
            1,
            ejecutor=functools.partial(run_pipeline, llm=motor, registro=registro),
            reanudador=functools.partial(reanudar_pipeline, llm=motor, registro=registro),
            checkpointer=checkpointer,
        )
    )
    return TestClient(app)


def _esperar(cliente: TestClient, run_id: str, estado: str, tope_s: float = 10) -> dict[str, Any]:
    limite = time.monotonic() + tope_s
    while time.monotonic() < limite:
        resumen = cliente.get(f"/runs/{run_id}").json()
        if resumen["status"] == estado and not resumen["activa"]:
            return resumen
        time.sleep(0.01)
    raise AssertionError(
        f"la ejecucion no llego a '{estado}' a tiempo: quedo en '{resumen['status']}' "
        f"(activa={resumen['activa']}, capa={resumen.get('capa_actual') or resumen.get('current_layer')})"
    )


def _lanzar(cliente: TestClient) -> str:
    respuesta = cliente.post("/runs", json={"requisitos": "requisitos", "revision_humana": True})
    assert respuesta.status_code == 202, respuesta.text
    return respuesta.json()["run_id"]


def _hasta_el_cim(cliente: TestClient, run_id: str) -> None:
    """Aprueba la lista de requisitos (primer paso del CIM) y espera la revision del CIM."""
    _esperar(cliente, run_id, RunStatus.WAITING_REVIEW.value)
    respuesta = cliente.post(f"/runs/{run_id}/revision", json={"decision": "aprobar"})
    assert respuesta.status_code == 202, respuesta.text
    resumen = _esperar(cliente, run_id, RunStatus.WAITING_REVIEW.value)
    assert resumen["revision_pendiente"]["capa"] == "CIM"


def test_sin_checkpointer_la_revision_se_rechaza(repo: RepositorioEnMemoria) -> None:
    with _cliente(checkpointer=None) as cliente:
        respuesta = cliente.post("/runs", json={"requisitos": "r", "revision_humana": True})
    assert respuesta.status_code == 503
    assert not repo.runs, "no debe quedar rastro de una ejecucion rechazada"


def test_el_ciclo_completo_por_http(repo: RepositorioEnMemoria) -> None:
    with _cliente(InMemorySaver()) as cliente:
        run_id = _lanzar(cliente)
        assert repo.runs[run_id]["metadata"]["modo_revision"] == "humana"

        capas = []
        while True:
            resumen = cliente.get(f"/runs/{run_id}").json()
            if resumen["status"] == RunStatus.COMPLETED.value and not resumen["activa"]:
                break
            if resumen["status"] != RunStatus.WAITING_REVIEW.value or resumen["activa"]:
                time.sleep(0.01)
                continue
            revision = cliente.get(f"/runs/{run_id}/revision").json()
            capas.append(revision["pendiente"]["capa"])
            assert revision["artefacto"] is not None
            respuesta = cliente.post(f"/runs/{run_id}/revision", json={"decision": "aprobar"})
            assert respuesta.status_code == 202, respuesta.text

    assert capas == ["REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "PSM", "CODE"]
    assert len(repo.runs[run_id]["revisiones"]) == 7
    # Una revision resuelta mide cuanto tardo el revisor.
    assert repo.runs[run_id]["revisiones"][0]["segundos"] is not None


def test_una_edicion_invalida_responde_422_y_sigue_esperando(repo: RepositorioEnMemoria) -> None:
    with _cliente(InMemorySaver()) as cliente:
        run_id = _lanzar(cliente)
        _hasta_el_cim(cliente, run_id)

        cim = cim_valido()
        cim["historias_usuario"][0]["actor"] = "warehouse_keeper"
        respuesta = cliente.post(
            f"/runs/{run_id}/revision", json={"decision": "editar", "artefacto": cim}
        )
        assert respuesta.status_code == 422
        assert "warehouse_keeper" in respuesta.json()["detail"]["errores"]

        resumen = cliente.get(f"/runs/{run_id}").json()
        assert resumen["status"] == RunStatus.WAITING_REVIEW.value
        assert resumen["revision_pendiente"]["capa"] == "CIM"
        cliente.post(f"/runs/{run_id}/cancel")


def test_una_edicion_valida_se_aplica_y_avanza(repo: RepositorioEnMemoria) -> None:
    with _cliente(InMemorySaver()) as cliente:
        run_id = _lanzar(cliente)
        _hasta_el_cim(cliente, run_id)

        cim = cim_valido()
        cim["resumen"] = "Resumen corregido por el revisor humano del negocio."
        respuesta = cliente.post(
            f"/runs/{run_id}/revision", json={"decision": "editar", "artefacto": cim}
        )
        assert respuesta.status_code == 202, respuesta.text
        resumen = _esperar(cliente, run_id, RunStatus.WAITING_REVIEW.value)
        # Ya espera la revision del PIM: la del CIM quedo resuelta con la edicion.
        assert resumen["revision_pendiente"]["capa"] == "PIM"
        assert resumen["capas_editadas"] == ["CIM"]
        assert cliente.get(f"/runs/{run_id}/artifacts/CIM").json()["resumen"] == cim["resumen"]
        original = cliente.get(f"/runs/{run_id}/artifacts/CIM/original").json()
        assert original["resumen"] == cim_valido()["resumen"]
        cliente.post(f"/runs/{run_id}/cancel")


def test_regenerar_sin_comentario_se_rechaza(repo: RepositorioEnMemoria) -> None:
    with _cliente(InMemorySaver()) as cliente:
        run_id = _lanzar(cliente)
        _esperar(cliente, run_id, RunStatus.WAITING_REVIEW.value)
        respuesta = cliente.post(f"/runs/{run_id}/revision", json={"decision": "regenerar"})
        assert respuesta.status_code == 422
        cliente.post(f"/runs/{run_id}/cancel")


def test_regenerar_con_una_edicion_incoherente_se_acepta(repo: RepositorioEnMemoria) -> None:
    """Como punto de partida no se exige el Micro-QA: lo validado será lo regenerado."""
    with _cliente(InMemorySaver()) as cliente:
        run_id = _lanzar(cliente)
        _hasta_el_cim(cliente, run_id)

        cim = cim_valido()
        cim["actores"] = cim["actores"][:1]  # deja historias sin actor
        respuesta = cliente.post(
            f"/runs/{run_id}/revision",
            json={"decision": "regenerar", "artefacto": cim, "comentario": "solo yo atiendo"},
        )
        assert respuesta.status_code == 202, respuesta.text
        _esperar(cliente, run_id, RunStatus.WAITING_REVIEW.value)
        assert repo.runs[run_id]["revisiones"][1]["partio_de_edicion"] is True
        cliente.post(f"/runs/{run_id}/cancel")


def test_decidir_sin_revision_pendiente_es_conflicto(repo: RepositorioEnMemoria) -> None:
    with _cliente(InMemorySaver()) as cliente:
        respuesta = cliente.post("/runs", json={"requisitos": "r"})
        run_id = respuesta.json()["run_id"]
        _esperar(cliente, run_id, RunStatus.COMPLETED.value)
        respuesta = cliente.post(f"/runs/{run_id}/revision", json={"decision": "aprobar"})
    assert respuesta.status_code == 409


def test_validar_no_reanuda(repo: RepositorioEnMemoria) -> None:
    with _cliente(InMemorySaver()) as cliente:
        run_id = _lanzar(cliente)
        _esperar(cliente, run_id, RunStatus.WAITING_REVIEW.value)

        valida = cliente.post(f"/runs/{run_id}/validar/CIM", json={"artefacto": cim_valido()})
        assert valida.json() == {"valido": True, "errores": None, "cambios": []}

        cim = cim_valido()
        cim["actores"] = []
        invalida = cliente.post(f"/runs/{run_id}/validar/CIM", json={"artefacto": cim}).json()
        assert invalida["valido"] is False and invalida["errores"]

        assert cliente.get(f"/runs/{run_id}").json()["status"] == RunStatus.WAITING_REVIEW.value
        cliente.post(f"/runs/{run_id}/cancel")


def test_cancelar_una_ejecucion_en_espera(repo: RepositorioEnMemoria) -> None:
    with _cliente(InMemorySaver()) as cliente:
        run_id = _lanzar(cliente)
        _esperar(cliente, run_id, RunStatus.WAITING_REVIEW.value)

        respuesta = cliente.post(f"/runs/{run_id}/cancel")
        assert respuesta.status_code == 202

        resumen = cliente.get(f"/runs/{run_id}").json()
    assert resumen["status"] == RunStatus.CANCELLED.value
    assert resumen["revision_pendiente"] is None
    assert repo.tipos(run_id)[-1] == "ejecucion_cancelada"
