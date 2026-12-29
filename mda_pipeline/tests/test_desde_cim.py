"""Ejecucion desde un CIM aprobado (C4): entrada congelada para los experimentos."""

from __future__ import annotations

import pytest

from graph.pipeline import build_layer_registry, huella_de_artefacto, run_pipeline
from schemas.state import LayerName, RunStatus
from tests.dobles import LLMPorCapa
from tests.fixtures import cargar_caso
from tests.fixtures.artefactos import arq_valido, cuerpos_validos, patrones_valido, pim_valido, requisitos_validos
from tests.test_cim_schema import cim_valido


def _motor_sin_requisitos_ni_cim() -> LLMPorCapa:
    """Si REQUISITOS o el CIM llamaran al modelo, no tendria respuesta que darles."""
    return LLMPorCapa({
        "PIMArtifact": [pim_valido()],
        "DecisionArquitectonica": [arq_valido()],
        "DecisionPatrones": [patrones_valido()],
        "CuerposDeOperaciones": [cuerpos_validos()],
    })


def _semilla() -> dict[LayerName, dict]:
    return {LayerName.REQUISITOS: requisitos_validos(), LayerName.CIM: cim_valido()}


def test_el_registro_desde_el_pim_no_tiene_requisitos_ni_cim() -> None:
    capas = [spec.layer for spec in build_layer_registry(macro_qa=False, desde=LayerName.PIM)]
    assert capas[0] is LayerName.PIM
    assert LayerName.REQUISITOS not in capas and LayerName.CIM not in capas


def test_solo_se_puede_arrancar_en_el_pim() -> None:
    with pytest.raises(ValueError, match="solo puede empezar"):
        build_layer_registry(macro_qa=False, desde=LayerName.CODE)


def test_la_ejecucion_desde_el_cim_lo_conserva_y_no_llama_a_requisitos_ni_al_cim() -> None:
    motor = _motor_sin_requisitos_ni_cim()
    semilla = _semilla()
    huella = huella_de_artefacto(semilla[LayerName.CIM])

    final = run_pipeline(
        cargar_caso("facturacion_tienda"),
        llm=motor,
        persistir=False,
        registro=build_layer_registry(macro_qa=False, desde=LayerName.PIM),
        semilla=semilla,
        desde=LayerName.PIM,
    )

    assert final["status"] is RunStatus.COMPLETED, final["validation_errors"]
    assert huella_de_artefacto(final["cim"]) == huella
    assert final["requisitos"] == semilla[LayerName.REQUISITOS]
    assert motor.intentos_de("CIMArtifact") == 0
    assert motor.intentos_de("RequisitosArtifact") == 0
    assert "CIM" not in final["attempts"] and "REQUISITOS" not in final["attempts"]
    assert final["pim"] is not None


def test_arrancar_en_el_pim_sin_el_cim_aprobado_se_rechaza() -> None:
    with pytest.raises(ValueError, match="CIM"):
        run_pipeline(
            cargar_caso("facturacion_tienda"),
            llm=_motor_sin_requisitos_ni_cim(),
            persistir=False,
            semilla={LayerName.REQUISITOS: requisitos_validos()},
            desde=LayerName.PIM,
        )


def test_la_huella_no_depende_del_orden_de_las_claves() -> None:
    assert huella_de_artefacto({"a": 1, "b": [1, 2]}) == huella_de_artefacto({"b": [1, 2], "a": 1})
    assert huella_de_artefacto({"a": 1}) != huella_de_artefacto({"a": 2})
