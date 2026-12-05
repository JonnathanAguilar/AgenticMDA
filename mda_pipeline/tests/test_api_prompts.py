"""Pruebas de los endpoints de prompts y de la eleccion de version al ejecutar (ADR-018)."""

from __future__ import annotations

import functools
from typing import Any

import pytest
from fastapi.testclient import TestClient

from config.settings import get_settings
from graph.pipeline import run_pipeline
from tests.dobles import LLMPorCapa
from tests.test_api import (  # noqa: F401  (fixtures)
    RepositorioEnMemoria,
    _cliente,
    _ejecutor,
    _esperar_fin,
    _reiniciar_sse,
    _respuestas,
    repo,
)


@pytest.fixture
def cliente(repo: RepositorioEnMemoria):
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        yield cliente


def _abrir_y_editar(cliente: TestClient, agente: str, **cambios: str) -> dict[str, Any]:
    borrador = cliente.post(f"/prompts/{agente}/borrador", json={}).json()
    respuesta = cliente.put(
        f"/prompts/{agente}/borrador",
        json={"piezas": {**borrador["piezas"], **cambios}, "hash_base": borrador["hash"]},
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


# --------------------------------------------------------------------------
# Consulta
# --------------------------------------------------------------------------


def test_lista_los_agentes_con_su_catalogo(cliente: TestClient) -> None:
    agentes = cliente.get("/prompts").json()["agentes"]

    assert [a["agente"] for a in agentes] == [
        "REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "CODE", "DOCKER", "EDITOR"
    ]
    assert all(a["version_activa"] == 1 and a["borrador"] is None for a in agentes)
    # El PSM ya no tiene prompts: se deriva del PIM sin LLM (ADR-029).
    user_pim = next(p for p in agentes[2]["piezas"] if p["nombre"] == "user")
    assert user_pim["obligatorias"] == ["cim"]


def test_obtener_la_activa_una_version_o_el_borrador(cliente: TestClient) -> None:
    assert cliente.get("/prompts/pim").json()["version"] == 1
    assert cliente.get("/prompts/PIM?version=1").json()["activa"] is True
    assert cliente.get("/prompts/PIM?version=borrador").status_code == 404
    assert cliente.get("/prompts/PIM?version=dos").status_code == 422
    assert cliente.get("/prompts/PSM").status_code == 404


# --------------------------------------------------------------------------
# Ciclo borrador -> publicada
# --------------------------------------------------------------------------


def test_ciclo_completo_editar_publicar_y_reactivar(cliente: TestClient) -> None:
    editado = _abrir_y_editar(cliente, "CIM", system="Rol nuevo")
    assert editado["estado"] == "borrador" and editado["version"] == 2

    assert cliente.post("/prompts/CIM/publicar", json={"nota": ""}).status_code == 422
    publicada = cliente.post("/prompts/CIM/publicar", json={"nota": "Rol mas corto"}).json()
    assert publicada["version"] == 2 and publicada["activa"]

    historial = cliente.get("/prompts/CIM/versiones").json()
    assert [v["version"] for v in historial["versiones"]] == [2, 1]
    assert "piezas" not in historial["versiones"][0]

    assert cliente.post("/prompts/CIM/activar", json={"version": 1}).json()["version"] == 1
    assert [a["version"] for a in cliente.get("/prompts/CIM/versiones").json()["activaciones"]] == [1, 2, 1]


def test_los_conflictos_responden_409(cliente: TestClient) -> None:
    borrador = cliente.post("/prompts/PIM/borrador", json={}).json()
    assert cliente.post("/prompts/PIM/borrador", json={}).status_code == 409
    assert cliente.post("/prompts/PIM/publicar", json={"nota": "igual"}).status_code == 409

    piezas = {**borrador["piezas"], "system": "A"}
    cliente.put("/prompts/PIM/borrador", json={"piezas": piezas, "hash_base": borrador["hash"]})
    viejo = cliente.put(
        "/prompts/PIM/borrador", json={"piezas": piezas, "hash_base": borrador["hash"]}
    )
    assert viejo.status_code == 409


def test_un_borrador_invalido_responde_422_con_la_pieza(cliente: TestClient) -> None:
    borrador = cliente.post("/prompts/PIM/borrador", json={}).json()
    respuesta = cliente.put(
        "/prompts/PIM/borrador",
        json={"piezas": {**borrador["piezas"], "user": "sin la entrada"}, "hash_base": borrador["hash"]},
    )
    assert respuesta.status_code == 422
    assert "user" in respuesta.json()["detail"]


def test_descartar_el_borrador(cliente: TestClient) -> None:
    cliente.post("/prompts/CODE/borrador", json={})
    assert cliente.delete("/prompts/CODE/borrador").status_code == 204
    assert cliente.delete("/prompts/CODE/borrador").status_code == 404


# --------------------------------------------------------------------------
# Vista previa
# --------------------------------------------------------------------------


def test_la_vista_previa_usa_la_referencia_del_caso(cliente: TestClient) -> None:
    piezas = cliente.get("/prompts/PIM").json()["piezas"]
    vista = cliente.post(
        "/prompts/PIM/vista-previa", json={"piezas": piezas, "caso": "facturacion_tienda"}
    ).json()

    assert vista["errores"] == {}
    assert '"glosario"' in vista["user"]
    assert vista["tokens_user"] > vista["tokens_system"] > 0


def test_la_vista_previa_reporta_errores_sin_guardar(cliente: TestClient) -> None:
    piezas = {**cliente.get("/prompts/CIM").json()["piezas"], "user": "{{ requisito }}"}
    vista = cliente.post(
        "/prompts/CIM/vista-previa", json={"piezas": piezas, "caso": "facturacion_tienda"}
    ).json()

    assert vista["user"] is None
    assert "requisito" in vista["errores"]["user"]
    assert cliente.get("/prompts").json()["agentes"][0]["borrador"] is None


def test_la_vista_previa_sin_referencia_responde_422(cliente: TestClient) -> None:
    piezas = cliente.get("/prompts/PIM").json()["piezas"]
    respuesta = cliente.post(
        "/prompts/PIM/vista-previa", json={"piezas": piezas, "caso": "caso_inexistente"}
    )
    assert respuesta.status_code == 422


# --------------------------------------------------------------------------
# Eleccion de version al ejecutar
# --------------------------------------------------------------------------


def test_la_ejecucion_registra_las_versiones_de_prompts(
    cliente: TestClient, repo: RepositorioEnMemoria
) -> None:
    run_id = cliente.post("/runs", json={"requisitos": "requisitos de prueba"}).json()["run_id"]
    _esperar_fin(cliente)

    prompts = repo.runs[run_id]["metadata"]["prompts"]
    assert set(prompts) == {"REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "CODE", "DOCKER", "EDITOR"}
    assert prompts["CIM"]["estado"] == "publicada" and "piezas" not in prompts["CIM"]
    fila = next(r for r in cliente.get("/runs").json()["runs"] if r["run_id"] == run_id)
    assert fila["prompts"] == {
        "REQUISITOS": "v1", "CIM": "v1", "PIM": "v1", "ARQ": "v1", "PATRONES": "v1", "CODE": "v1", "DOCKER": "v1",
        "EDITOR": "v1",
    }


def test_una_version_inexistente_rechaza_la_ejecucion(
    cliente: TestClient, repo: RepositorioEnMemoria
) -> None:
    respuesta = cliente.post("/runs", json={"requisitos": "r", "prompts": {"CIM": 7}})
    assert respuesta.status_code == 422
    assert repo.runs == {}


def test_ejecutar_con_un_borrador_lo_usa_y_lo_marca(
    repo: RepositorioEnMemoria, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Sin `registro` fijo: el pipeline construye las capas con los prompts pedidos.
    monkeypatch.setattr(get_settings(), "enable_macro_qa", False)
    motor = LLMPorCapa(_respuestas())
    with _cliente(functools.partial(run_pipeline, llm=motor)) as cliente:
        _abrir_y_editar(cliente, "CIM", system="Rol del borrador")
        run_id = cliente.post(
            "/runs", json={"requisitos": "requisitos de prueba", "prompts": {"CIM": "borrador"}}
        ).json()["run_id"]
        _esperar_fin(cliente)

    assert motor.invocaciones_de("CIMArtifact")[0][0].content == "Rol del borrador"
    registrado = repo.runs[run_id]["metadata"]["prompts"]["CIM"]
    assert registrado["estado"] == "borrador"
    # Un borrador puede seguir cambiando: la ejecucion guarda su copia.
    assert registrado["piezas"]["system"] == "Rol del borrador"
