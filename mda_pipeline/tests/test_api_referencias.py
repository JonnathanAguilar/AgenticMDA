"""Pruebas HTTP de la pantalla de revision de referencias."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.ejecuciones import GestorEjecuciones
from api.main import create_app
from services import corpus_repository, referencias_repository, state_repository
from tests.fixtures.artefactos import cim_valido, code_valido, pim_valido, psm_valido

CASO = "facturacion_tienda"
VERSION = "v1"


@pytest.fixture
def cliente(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setattr(state_repository, "ensure_indexes", lambda: None)
    monkeypatch.setattr(corpus_repository, "ensure_indexes", lambda: None)
    monkeypatch.setattr(referencias_repository, "RAIZ", tmp_path / "referencias")
    monkeypatch.setattr(referencias_repository, "SINONIMOS", tmp_path / "sinonimos.json")
    with TestClient(create_app(lambda: GestorEjecuciones(1))) as cliente:
        yield cliente


def _guardar(cliente: TestClient, capa: str, artefacto: dict):
    return cliente.put(
        f"/referencias/{CASO}/{VERSION}/{capa}", json={"artefacto": artefacto}
    )


@pytest.fixture
def completa(cliente: TestClient):
    referencias_repository.guardar_requisitos(CASO, VERSION, "Tengo una tienda.")
    for capa, artefacto in (
        ("cim", cim_valido()), ("pim", pim_valido()),
        ("psm", psm_valido()), ("code", code_valido()),
    ):
        assert _guardar(cliente, capa, artefacto).status_code == 200
    return cliente


def test_sin_referencias_la_lista_esta_vacia(cliente: TestClient) -> None:
    assert cliente.get("/referencias").json() == {"referencias": []}
    assert cliente.get(f"/referencias/{CASO}/{VERSION}").status_code == 404


def test_la_cadena_completa_queda_en_borrador(completa: TestClient) -> None:
    detalle = completa.get(f"/referencias/{CASO}/{VERSION}").json()

    assert detalle["estado"] == "borrador"
    assert all(v["valida"] for v in detalle["validacion"].values())
    assert detalle["capas"]["PSM"]["tablas"][0]["nombre"] == "invoices"
    assert completa.get("/referencias").json()["referencias"][0]["capas_validas"] == [
        "CIM", "PIM", "PSM", "CODE"
    ]


def test_guardar_una_capa_invalida_devuelve_el_rechazo_del_micro_qa(completa: TestClient) -> None:
    psm = copy.deepcopy(psm_valido())
    psm["rutas"][2]["campos_derivados"] = []

    respuesta = _guardar(completa, "psm", psm)

    assert respuesta.status_code == 422
    assert "invoice_count" in respuesta.json()["detail"]
    # No se escribio: la referencia sigue siendo la valida.
    assert completa.get(f"/referencias/{CASO}/{VERSION}").json()["capas"]["PSM"]["rutas"][2][
        "campos_derivados"
    ]


def test_la_anotacion_de_la_historia_se_conserva(completa: TestClient) -> None:
    cim = cim_valido()
    cim["historias_usuario"][0]["_clave_objeto"] = "invoice"

    detalle = _guardar(completa, "cim", cim).json()

    assert detalle["capas"]["CIM"]["historias_usuario"][0]["_clave_objeto"] == "invoice"


def test_sin_la_capa_anterior_el_conflicto_lo_explica(cliente: TestClient) -> None:
    respuesta = _guardar(cliente, "pim", pim_valido())

    assert respuesta.status_code == 409
    assert "CIM" in respuesta.json()["detail"]


def test_una_capa_desconocida_se_rechaza(completa: TestClient) -> None:
    assert _guardar(completa, "docker", {}).status_code == 400


def test_congelar_y_volver_a_borrador_al_editar(completa: TestClient) -> None:
    congelada = completa.post(
        f"/referencias/{CASO}/{VERSION}/congelar",
        json={"redactor": "claude-haiku-4-5-20251001", "corpus": {"caso": CASO, "version": 1}},
    ).json()

    assert congelada["estado"] == "congelada"
    assert congelada["manifiesto"]["redactor"] == "claude-haiku-4-5-20251001"
    assert len(congelada["manifiesto"]["archivos"]) == 5

    cim = cim_valido()
    cim["historias_usuario"][1]["_clave_objeto"] = "invoice"
    tras_editar = _guardar(completa, "cim", cim).json()

    assert tras_editar["estado"] == "borrador"


def test_no_se_congela_una_referencia_incompleta(cliente: TestClient) -> None:
    _guardar(cliente, "cim", cim_valido())

    respuesta = cliente.post(f"/referencias/{CASO}/{VERSION}/congelar", json={})

    assert respuesta.status_code == 409
    assert "PIM" in respuesta.json()["detail"]


def test_los_sinonimos_se_guardan_y_se_validan(completa: TestClient) -> None:
    ruta = f"/referencias/{CASO}/{VERSION}/sinonimos"

    bueno = completa.put(ruta, json={"alias": {"comprobante": "invoice"}})
    malo = completa.put(ruta, json={"alias": {"factura": "fantasma"}})

    assert bueno.status_code == 200
    assert bueno.json()["sinonimos"] == {"comprobante": "invoice"}
    assert malo.status_code == 422
    assert "fantasma" in malo.json()["detail"]
    assert completa.get(f"/referencias/{CASO}/{VERSION}").json()["sinonimos"] == {
        "comprobante": "invoice"
    }
