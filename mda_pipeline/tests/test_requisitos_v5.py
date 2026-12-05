"""Prompt REQUISITOS v5 (reunion 03): gestion basica de los catalogos y lo esencial primero."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agents.requisitos_agent import NOTA_REQUISITOS_V5, piezas_requisitos_v5
from schemas.state import LayerName
from services.prompts_repository import validar_piezas

RESPALDO = Path(__file__).resolve().parents[1] / "prompts" / "respaldo.json"


@pytest.fixture(scope="module")
def v4() -> dict:
    datos = json.loads(RESPALDO.read_text(encoding="utf-8"))
    return next(v for v in datos["versiones"] if v["agente"] == "REQUISITOS" and v["version"] == 4)["piezas"]


def test_v5_agrega_las_secciones_antes_de_fidelidad_y_conserva_el_resto(v4: dict) -> None:
    v5 = piezas_requisitos_v5(v4)
    validar_piezas(LayerName.REQUISITOS, v5)
    sistema = v5["system"]
    assert sistema.index("GESTIÓN BÁSICA DE LOS CATÁLOGOS") < sistema.index("LO ESENCIAL (si falta") < sistema.index("FIDELIDAD:")
    assert "como máximo 8" in sistema and "exactamente 13 dígitos" in sistema and "se SUMA" in sistema
    assert {k: v for k, v in v5.items() if k != "system"} == {k: v for k, v in v4.items() if k != "system"}
    # Lo de la v4 sigue: solo se inserta y se ajusta la prioridad de las preguntas.
    for seccion in ("CRITERIOS DE ACEPTACIÓN", "REQUISITOS NO FUNCIONALES", "ALCANCE", "FIDELIDAD:"):
        assert seccion in sistema


def test_v5_exige_partir_de_la_v4(v4: dict) -> None:
    with pytest.raises(ValueError, match="no es REQUISITOS v4"):
        piezas_requisitos_v5({**v4, "system": "otro prompt"})


def test_la_nota_explica_el_cambio() -> None:
    assert "Reunión 03" in NOTA_REQUISITOS_V5 and "8 preguntas" in NOTA_REQUISITOS_V5
