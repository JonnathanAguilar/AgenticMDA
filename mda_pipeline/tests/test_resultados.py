"""Resultados consolidados: trazabilidad agregada de una corrida y `GET /resultados`."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scripts import consolidar_resultados as consolidar


def _escribir(carpeta: Path, nombre: str, contenido: dict) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / nombre).write_text(json.dumps(contenido), encoding="utf-8")


@pytest.fixture
def corrida(tmp_path: Path) -> Path:
    _escribir(tmp_path, "cim.json", {
        "historias_usuario": [{"identificador": "HU-01"}, {"identificador": "HU-02"}, {"identificador": "HU-03"}],
        "requisitos_funcionales": [
            {"identificador": "RF-01", "historias": ["HU-01"]},
            {"identificador": "RF-02", "historias": ["HU-02"]},
            # Una de sus dos historias no tiene operacion: el requisito no llega entero.
            {"identificador": "RF-03", "historias": ["HU-01", "HU-03"]},
            {"identificador": "RF-04", "historias": []},
        ],
    })
    _escribir(tmp_path, "pim.json", {"operaciones": [
        {"identificador": "OP-01", "origen_cim": "HU-01"},
        {"identificador": "OP-02", "origen_cim": "HU-02", "otras_historias": []},
    ]})
    _escribir(tmp_path, "code.json", {"cuerpos": [
        {"operacion": "OP-01", "origen": "ocl"}, {"operacion": "OP-02", "origen": "llm"},
    ]})
    _escribir(tmp_path, "docker_report.json", {
        "sondas": [
            {"origen_pim": "OP-01", "clasificacion": "conforme"},
            {"origen_pim": "OP-02", "clasificacion": "error_5xx"},
        ],
        "aceptacion": {
            "congelados": {"sha256": "x"},
            "criterios": [{"estado": "cumple"}, {"estado": "no_cumple"}, {"estado": "no_verificable"}],
        },
    })
    return tmp_path


def test_cada_requisito_avanza_hasta_el_eslabon_donde_se_corta_su_cadena(corrida: Path) -> None:
    traza = consolidar.trazabilidad(corrida)
    assert traza["requisitos"] == 4
    assert traza["con_historia"] == 3  # RF-04 no cita historias
    assert traza["con_operacion"] == 2  # RF-03: HU-03 sin operacion
    assert traza["con_ruta"] == 2
    assert traza["conformes"] == 1  # RF-02: su ruta da 5xx
    assert traza["cuerpos"] == {"plantilla": 0, "ocl": 1, "llm": 1}
    # Con criterios congelados, el total son todos los del caso.
    assert traza["criterios"] == {"cumplidos": 1, "total": 3}


def test_sin_informe_docker_la_cadena_llega_hasta_la_operacion(corrida: Path) -> None:
    (corrida / "docker_report.json").unlink()
    traza = consolidar.trazabilidad(corrida)
    assert (traza["con_operacion"], traza["con_ruta"], traza["conformes"]) == (2, 0, 0)
    assert traza["con_docker"] is False and traza["criterios"] is None


def test_sin_cim_o_pim_no_hay_trazabilidad(tmp_path: Path) -> None:
    assert consolidar.trazabilidad(tmp_path) is None


def test_la_api_sirve_el_consolidado_o_explica_como_generarlo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from api import routes
    from api.ejecuciones import GestorEjecuciones
    from api.main import create_app

    cliente = TestClient(create_app(lambda: GestorEjecuciones(1, ejecutor=lambda *a, **k: None)))
    monkeypatch.setattr(routes, "RESULTADOS_CONSOLIDADOS", tmp_path / "resultados.json")
    respuesta = cliente.get("/resultados")
    assert respuesta.status_code == 404 and "consolidar_resultados" in respuesta.json()["detail"]

    (tmp_path / "resultados.json").write_text(json.dumps({"generado": "hoy", "regresion": {}, "oe3": {}}), encoding="utf-8")
    assert cliente.get("/resultados").json()["generado"] == "hoy"
