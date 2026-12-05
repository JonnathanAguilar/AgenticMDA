"""Motor multi-proveedor: metodo de salida, respuestas por bloques y transporte."""

from __future__ import annotations

import json
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from pydantic import BaseModel

from agents.base import (
    _extraer_candidato,
    _formato_openai,
    invocar_estructurado,
    invoke_once,
    metodo_de_salida,
    texto_de,
    tiene_diccionarios_libres,
)
from agents.prompts import paquete_generico
from config.llm_factory import get_llm
from graph.nodes import _acumular_tokens
from schemas.state import LayerName, RunStatus
from tests.dobles import EstructuradoSimulado, LLMSimulado
from tests.test_cim_schema import cim_valido
from tests.test_pipeline import _cim_con_actor_inexistente, _ejecutar

PAQUETE = paquete_generico(LayerName.CIM)


class Sonda(BaseModel):
    numero: int
    palabra: str


# --------------------------------------------------------------------------
# D1: metodo de salida por integracion
# --------------------------------------------------------------------------


def test_anthropic_y_openai_usan_la_salida_nativa_y_deepseek_herramientas() -> None:
    """Los modelos de Claude 5.5 rechazan el tool_choice forzado (error 400)."""
    from langchain_anthropic import ChatAnthropic
    from langchain_deepseek import ChatDeepSeek
    from langchain_openai import ChatOpenAI

    assert metodo_de_salida(ChatAnthropic(model_name="claude-sonnet-5-5", api_key="x")) == "json_schema"
    assert metodo_de_salida(ChatOpenAI(model="gpt-6-luna", api_key="x")) == "json_schema"
    assert metodo_de_salida(ChatDeepSeek(model="deepseek-flash", api_key="x")) == "function_calling"
    assert metodo_de_salida(LLMSimulado([])) == "function_calling"


def test_invoke_once_pide_el_metodo_de_la_integracion() -> None:
    pedidos: list[dict[str, Any]] = []

    class Motor(LLMSimulado):
        def with_structured_output(self, esquema, include_raw=False, **kwargs):
            pedidos.append(kwargs)
            return super().with_structured_output(esquema, include_raw, **kwargs)

    invoke_once(Sonda, "s", "u", LayerName.CIM, PAQUETE, llm=Motor([{"numero": 7, "palabra": "listo"}]))

    assert pedidos == [{"method": "function_calling"}]


# --------------------------------------------------------------------------
# D2: respuestas como lista de bloques
# --------------------------------------------------------------------------


def _respuesta_por_bloques(objeto: dict[str, Any]) -> AIMessage:
    """Como responde Claude con salida nativa: razonamiento y luego el JSON como texto."""
    return AIMessage(
        content=[
            {"type": "thinking", "thinking": "", "signature": "s"},
            {"type": "text", "text": json.dumps(objeto)},
        ],
        response_metadata={"stop_reason": "end_turn"},
    )


def test_el_candidato_se_extrae_de_los_bloques_de_texto() -> None:
    cruda = _respuesta_por_bloques({"numero": 7, "palabra": "listo"})

    assert texto_de(cruda) == '{"numero": 7, "palabra": "listo"}'
    assert _extraer_candidato(cruda) == {"numero": 7, "palabra": "listo"}


class _MotorDeRespuestaFija:
    """Motor cuya respuesta cruda la fija la prueba, sin objeto interpretado."""

    def __init__(self, cruda: AIMessage) -> None:
        self.cruda = cruda

    def with_structured_output(self, esquema, include_raw=False, **kwargs):
        return self

    def invoke(self, mensajes, *args, **kwargs):
        return {"raw": self.cruda, "parsed": None, "parsing_error": None}


def test_invoke_once_conserva_el_texto_de_una_respuesta_por_bloques() -> None:
    cruda = _respuesta_por_bloques({"numero": 7, "palabra": "listo"})

    resultado = invoke_once(Sonda, "s", "u", LayerName.CIM, PAQUETE, llm=_MotorDeRespuestaFija(cruda))

    assert resultado.candidate == {"numero": 7, "palabra": "listo"}
    assert resultado.raw == '{"numero": 7, "palabra": "listo"}'


def test_el_corte_por_limite_de_anthropic_se_diagnostica_como_truncado() -> None:
    """Anthropic informa `stop_reason: max_tokens`, no `finish_reason: length`."""
    cruda = AIMessage(content=[{"type": "text", "text": '{"numero": 7, "pal'}], response_metadata={"stop_reason": "max_tokens"})

    resultado = invoke_once(Sonda, "s", "u", LayerName.CIM, PAQUETE, llm=_MotorDeRespuestaFija(cruda))

    assert resultado.candidate is None
    assert resultado.parsing_error == PAQUETE.diagnostico("truncada")


# --------------------------------------------------------------------------
# Esquema rechazado por la salida nativa: metodo alternativo
# --------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _sin_rechazos_recordados():
    from agents import base

    base._SIN_SALIDA_NATIVA.clear()
    yield
    base._SIN_SALIDA_NATIVA.clear()


class _Ejecutable:
    def __init__(self, accion) -> None:
        self.accion = accion

    def invoke(self, mensajes, *args, **kwargs):
        return self.accion()


class _ComoAnthropic:
    """Rechaza el PIM en la salida nativa, como hizo Anthropic en la prueba de humo."""

    def __init__(self) -> None:
        self.pedidos: list[str] = []

    def with_structured_output(self, esquema, include_raw=False, method="function_calling", **kwargs):
        self.pedidos.append(method)

        def responder():
            if method == "json_schema":
                raise RuntimeError("Error code: 400 - The compiled grammar is too large")
            return {"raw": AIMessage(content="", tool_calls=[{"name": "Sonda", "args": {"numero": 7, "palabra": "x"}, "id": "1", "type": "tool_call"}]), "parsed": None, "parsing_error": None}

        return _Ejecutable(responder)


_ComoAnthropic.__module__ = "langchain_anthropic.chat_models"


class _ComoOpenAI:
    """Rechaza el modo estricto, como el plan de aceptacion con diccionarios libres."""

    def __init__(self) -> None:
        self.formatos: list[dict[str, Any]] = []

    def bind(self, response_format):
        self.formatos.append(response_format)

        def responder():
            if response_format["json_schema"]["strict"]:
                raise RuntimeError("Error code: 400 - Invalid schema for response_format")
            return AIMessage(content=[{"type": "text", "text": '{"numero": 7, "palabra": "x"}'}])

        return _Ejecutable(responder)


_ComoOpenAI.__module__ = "langchain_openai.chat_models.base"


def test_si_anthropic_rechaza_el_esquema_se_usa_tool_calling_y_se_recuerda() -> None:
    llm = _ComoAnthropic()

    _, primero = invocar_estructurado(llm, Sonda, "u")
    _, segundo = invocar_estructurado(llm, Sonda, "u")

    assert (primero, segundo) == ("function_calling", "function_calling")
    # El 400 solo se paga una vez por proceso.
    assert llm.pedidos == ["json_schema", "function_calling", "function_calling"]


def test_si_openai_rechaza_el_modo_estricto_se_repite_sin_el() -> None:
    llm = _ComoOpenAI()

    resultado = invoke_once(Sonda, "s", "u", LayerName.CIM, PAQUETE, llm=llm)

    assert resultado.metodo == "json_schema_no_estricto"
    assert resultado.candidate == {"numero": 7, "palabra": "x"}
    assert [f["json_schema"]["strict"] for f in llm.formatos] == [True, False]


def test_un_esquema_con_diccionarios_libres_no_usa_la_salida_estricta() -> None:
    """Anthropic cierra el objeto libre y el modelo solo puede devolverlo vacio."""
    from agents.editor_agent import PropuestaEditor
    from schemas.layers.aceptacion import PlanAceptacion
    from schemas.layers.pim import PIMArtifact

    assert tiene_diccionarios_libres(PlanAceptacion)
    assert tiene_diccionarios_libres(PropuestaEditor)
    assert not tiene_diccionarios_libres(PIMArtifact)
    assert not tiene_diccionarios_libres(Sonda)
    assert metodo_de_salida(_ComoAnthropic(), PlanAceptacion) == "function_calling"
    assert metodo_de_salida(_ComoAnthropic(), Sonda) == "json_schema"
    assert invocar_estructurado(_ComoOpenAI(), PlanAceptacion, "u")[1] == "json_schema_no_estricto"


def test_openai_recibe_el_esquema_como_diccionario_estricto() -> None:
    """Con la clase Pydantic, el SDK validaria dentro de la llamada sin el contexto del Micro-QA."""
    formato = _formato_openai(Sonda, estricto=True)

    assert formato["json_schema"]["strict"] is True
    assert formato["json_schema"]["schema"]["additionalProperties"] is False
    assert sorted(formato["json_schema"]["schema"]["required"]) == ["numero", "palabra"]


def test_un_error_que_no_es_del_esquema_no_cambia_de_metodo() -> None:
    class Limitado(_ComoAnthropic):
        def with_structured_output(self, esquema, include_raw=False, method="function_calling", **kwargs):
            self.pedidos.append(method)
            return _Ejecutable(lambda: (_ for _ in ()).throw(RuntimeError("Error code: 429 - rate limit")))

    Limitado.__module__ = "langchain_anthropic.chat_models"
    resultado = invoke_once(Sonda, "s", "u", LayerName.CIM, PAQUETE, llm=Limitado())

    assert resultado.transport_error and "429" in resultado.transport_error


def test_una_respuesta_sin_la_herramienta_no_es_un_fallo_de_transporte() -> None:
    """Con razonamiento, Claude puede responder sin llamar a la herramienta del esquema."""
    from langchain_core.exceptions import OutputParserException

    class SinHerramienta:
        def with_structured_output(self, esquema, include_raw=False, **kwargs):
            return _Ejecutable(lambda: (_ for _ in ()).throw(OutputParserException("sin tool calls")))

    resultado = invoke_once(Sonda, "s", "u", LayerName.CIM, PAQUETE, llm=SinHerramienta())

    assert resultado.transport_error is None
    assert resultado.candidate is None
    assert resultado.parsing_error == PAQUETE.diagnostico(
        "sin_objeto", razon="la respuesta no uso la herramienta del esquema"
    )


# --------------------------------------------------------------------------
# Factory: el catalogo declara como se invoca cada modelo
# --------------------------------------------------------------------------


def test_un_modelo_de_claude_del_catalogo_no_hereda_la_temperatura() -> None:
    """Sonnet 5.5 rechaza `temperature`: el catalogo la declara null y fija el esfuerzo."""
    llm = get_llm("anthropic", "claude-sonnet-5-5")

    assert llm.temperature is None
    assert llm.reasoning_effort == "medium"
    assert llm.default_request_timeout == 600


def test_el_modelo_por_defecto_de_anthropic_es_el_actual() -> None:
    assert get_llm("anthropic").model == "claude-sonnet-5-5"


def test_deepseek_conserva_la_temperatura_cero() -> None:
    assert get_llm("deepseek", "deepseek-flash").temperature == 0.0


def test_una_temperatura_explicita_manda_sobre_el_catalogo() -> None:
    assert get_llm("deepseek", "deepseek-flash", temperature=0.7).temperature == 0.7


# --------------------------------------------------------------------------
# D3: fallo de transporte en el grafo
# --------------------------------------------------------------------------


class _EstructuradoConCaida(EstructuradoSimulado):
    """Lanza un error de red en la invocacion indicada; las demas responden."""

    def __init__(self, esquema, respuestas, caida: int) -> None:
        super().__init__(esquema, respuestas)
        self.caida = caida

    def invoke(self, mensajes, *args, **kwargs):
        if len(self.invocaciones) + 1 == self.caida:
            self.invocaciones.append(mensajes)
            raise RuntimeError("503 Service Unavailable")
        return super().invoke(mensajes, *args, **kwargs)


class _LLMConCaida(LLMSimulado):
    def __init__(self, respuestas, caida: int) -> None:
        super().__init__(respuestas)
        self.caida = caida

    def with_structured_output(self, esquema, include_raw=False, **kwargs):
        if self.estructurado is None:
            self.estructurado = _EstructuradoConCaida(esquema, self.respuestas, self.caida)
        return self.estructurado


def test_tras_un_fallo_de_transporte_se_repara_el_rechazo_anterior() -> None:
    """Intento 1 rechazado, intento 2 sin respuesta: el 3 repara lo del 1."""
    rechazado = _cim_con_actor_inexistente()
    llm = _LLMConCaida([rechazado, rechazado, cim_valido()], caida=2)

    final, _ = _ejecutar([], llm=llm)

    tercero = llm.invocaciones[2][-1].content
    assert tercero.startswith("[CIM:reparacion]")
    assert "warehouse_keeper" in tercero
    assert "Esta fue tu respuesta anterior" in tercero
    assert final["status"] is RunStatus.COMPLETED
    assert final["attempts"]["CIM"] == 3


def test_un_fallo_de_transporte_en_el_primer_intento_deja_una_peticion_limpia() -> None:
    llm = _LLMConCaida([cim_valido(), cim_valido()], caida=1)

    final, _ = _ejecutar([], llm=llm)

    segundo = llm.invocaciones[1][-1].content
    assert not segundo.startswith("[CIM:reparacion]")
    assert final["status"] is RunStatus.COMPLETED


# --------------------------------------------------------------------------
# D4: tokens de cache
# --------------------------------------------------------------------------


def test_el_acumulado_de_la_capa_conserva_los_tokens_de_cache() -> None:
    previo = {"PIM": {"input": 100, "output": 10, "total": 110, "cache_read": 40}}

    acumulado = _acumular_tokens(
        previo, LayerName.PIM, {"input": 50, "output": 5, "total": 55, "cache_read": 30}
    )

    assert acumulado["PIM"] == {"input": 150, "output": 15, "total": 165, "cache_read": 70}
    assert previo["PIM"]["cache_read"] == 40
