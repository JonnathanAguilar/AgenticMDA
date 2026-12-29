"""Pruebas del agente CIM y del mecanismo de autocorreccion."""

from __future__ import annotations

import json

import os
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from agents.base import (
    LayerResult,
    con_candidato_rechazado,
    extract_token_usage,
    format_validation_errors,
    invoke_with_repair,
    validate_candidate,
)
from agents.cim_agent import build_user_prompt, generate_cim
from agents.requisitos_agent import generate_requisitos
from agents.prompts import paquete_generico
from schemas.layers.cim import CIMArtifact
from schemas.state import LayerName, new_run_id
from tests.dobles import LLMQueFalla, LLMSimulado
from tests.fixtures import cargar_caso, nombres_casos
from tests.fixtures.artefactos import requisitos_validos
from tests.test_cim_schema import cim_valido

PAQUETE = paquete_generico(LayerName.CIM)


def _cim_con_actor_inexistente() -> dict[str, Any]:
    datos = cim_valido()
    datos["historias_usuario"][0]["actor"] = "warehouse_keeper"
    return datos


def _invocar(
    respuestas: list[dict[str, Any]], max_attempts: int = 3
) -> tuple[LayerResult, LLMSimulado]:
    llm = LLMSimulado(respuestas)
    resultado = invoke_with_repair(
        schema=CIMArtifact,
        system_prompt=PAQUETE.system(),
        user_prompt=build_user_prompt("requisitos de prueba", requisitos_validos(), PAQUETE),
        layer=LayerName.CIM,
        paquete=PAQUETE,
        run_id="run-prueba",
        llm=llm,
        max_attempts=max_attempts,
    )
    return resultado, llm


# --------------------------------------------------------------------------
# Mecanismo de autocorreccion
# --------------------------------------------------------------------------


def test_artefacto_valido_al_primer_intento_no_repara() -> None:
    resultado, llm = _invocar([cim_valido()])

    assert resultado.is_valid
    assert resultado.attempts == 1
    assert resultado.repaired is False
    assert resultado.errors == []
    assert len(llm.invocaciones) == 1


def test_el_bucle_repara_tras_un_fallo_de_validacion() -> None:
    """Caso central: invalido -> retroalimentacion -> valido."""
    resultado, llm = _invocar([_cim_con_actor_inexistente(), cim_valido()])

    assert resultado.is_valid
    assert resultado.attempts == 2
    assert resultado.repaired is True
    # El error del primer intento se conserva: es la metrica de consistencia.
    assert len(resultado.errors) == 1
    assert "warehouse_keeper" in resultado.errors[0]


def test_la_reparacion_reinyecta_el_error_en_el_prompt() -> None:
    """Sin el error en el mensaje, el modelo no tiene como corregir."""
    _, llm = _invocar([_cim_con_actor_inexistente(), cim_valido()])

    segundo_intento = llm.invocaciones[1]
    contenido = segundo_intento[-1].content

    assert contenido.startswith("[CIM:reparacion]")
    assert "warehouse_keeper" in contenido
    # La peticion original se reenvia: el modelo no conserva memoria entre
    # invocaciones, asi que necesita el contexto completo.
    assert "[CIM:user]" in contenido


def test_la_reparacion_corrige_la_respuesta_rechazada() -> None:
    """El arnes repara igual que el grafo: con la respuesta rechazada (ADR-028)."""
    rechazado = _cim_con_actor_inexistente()
    _, llm = _invocar([rechazado, cim_valido()])

    segundo_intento = llm.invocaciones[1][-1].content
    assert json.dumps(rechazado, ensure_ascii=False) in segundo_intento


def test_sin_candidato_la_retroalimentacion_no_cambia() -> None:
    """Una respuesta truncada no deja nada que conservar."""
    assert con_candidato_rechazado("errores", None) == "errores"


def test_el_error_vigente_va_primero_y_los_corregidos_como_historial() -> None:
    """M3 (D13): con solo el vigente, el modelo reintroducia lo que ya habia corregido."""
    datos_malos = _cim_con_actor_inexistente()
    otros_malos = cim_valido()
    otros_malos["reglas_negocio"][0]["terminos_glosario"] = ["tax_rate"]

    _, llm = _invocar([datos_malos, otros_malos, cim_valido()])

    tercer_intento = llm.invocaciones[2][-1].content
    historial = tercer_intento.index("Problemas que senalaron los intentos anteriores")
    assert tercer_intento.index("tax_rate") < historial
    assert tercer_intento.index("warehouse_keeper") > historial
    # El segundo intento no tenia rechazos previos.
    assert "intentos anteriores" not in llm.invocaciones[1][-1].content


def test_agotar_la_cota_no_lanza_excepcion() -> None:
    """Agotar intentos es un resultado observable, no un fallo del sistema."""
    resultado, llm = _invocar([_cim_con_actor_inexistente()], max_attempts=3)

    assert resultado.is_valid is False
    assert resultado.artifact is None
    assert resultado.attempts == 3
    assert len(resultado.errors) == 3
    assert len(llm.invocaciones) == 3


def test_los_tokens_se_acumulan_entre_intentos() -> None:
    """El costo de los bucles fallidos debe quedar contabilizado."""
    resultado, _ = _invocar([_cim_con_actor_inexistente(), cim_valido()])

    assert resultado.token_usage["total"] == 300  # 150 por intento
    assert resultado.token_usage["input"] == 200
    assert resultado.token_usage["output"] == 100


def test_se_conservan_las_salidas_crudas_rechazadas() -> None:
    """La salida rechazada es la evidencia de la alucinacion estructural."""
    resultado, _ = _invocar([_cim_con_actor_inexistente(), cim_valido()])

    assert len(resultado.raw_outputs) == 2
    assert "warehouse_keeper" in resultado.raw_outputs[0]


def test_resumen_para_la_bitacora() -> None:
    resultado, _ = _invocar([_cim_con_actor_inexistente(), cim_valido()])
    resumen = resultado.summary()

    assert resumen["layer"] == "CIM"
    assert resumen["valido"] is True
    assert resumen["intentos"] == 2
    assert resumen["reparado"] is True


def test_requisitos_vacios_se_rechazan_sin_llamar_al_modelo() -> None:
    with pytest.raises(ValueError, match="no pueden estar vacios"):
        generate_cim("   ", requisitos_validos())


def test_sin_lista_aprobada_no_se_llama_al_modelo() -> None:
    with pytest.raises(ValueError, match="lista de requisitos aprobada"):
        generate_cim("Vendo abarrotes.", {})


def test_generate_cim_devuelve_el_cim_ensamblado() -> None:
    """El modelo genera el modelo del negocio; el agente lo une con la lista (ADR-027)."""
    llm = LLMSimulado([cim_valido()])
    resultado = generate_cim("Vendo abarrotes.", requisitos_validos(), llm=llm, prompts=PAQUETE)
    assert resultado.artifact == cim_valido()
    assert llm.estructurado.esquema.__name__ == "ModeloNegocio"


def test_fallo_de_transporte_se_distingue_del_de_validacion() -> None:
    """Un error de red agota la cota pero no genera retroalimentacion."""
    llm = LLMQueFalla("503 Service Unavailable")
    resultado = invoke_with_repair(
        schema=CIMArtifact,
        system_prompt=PAQUETE.system(),
        user_prompt=build_user_prompt("requisitos de prueba", requisitos_validos(), PAQUETE),
        layer=LayerName.CIM,
        paquete=PAQUETE,
        run_id="run-prueba",
        llm=llm,
        max_attempts=2,
    )

    assert resultado.is_valid is False
    assert resultado.attempts == 2
    assert llm.llamadas == 2
    assert all("503 Service Unavailable" in e for e in resultado.errors)
    # Sin salida del modelo no hay tokens que contabilizar.
    assert resultado.token_usage["total"] == 0


# --------------------------------------------------------------------------
# Normalizacion del consumo de tokens
# --------------------------------------------------------------------------


def test_uso_de_tokens_desde_usage_metadata() -> None:
    mensaje = AIMessage(
        content="x",
        usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
    )
    assert extract_token_usage(mensaje) == {"input": 10, "output": 5, "total": 15}


def test_uso_de_tokens_desde_response_metadata() -> None:
    """Proveedores que solo reportan en el formato heredado."""
    mensaje = AIMessage(
        content="x",
        response_metadata={
            "token_usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}
        },
    )
    assert extract_token_usage(mensaje) == {"input": 7, "output": 3, "total": 10}


def test_el_feedback_incluye_el_valor_rechazado() -> None:
    """Sin el valor recibido, un error de patron no dice que se envio."""
    from pydantic import ValidationError as VE

    from schemas.layers.cim import CIMArtifact

    datos = cim_valido()
    datos["glosario"][0]["identificador"] = "Factura"

    with pytest.raises(VE) as exc:
        CIMArtifact.model_validate(datos)

    mensaje = format_validation_errors(exc.value)
    assert "recibido: 'Factura'" in mensaje


def test_el_feedback_omite_valores_compuestos() -> None:
    """Incluir un objeto entero reproduciria el artefacto dentro del mensaje."""
    from pydantic import ValidationError as VE

    from schemas.layers.cim import CIMArtifact

    datos = cim_valido()
    datos["glosario"] = "no es una lista"

    with pytest.raises(VE) as exc:
        CIMArtifact.model_validate(datos)

    # Una cadena corta si se incluye; lo que se omite son listas y diccionarios.
    mensaje = format_validation_errors(exc.value)
    assert "glosario" in mensaje


def test_diagnostico_de_truncamiento_es_accionable() -> None:
    """Un truncamiento es reparable si se le dice al modelo; un fallo opaco no."""
    from agents.base import _diagnosticar_salida_vacia
    from schemas.layers.cim import CIMArtifact

    truncada = AIMessage(content="", response_metadata={"finish_reason": "length"})
    diagnostico = _diagnosticar_salida_vacia(truncada, PAQUETE)

    assert diagnostico == PAQUETE.diagnostico("truncada")

    # El diagnostico sustituye al mensaje genérico en la retroalimentacion.
    _, feedback = validate_candidate(CIMArtifact, None, diagnostico=diagnostico)
    assert feedback == diagnostico

    generico = PAQUETE.diagnostico("sin_candidato")
    _, feedback = validate_candidate(CIMArtifact, None, sin_candidato=generico)
    assert feedback == generico


def test_diagnostico_de_llamada_malformada() -> None:
    from agents.base import _diagnosticar_salida_vacia

    mensaje = AIMessage(
        content="",
        invalid_tool_calls=[
            {
                "name": "CIMArtifact",
                "args": '{"glosario": [',
                "id": "call_1",
                "error": "Unterminated JSON",
                "type": "invalid_tool_call",
            }
        ],
    )
    diagnostico = _diagnosticar_salida_vacia(mensaje, PAQUETE)

    assert diagnostico is not None
    assert "Unterminated JSON" in diagnostico


def test_uso_de_tokens_ausente_devuelve_ceros() -> None:
    """Un proveedor que no reporte consumo no debe romper la capa."""
    assert extract_token_usage(AIMessage(content="x")) == {
        "input": 0,
        "output": 0,
        "total": 0,
    }
    assert extract_token_usage(None) == {"input": 0, "output": 0, "total": 0}


# --------------------------------------------------------------------------
# Integracion con el LLM real
# --------------------------------------------------------------------------

requiere_llm = pytest.mark.skipif(
    os.getenv("RUN_LLM_TESTS") != "1",
    reason="Prueba con LLM real: exportar RUN_LLM_TESTS=1 para ejecutarla.",
)


@requiere_llm
@pytest.mark.parametrize("caso", nombres_casos())
def test_agente_cim_sobre_el_corpus(caso: str) -> None:
    """Cada caso del corpus debe producir un CIM valido y persistible."""
    from services import state_repository

    run_id = new_run_id()
    requisitos = cargar_caso(caso)
    lista = generate_requisitos(requisitos, run_id=run_id)
    assert lista.is_valid, f"Caso '{caso}' no produjo una lista valida: {lista.errors}"
    resultado = generate_cim(requisitos, lista.artifact, run_id=run_id)

    assert resultado.is_valid, f"Caso '{caso}' no produjo CIM valido: {resultado.errors}"
    assert resultado.attempts <= 3
    # El consumo debe reportarse: sin esto la comparativa del Objetivo 3 no
    # tendria datos que medir.
    assert resultado.token_usage["total"] > 0

    # El artefacto vuelve a validarse desde su forma serializada: confirma que
    # lo que se persiste sigue siendo un CIM valido.
    CIMArtifact.model_validate(resultado.artifact)

    if state_repository.ping():
        try:
            state_repository.create_run(
                run_id, requisitos, metadata={"origen": "test_cim_agent", "caso": caso}
            )
            state_repository.save_artifact(run_id, LayerName.CIM, resultado.artifact)
            assert state_repository.get_run(run_id)["artifacts"]["CIM"]
        finally:
            state_repository.delete_run(run_id)


@requiere_llm
def test_identificadores_en_ingles_y_contenido_en_espanol() -> None:
    """Verifica el criterio de idioma hibrido sobre una salida real."""
    texto = cargar_caso("facturacion_tienda")
    resultado = generate_cim(texto, generate_requisitos(texto).artifact)
    assert resultado.is_valid

    artefacto = resultado.artifact
    for termino in artefacto["glosario"]:
        # El identificador ya fue validado contra el patron por el esquema;
        # aqui se comprueba que no sea una transliteracion del espanol.
        assert termino["identificador"].isascii()
        assert termino["termino"]
        assert len(termino["definicion"]) >= 15


def test_una_llamada_con_texto_despues_del_objeto_usa_el_objeto() -> None:
    """M5b: «Extra data» de deepseek-flash; el primer objeto esta completo."""
    from agents.base import _extraer_candidato

    def mensaje(args: str) -> AIMessage:
        return AIMessage(content="", invalid_tool_calls=[{
            "name": "PlanAceptacion", "args": args, "id": "call_1",
            "error": "Extra data", "type": "invalid_tool_call",
        }])

    assert _extraer_candidato(mensaje('{"escenarios": [], "no_verificables": []}\n}]}')) == {
        "escenarios": [], "no_verificables": [],
    }
    # Un objeto incompleto sigue sin candidato: lo diagnostica _diagnosticar_salida_vacia.
    assert _extraer_candidato(mensaje('{"glosario": [')) is None
