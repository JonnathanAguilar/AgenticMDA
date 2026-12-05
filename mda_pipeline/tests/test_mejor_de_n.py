"""M3 (ADR-041): mejor de N en el PIM con seleccion determinista y reparacion con historial."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import BaseModel

from agents.base import AttemptResult
from agents.pim_agent import PuntajePIM, puntaje_pim
from agents.seleccion import Candidato, contar_errores, elegir, mejor_de_n, variantes
from graph.pipeline import build_layer_registry, build_pipeline
from schemas.state import EventType, LayerName, initial_state
from tests.dobles import LLMPorCapa
from tests.fixtures.artefactos import (
    arq_valido,
    cim_valido,
    cuerpos_validos,
    patrones_valido,
    pim_valido,
    psm_valido,
    requisitos_validos,
)
from tests.test_cuerpos_m2 import pim_movimientos


@pytest.fixture
def tres_candidatos(monkeypatch: pytest.MonkeyPatch) -> None:
    from config.settings import get_settings

    monkeypatch.setattr(get_settings(), "candidatos_pim", 3)


def _llamada(candidato: dict[str, Any] | None = None, transporte: str | None = None) -> AttemptResult:
    return AttemptResult(candidate=candidato, transport_error=transporte)


# --------------------------------------------------------------------------
# La regla de seleccion
# --------------------------------------------------------------------------


def test_un_valido_gana_a_cualquier_rechazado() -> None:
    rechazado = Candidato(0, _llamada({}), feedback="- Campo 'x': falta")
    valido = Candidato(2, _llamada({}), artefacto={}, puntaje=PuntajePIM(True, 5, 0))

    assert elegir([rechazado, valido]) is valido


def test_entre_validos_gana_el_transformable_y_luego_el_de_menos_cuerpos_al_llm() -> None:
    no_transformable = Candidato(0, _llamada({}), artefacto={}, puntaje=PuntajePIM(False, 0, 9))
    con_dos = Candidato(1, _llamada({}), artefacto={}, puntaje=PuntajePIM(True, 2, 9))
    con_uno = Candidato(2, _llamada({}), artefacto={}, puntaje=PuntajePIM(True, 1, 0))

    assert elegir([no_transformable, con_dos, con_uno]) is con_uno


def test_a_igual_puntaje_gana_el_de_menor_indice() -> None:
    """El candidato 0 usa la temperatura configurada: con K=1 todo queda como antes."""
    primero = Candidato(0, _llamada({}), artefacto={}, puntaje=PuntajePIM(True, 1, 2))
    segundo = Candidato(1, _llamada({}), artefacto={}, puntaje=PuntajePIM(True, 1, 2))

    assert elegir([segundo, primero]) is primero


def test_entre_rechazados_gana_el_de_menos_errores_y_el_transporte_pierde() -> None:
    transporte = Candidato(0, _llamada(transporte="caida"))
    truncado = Candidato(1, _llamada(None), feedback="La respuesta se trunco.")
    dos_errores = Candidato(2, _llamada({}), feedback="- a\n- b")
    un_error = Candidato(3, _llamada({}), feedback="- a")

    assert elegir([transporte, truncado, dos_errores, un_error]) is un_error
    assert elegir([transporte, truncado]) is truncado
    assert contar_errores("- a\n- b\notra linea") == 2
    assert contar_errores("texto sin vinetas") == 1


class _MotorConTemperatura(BaseModel):
    temperature: float | None = None


def test_solo_se_copia_el_motor_que_fija_una_temperatura_menor() -> None:
    determinista = _MotorConTemperatura(temperature=0.0)
    motores = variantes(determinista, 3, 0.7)
    assert motores[0] is determinista
    assert [m.temperature for m in motores] == [0.0, 0.7, 0.7]

    # Los de razonamiento no fijan temperatura: ya muestrean y se usan tal cual.
    sin_temperatura = _MotorConTemperatura()
    assert all(m is sin_temperatura for m in variantes(sin_temperatura, 3, 0.7))


def test_la_ronda_suma_los_tokens_de_todos_y_tolera_un_fallo_de_transporte() -> None:
    def invocar(motor: Any, indice: int) -> AttemptResult:
        if indice == 1:
            return AttemptResult(transport_error="caida", token_usage={"input": 0, "output": 0, "total": 0})
        return AttemptResult(candidate={"n": indice}, token_usage={"input": 10, "output": 5, "total": 15})

    def validar(llamada: AttemptResult) -> tuple[dict[str, Any] | None, str | None]:
        return (llamada.candidate, None) if llamada.candidate["n"] == 2 else (None, "- malo")

    ronda, candidatos, elegido = mejor_de_n(3, invocar, validar, object(), 0.7)

    assert elegido.indice == 2
    assert ronda.candidate == {"n": 2}
    assert ronda.token_usage["total"] == 30
    assert [c.valido for c in candidatos] == [False, False, True]
    assert candidatos[1].resumen()["transporte"] is True


# --------------------------------------------------------------------------
# El puntaje del PIM
# --------------------------------------------------------------------------


def test_el_puntaje_cuenta_los_cuerpos_que_quedarian_para_el_llm() -> None:
    completo = puntaje_pim(pim_movimientos(), None)
    assert completo.como_dict() == {"transformable": True, "cuerpos_llm": 0, "reglas_formalizadas": 0}

    # La misma operacion con su postcondicion solo en texto ya no se compila.
    en_texto = copy.deepcopy(pim_movimientos())
    for condicion in en_texto["operaciones"][1]["postcondiciones"]:
        condicion["ocl"] = None
    assert puntaje_pim(en_texto, None).cuerpos_llm == 1
    assert completo.clave() > puntaje_pim(en_texto, None).clave()


def test_un_pim_que_no_se_transforma_en_psm_puntua_lo_peor() -> None:
    roto = copy.deepcopy(pim_valido())
    roto["entidades"][0]["atributos"] = []

    puntaje = puntaje_pim(roto, cim_valido())

    assert puntaje.transformable is False
    assert "PSMArtifact" in (puntaje.motivo or "")
    assert puntaje.clave() < puntaje_pim(pim_valido(), cim_valido()).clave()


def test_las_reglas_formalizadas_son_las_del_cim_que_tienen_invariante() -> None:
    pim = copy.deepcopy(pim_valido())
    regla = cim_valido()["reglas_negocio"][0]["identificador"]
    pim["entidades"][1]["invariantes"] = [
        {"origen_cim": regla, "texto": "La existencia nunca es negativa.", "ocl": "self.stock_quantity >= 0"},
        {"origen_cim": "RN-99", "texto": "Una regla que no existe.", "ocl": "self.unit_price >= 0"},
    ]

    assert puntaje_pim(pim, cim_valido()).reglas_formalizadas == 1


# --------------------------------------------------------------------------
# En el grafo
# --------------------------------------------------------------------------


def _pim_con_entidad_inventada() -> dict[str, Any]:
    datos = copy.deepcopy(pim_valido())
    datos["entidades"][2]["identificador"] = "supplier"
    datos["relaciones"][0]["destino"] = "supplier"
    return datos


def _pim_con_origen_inexistente() -> dict[str, Any]:
    datos = copy.deepcopy(pim_valido())
    datos["operaciones"][0]["otras_historias"] = ["HU-77"]
    return datos


def _ejecutar(pim_respuestas: list[dict[str, Any]]) -> tuple[dict[str, Any], LLMPorCapa]:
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
    pipeline = build_pipeline(llm=motor, registro=build_layer_registry(macro_qa=False))
    estado = initial_state("requisitos de prueba")
    estado["run_id"] = ""
    estado["requisitos"] = requisitos_validos()
    return pipeline.invoke(estado, config={"recursion_limit": 80}), motor


def _seleccion(final: dict[str, Any]) -> dict[str, Any]:
    eventos = [
        e for e in final["events"]
        if e["type"] == EventType.GENERATION_FINISHED.value and e.get("layer") == LayerName.PIM.value
    ]
    return eventos[0]["detail"]["seleccion"]


def test_el_primer_intento_genera_tres_y_aprueba_un_valido(tres_candidatos: None) -> None:
    final, motor = _ejecutar([_pim_con_entidad_inventada(), pim_valido()])

    assert final["pim"] is not None
    assert motor.intentos_de("PIMArtifact") == 3
    # Los tres candidatos son una ronda: un intento, con los tokens de los tres.
    assert final["attempts"]["PIM"] == 1
    assert final["token_usage"]["PIM"]["total"] == 450
    seleccion = _seleccion(final)
    assert [c["valido"] for c in seleccion["candidatos"]].count(True) == 2
    assert seleccion["candidatos"][seleccion["elegido"]]["valido"] is True


def test_cada_reparacion_es_otra_ronda_con_los_rechazos_anteriores(tres_candidatos: None) -> None:
    """Sin ningun valido en la primera ronda, el puntaje no llegaba a aplicarse (regresion c1)."""
    respuestas = [_pim_con_entidad_inventada()] * 3 + [_pim_con_origen_inexistente()] * 3 + [pim_valido()]
    final, motor = _ejecutar(respuestas)

    assert final["pim"] is not None
    # Tres candidatos por ronda; los de una reparacion corrigen al rechazado elegido.
    assert motor.intentos_de("PIMArtifact") == 9
    assert final["attempts"]["PIM"] == 3

    segunda = motor.invocaciones_de("PIMArtifact")[3][-1].content
    tercera = motor.invocaciones_de("PIMArtifact")[6][-1].content
    assert "supplier" in segunda and "intentos anteriores" not in segunda
    # La tercera corrige el origen inexistente sin olvidar que la entidad ya se corrigio.
    historial = tercera.index("Problemas que senalaron los intentos anteriores")
    assert tercera.index("HU-77") < historial < tercera.index("Estas entidades no corresponden")


def test_sin_grafo_el_agente_del_pim_elige_igual() -> None:
    """`generate_pim` (arnes del OE3, linea base) usa la misma ronda que el grafo."""
    from agents.pim_agent import generate_pim
    from agents.prompts import paquete_generico
    from tests.dobles import LLMSimulado

    motor = LLMSimulado([_pim_con_entidad_inventada(), pim_valido()])
    resultado = generate_pim(
        cim_valido(), llm=motor, candidatos=3, prompts=paquete_generico(LayerName.PIM)
    )

    assert resultado.is_valid and resultado.attempts == 1
    assert len(motor.invocaciones) == 3
    assert resultado.token_usage["total"] == 450
    assert len(resultado.seleccion["rondas"][0]["candidatos"]) == 3


def test_la_regeneracion_del_revisor_pide_un_solo_candidato(tres_candidatos: None) -> None:
    """El humano dijo que cambiar: no hay nada que elegir entre K versiones."""
    from graph.nodes import MARCA_REVISION_HUMANA, make_agent_node
    from graph.pipeline import build_layer_registry

    spec = next(s for s in build_layer_registry(macro_qa=False) if s.layer is LayerName.PIM)
    motor = LLMPorCapa({"PIMArtifact": [pim_valido()]})
    estado = initial_state("requisitos de prueba")
    estado.update(run_id="", cim=cim_valido(), feedback=f"{MARCA_REVISION_HUMANA} agrega el descuento")

    actualizacion = make_agent_node(spec, llm=motor)(estado)

    assert motor.intentos_de("PIMArtifact") == 1
    assert "seleccion" not in actualizacion["events"][1]["detail"]


def test_aprobar_la_capa_vacia_el_historial(tres_candidatos: None) -> None:
    final, _ = _ejecutar([_pim_con_entidad_inventada()] * 3 + [pim_valido()])

    assert final["pim"] is not None
    assert final["historial_rechazos"] == []
