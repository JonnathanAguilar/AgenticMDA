"""Macro-QA de extremo a extremo contra Docker real."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agents.qa_agent import ejecutar_macro_qa
from schemas.layers.docker import DockerReport, Veredicto
from services.docker_service import limpiar_huerfanos, recursos_etiquetados
from tests.fixtures.artefactos import (
    code_con_politica,
    code_hexagonal,
    code_valido,
    pim_valido,
    psm_hexagonal,
    psm_valido,
)

# Lineas de salida recibidas en vivo durante la Macro-QA del modulo.
LINEAS: list[tuple[str, str]] = []

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DOCKER_TESTS") != "1",
    reason="Requiere Docker: exportar RUN_DOCKER_TESTS=1 para ejecutarla.",
)


# Los dos estilos arquitectonicos (ADR-020): el mismo PIM, dos organizaciones del
# proyecto, y ambas deben levantarse y responder contra PostgreSQL real.
ESTILOS = {
    "por_capas": (psm_valido, code_valido),
    "hexagonal": (psm_hexagonal, code_hexagonal),
    # La hexagonal con una politica de calculo (Strategy) de la capa PATRONES.
    "hexagonal_strategy": (psm_hexagonal, lambda: code_con_politica("hexagonal")),
}


@pytest.fixture(scope="module", params=sorted(ESTILOS))
def informe(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> dict:
    """Una Macro-QA por estilo para todo el modulo: construir la imagen es lo caro."""
    limpiar_huerfanos()
    fabrica_psm, fabrica_code = ESTILOS[request.param]
    estado = {
        "run_id": f"run-prueba-integracion-{request.param.replace('_', '-')}",
        "psm": fabrica_psm(),
        "pim": pim_valido(),
        "code": fabrica_code(),
    }
    try:
        informe = ejecutar_macro_qa(
            estado,
            directorio_base=tmp_path_factory.mktemp("generado"),
            notificar_log=lambda etapa, linea: LINEAS.append((etapa.value, linea)),
        )
        yield informe
    finally:
        limpiar_huerfanos()


def test_el_informe_cumple_su_contrato(informe: dict) -> None:
    DockerReport.model_validate(informe)


def test_el_servicio_generado_se_evalua(informe: dict) -> None:
    """Imagen, arranque y DDL: niveles (i) a (iii) sobre PostgreSQL real."""
    assert informe["veredicto"] == Veredicto.EVALUADO.value, informe["motivo"]
    assert informe["nivel_alcanzado"] >= 3


def test_cada_ruta_del_psm_fue_sondeada(informe: dict) -> None:
    rutas = {(r["metodo"], r["ruta"]) for r in psm_valido()["rutas"]}
    assert {(s["metodo"], s["ruta"]) for s in informe["sondas"]} == rutas


def test_las_pruebas_internas_del_proyecto_pasan(informe: dict) -> None:
    etapa = next(e for e in informe["etapas"] if e["nombre"] == "pruebas_internas")
    assert etapa["exito"], etapa["detalle"]


def test_no_quedan_contenedores_ni_volumenes(informe: dict) -> None:
    """Garantia de limpieza, comprobada contra el daemon y no contra un doble."""
    limpieza = informe["etapas"][-1]
    assert limpieza["nombre"] == "limpieza" and limpieza["exito"], limpieza["detalle"]
    assert recursos_etiquetados() == {"contenedores": [], "volumenes": []}


def test_la_contenedorizacion_queda_junto_al_codigo(informe: dict, tmp_path_factory) -> None:
    raiz = Path(tmp_path_factory.getbasetemp())
    assert list(raiz.glob("generado*/run-prueba-integracion-*/docker-compose.yml"))


def test_la_salida_de_docker_llega_en_vivo_por_etapa(informe: dict) -> None:
    """Los logs se reciben mientras cada etapa corre, no solo en su detalle final."""
    etapas = {etapa for etapa, _ in LINEAS}
    assert "construccion" in etapas
    assert "arranque" in etapas
    assert any(linea.strip() for _, linea in LINEAS)


def test_el_frontend_sirve_la_app_y_alcanza_la_api(informe: dict) -> None:
    """ADR-021: nginx sirve la app y su modelo, y su proxy llega al servicio."""
    frontend = next(e for e in informe["etapas"] if e["nombre"] == "frontend")
    assert frontend["exito"], frontend["detalle"]
