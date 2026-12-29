"""Pruebas del modelo por capa en produccion (ADR-023, fase R1-F9a), sin red."""

from __future__ import annotations

import pytest

from config.settings import get_settings
from schemas.state import LayerName
from services import modelos_por_capa


def test_la_asignacion_combina_la_configurada_con_la_pedida(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "modelos_por_capa", {"ARQ": "deepseek-v4-pro", "CIM": "gpt-6-luna"})
    asignada = modelos_por_capa.asignacion({"cim": "deepseek-flash"})
    assert asignada == {"ARQ": "deepseek-v4-pro", "CIM": "deepseek-flash"}


def test_una_capa_o_un_modelo_desconocido_se_rechaza() -> None:
    with pytest.raises(modelos_por_capa.AsignacionInvalida, match="capa 'UML'"):
        modelos_por_capa.asignacion({"UML": "deepseek-flash"})
    with pytest.raises(modelos_por_capa.AsignacionInvalida, match="modelo 'gpt-99'"):
        modelos_por_capa.asignacion({"ARQ": "gpt-99"})


def test_sin_asignacion_no_hay_motores_por_capa(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "modelos_por_capa", {})
    assert modelos_por_capa.asignacion(None) == {}


def test_los_motores_se_construyen_por_capa(monkeypatch: pytest.MonkeyPatch) -> None:
    construidos = []
    from benchmarks import modelos

    monkeypatch.setattr(modelos.Modelo, "construir", lambda self: construidos.append(self.nombre) or self.nombre)
    motores = modelos_por_capa.motores({"ARQ": "deepseek-v4-pro", "CODE": "deepseek-flash"})
    assert motores == {LayerName.ARQ: "deepseek-v4-pro", LayerName.CODE: "deepseek-flash"}


def test_el_catalogo_para_la_interfaz_trae_tarifas_y_capas() -> None:
    catalogo = modelos_por_capa.catalogo_para_la_interfaz()
    nombres = {m["nombre"]: m for m in catalogo["modelos"]}
    assert nombres["deepseek-flash"]["entrada_usd_millon"] == 0.15
    assert "PATRONES" in catalogo["capas"] and "REQUISITOS" in catalogo["capas"]


def test_post_runs_aplica_la_asignacion_y_la_registra(monkeypatch: pytest.MonkeyPatch) -> None:
    """La ejecucion recibe un motor por capa y la metadata dice cual (ADR-023)."""
    from api.ejecuciones import GestorEjecuciones
    from api.main import create_app
    from benchmarks import modelos
    from fastapi.testclient import TestClient
    from tests.test_api import RepositorioEnMemoria
    from services import state_repository

    repositorio = RepositorioEnMemoria()
    for nombre in (
        "create_run", "update_run_status", "append_event", "get_run_summary", "list_runs",
        "set_revision_pendiente",
    ):
        monkeypatch.setattr(state_repository, nombre, getattr(repositorio, nombre))
    monkeypatch.setattr(state_repository, "ensure_indexes", lambda: None)
    monkeypatch.setattr(state_repository, "ping", lambda: True)
    monkeypatch.setattr(modelos.Modelo, "construir", lambda self: f"motor:{self.nombre}")
    monkeypatch.setattr(get_settings(), "modelos_por_capa", {})
    from agents.prompts import juego_generico
    from services import prompts_repository

    monkeypatch.setattr(prompts_repository, "resolver_juego", lambda *a, **k: juego_generico())

    recibidos: dict = {}

    def ejecutor(requisitos: str, **argumentos):
        recibidos.update(argumentos)
        return {}

    app = create_app(lambda: GestorEjecuciones(1, ejecutor=ejecutor))
    with TestClient(app) as cliente:
        respuesta = cliente.post(
            "/runs", json={"requisitos": "vendo abarrotes", "modelos": {"ARQ": "deepseek-v4-pro"}}
        )
        assert respuesta.status_code == 202, respuesta.text
        run_id = respuesta.json()["run_id"]
        mala = cliente.post("/runs", json={"requisitos": "x", "modelos": {"ARQ": "gpt-99"}})
        assert mala.status_code == 422

    assert recibidos["llms"] == {LayerName.ARQ: "motor:deepseek-v4-pro"}
    assert repositorio.runs[run_id]["metadata"]["modelos_por_capa"] == {"ARQ": "deepseek-v4-pro"}
