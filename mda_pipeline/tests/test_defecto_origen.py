"""Clasificacion del defecto de origen."""

from __future__ import annotations

import copy
from typing import Any

from graph.pipeline import build_pipeline, clasificar_aborto
from graph.router import ABORTAR
from schemas.layers.pim import MARCA_DEFECTO_ORIGEN
from schemas.state import EventType, RunStatus, initial_state
from tests.dobles import LLMPorCapa
from tests.fixtures.artefactos import (
    arq_valido,
    patrones_valido,
    cim_valido,
    cuerpos_validos,
    pim_valido,
    psm_valido,
)


def _pim_con_historia_huerfana() -> dict[str, Any]:
    """PIM que deja HU-03 sin ninguna operacion que la formalice."""
    datos = copy.deepcopy(pim_valido())
    datos["operaciones"][2]["origen_cim"] = "HU-01"
    return datos


def _pim_con_entidad_inventada() -> dict[str, Any]:
    """PIM invalido por un motivo que NO es defecto de origen."""
    datos = copy.deepcopy(pim_valido())
    datos["entidades"][2]["identificador"] = "supplier"
    datos["relaciones"][0]["destino"] = "supplier"
    return datos


def _ejecutar(pim_respuestas: list[dict[str, Any]]) -> tuple[dict[str, Any], list[str]]:
    motor = LLMPorCapa(
        {
            "CIMArtifact": [cim_valido()],
            "PIMArtifact": pim_respuestas,
            "DecisionArquitectonica": [arq_valido()],
            "DecisionPatrones": [patrones_valido()],
            "PSMArtifact": [psm_valido()],
            "CuerposDeOperaciones": [cuerpos_validos()],
        }
    )
    pipeline = build_pipeline(llm=motor)
    estado = initial_state("requisitos de prueba")
    estado["run_id"] = ""

    visitados: list[str] = []
    final: dict[str, Any] = {}
    for modo, dato in pipeline.stream(
        estado, config={"recursion_limit": 60}, stream_mode=["updates", "values"]
    ):
        if modo == "updates":
            visitados.extend(dato.keys())
        else:
            final = dato
    return final, visitados


# --------------------------------------------------------------------------
# Clasificacion aislada
# --------------------------------------------------------------------------


def test_clasifica_defecto_de_origen_por_la_marca() -> None:
    estado = initial_state("requisitos")
    estado["feedback"] = f"- Campo '(raiz)': {MARCA_DEFECTO_ORIGEN} HU-03 sin operacion"

    estado_final, motivo = clasificar_aborto(estado)

    assert estado_final is RunStatus.SOURCE_DEFECT
    assert "entrada" in motivo


def test_clasifica_agotamiento_cuando_el_motivo_es_otro() -> None:
    estado = initial_state("requisitos")
    estado["feedback"] = "- Campo 'entidades.0.identificador': entidad inventada"

    estado_final, motivo = clasificar_aborto(estado)

    assert estado_final is RunStatus.EXHAUSTED
    assert "cota" in motivo


def test_sin_retroalimentacion_se_clasifica_como_agotamiento() -> None:
    """Ocurre cuando el fallo fue de transporte y no de validacion."""
    estado = initial_state("requisitos")
    estado["feedback"] = None

    assert clasificar_aborto(estado)[0] is RunStatus.EXHAUSTED


# --------------------------------------------------------------------------
# A traves del grafo completo
# --------------------------------------------------------------------------


def test_historia_huerfana_persistente_produce_defecto_de_origen() -> None:
    """El caso que el usuario describio: no se aproxima la operacion, se reporta."""
    final, visitados = _ejecutar([_pim_con_historia_huerfana()])

    assert visitados[-1] == ABORTAR
    assert final["status"] is RunStatus.SOURCE_DEFECT
    # El CIM aprobado se conserva; el PIM nunca llego a existir.
    assert final["cim"] is not None
    assert final.get("pim") is None
    assert final.get("psm") is None


def test_historia_huerfana_reparada_al_segundo_intento_completa() -> None:
    """Un olvido del modelo si es reparable: no debe clasificarse como defecto."""
    final, visitados = _ejecutar([_pim_con_historia_huerfana(), pim_valido()])

    assert visitados.count("pim_agente") == 2
    assert final["status"] is RunStatus.COMPLETED
    assert final["pim"] is not None
    assert final["psm"] is not None


def test_otra_incoherencia_persistente_produce_agotamiento() -> None:
    """Una entidad inventada agota la cota, pero no es un defecto de la entrada."""
    final, _ = _ejecutar([_pim_con_entidad_inventada()])

    assert final["status"] is RunStatus.EXHAUSTED


def test_el_evento_de_cierre_registra_la_clasificacion() -> None:
    """La bitacora debe conservar el diagnostico, no solo el estado final."""
    final, _ = _ejecutar([_pim_con_historia_huerfana()])

    cierre = next(
        evento
        for evento in final["events"]
        if evento["type"] == EventType.RUN_FAILED.value
    )
    assert cierre["detail"]["clasificacion"] == RunStatus.SOURCE_DEFECT.value
    assert cierre["layer"] == "PIM"
    # Se conserva el ultimo rechazo como evidencia de la causa.
    assert MARCA_DEFECTO_ORIGEN in cierre["detail"]["ultimo_rechazo"]


def test_el_defecto_de_origen_no_retrocede_al_cim() -> None:
    """La comprobacion central de la unidireccionalidad ante este fallo."""
    motor = LLMPorCapa(
        {
            "CIMArtifact": [cim_valido()],
            "PIMArtifact": [_pim_con_historia_huerfana()],
            "DecisionArquitectonica": [arq_valido()],
            "DecisionPatrones": [patrones_valido()],
            "PSMArtifact": [psm_valido()],
            "CuerposDeOperaciones": [cuerpos_validos()],
        }
    )
    pipeline = build_pipeline(llm=motor)
    estado = initial_state("requisitos de prueba")
    estado["run_id"] = ""
    pipeline.invoke(estado, config={"recursion_limit": 60})

    assert motor.intentos_de("CIMArtifact") == 1
    # El PIM consumio toda su cota intentando reparar algo irreparable.
    assert motor.intentos_de("PIMArtifact") == 3
