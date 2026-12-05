"""Chat de refinamiento de REQUISITOS y CIM (C4), sin red."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from agents.editor_agent import PIEZAS_EDITOR_V1, conversar, historial_como_texto
from agents.prompts import paquete_generico, validar_piezas
from schemas.state import LayerName
from tests.dobles import LLMPorCapa
from tests.fixtures.artefactos import requisitos_validos

EDITOR = paquete_generico(LayerName.EDITOR)


def _con_criterio_nuevo() -> dict[str, Any]:
    requisitos = requisitos_validos()
    requisitos["requisitos_funcionales"][0]["criterios_aceptacion"].append(
        "Cada venta guarda quien la registro"
    )
    return requisitos


def _con_ids_duplicados() -> dict[str, Any]:
    requisitos = _con_criterio_nuevo()
    requisitos["requisitos_funcionales"][1]["identificador"] = "RF-01"
    return requisitos


def _turno(*respuestas: dict[str, Any], capa: LayerName = LayerName.REQUISITOS):
    motor = LLMPorCapa({"PropuestaEditor": list(respuestas)})
    resultado = conversar(capa, requisitos_validos(), [], "Agrega que cada venta guarde quien la hizo", {}, EDITOR, llm=motor)
    return resultado, motor


def test_una_propuesta_valida_se_devuelve_validada() -> None:
    resultado, motor = _turno({"respuesta": "Agregue el criterio.", "artefacto": _con_criterio_nuevo(), "preguntas": []})
    assert resultado.valida and resultado.errores is None
    assert "Cada venta guarda quien la registro" in resultado.propuesta["requisitos_funcionales"][0]["criterios_aceptacion"]
    assert motor.intentos_de("PropuestaEditor") == 1


def test_una_propuesta_invalida_se_corrige_con_el_error() -> None:
    resultado, motor = _turno(
        {"respuesta": "Listo.", "artefacto": _con_ids_duplicados()},
        {"respuesta": "Listo, corregido.", "artefacto": _con_criterio_nuevo()},
    )
    assert resultado.valida and resultado.intentos == 2
    reparacion = str(motor.invocaciones_de("PropuestaEditor")[1])
    assert "duplicados" in reparacion


def test_si_no_logra_una_propuesta_valida_explica_por_que() -> None:
    resultado, _ = _turno(
        {"respuesta": "Listo.", "artefacto": _con_ids_duplicados()},
        {"respuesta": "Listo otra vez.", "artefacto": _con_ids_duplicados()},
    )
    assert not resultado.valida
    assert "No pude dejar una propuesta" in resultado.respuesta and "duplicados" in resultado.respuesta
    assert resultado.errores


def test_una_pregunta_no_produce_propuesta() -> None:
    resultado, _ = _turno({"respuesta": "¿Quieres guardar el nombre o la cedula?", "artefacto": None,
                           "preguntas": ["¿Nombre o cedula del vendedor?"]})
    assert resultado.propuesta is None and not resultado.valida
    assert resultado.preguntas == ["¿Nombre o cedula del vendedor?"]


def test_una_respuesta_a_una_pregunta_abierta_queda_en_el_artefacto() -> None:
    pendiente = requisitos_validos()
    pendiente["preguntas"] = [{
        "identificador": "PA-01", "tema": "actores", "pregunta": "¿Quien puede anular una factura?",
        "motivo": "Define el permiso de anulacion del sistema.", "opciones_sugeridas": [], "respuesta": None,
    }]
    respondido = copy.deepcopy(pendiente)
    respondido["preguntas"][0]["respuesta"] = "Solo el dueno"
    motor = LLMPorCapa({"PropuestaEditor": [{"respuesta": "Anotado.", "artefacto": respondido}]})
    resultado = conversar(LayerName.REQUISITOS, pendiente, [], "Solo el dueno puede anular", {}, EDITOR, llm=motor)
    assert resultado.valida and resultado.propuesta["preguntas"][0]["respuesta"] == "Solo el dueno"


def test_el_chat_no_existe_en_la_macro_qa() -> None:
    """M6f: hay chat en todas las capas que se revisan; la Macro-QA es un informe."""
    with pytest.raises(ValueError, match="solo esta disponible"):
        conversar(LayerName.DOCKER, {}, [], "hola", {}, EDITOR, llm=LLMPorCapa({}))


def test_el_historial_va_como_texto_sin_propuestas() -> None:
    texto = historial_como_texto([
        {"rol": "usuario", "texto": "Agrega X"},
        {"rol": "agente", "texto": "Agregado", "propuesta": {"grande": True}},
    ])
    assert texto == "Usuario: Agrega X\nAsistente: Agregado"


def test_el_paquete_inicial_cumple_su_contrato() -> None:
    validar_piezas(LayerName.EDITOR, PIEZAS_EDITOR_V1)
