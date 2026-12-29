"""M4 (ADR-042): la Macro-QA devuelve al CODE los cuerpos del LLM que fallan en ejecucion."""

from __future__ import annotations

from typing import Any

import pytest

from agents.code_agent import puntos_de_extension, repartir_reparacion
from graph.pipeline import build_pipeline
from schemas.layers.docker import (
    Atribucion,
    ClasificacionSonda,
    MotivoRechazo,
    ResultadoSonda,
    VerificacionPostcondicion,
    metricas_de,
)
from schemas.state import EventType, RunStatus, initial_state
from services.reparacion_en_ejecucion import MARCA_EJECUCION, fallas_reparables, retroalimentacion
from services.vista_psm import psm_con_contratos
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

_RUTAS = {"OP-01": ("POST", "/sales", 201), "OP-02": ("DELETE", "/invoices/{invoice_number}", 200),
          "OP-03": ("GET", "/reports/daily", 200)}


def _sonda(operacion: str, obtenido: int | None, clase: ClasificacionSonda, **extra: Any) -> ResultadoSonda:
    metodo, ruta, esperado = _RUTAS[operacion]
    return ResultadoSonda(
        metodo=metodo, ruta=ruta, ruta_invocada=ruta, origen_pim=operacion,
        codigo_esperado=esperado, codigo_obtenido=obtenido, clasificacion=clase, segundos=0.1, **extra,
    )


def _conforme(operacion: str, **extra: Any) -> ResultadoSonda:
    return _sonda(operacion, _RUTAS[operacion][2], ClasificacionSonda.CONFORME, **extra)


def _500(operacion: str, atribucion: Atribucion = Atribucion.MODELO) -> ResultadoSonda:
    return _sonda(
        operacion, 500, ClasificacionSonda.ERROR_5XX, atribucion=atribucion,
        excepcion="ZeroDivisionError: division by zero",
        traza='File "/app/app/services/register_sale.py", line 12, in register_sale\nZeroDivisionError: division by zero',
        peticion={"product_lines": [{"product_id": 1, "quantity": 2}]},
    )


def _informe(sondas: list[ResultadoSonda]) -> dict[str, Any]:
    return {
        "veredicto": "evaluado",
        "nivel_alcanzado": 4 if all(s.clasificacion is ClasificacionSonda.CONFORME for s in sondas) else 3,
        "motivo": "prueba",
        "metricas": metricas_de(sondas).model_dump(),
        "sondas": [s.model_dump(mode="json") for s in sondas],
    }


def _code(origenes: dict[str, str]) -> dict[str, Any]:
    return {"cuerpos": [{"operacion": op, "nombre": f"op_{op[-2:]}", "origen": o} for op, o in origenes.items()]}


_TODO_LLM = _code({"OP-01": "llm", "OP-02": "llm", "OP-03": "llm"})


# --------------------------------------------------------------------------
# Que se repara
# --------------------------------------------------------------------------


def test_se_repara_el_5xx_de_un_cuerpo_del_llm() -> None:
    informe = _informe([_500("OP-01"), _conforme("OP-02"), _conforme("OP-03")])

    (falla,) = fallas_reparables(informe, _TODO_LLM)

    assert falla.operacion == "OP-01"
    assert falla.peticion == {"product_lines": [{"product_id": 1, "quantity": 2}]}
    assert "ZeroDivisionError" in (falla.traza or "")


def test_no_se_repara_lo_que_no_escribio_el_llm() -> None:
    """Lo derivado y lo de plantilla son deterministas: repetirlos da lo mismo."""
    code = _code({"OP-01": "ocl", "OP-02": "plantilla", "OP-03": "llm"})
    informe = _informe([_500("OP-01", Atribucion.DERIVADO), _500("OP-02", Atribucion.PLANTILLA),
                        _500("OP-03", Atribucion.PLANTILLA)])

    assert fallas_reparables(informe, code) == []


def test_no_se_repara_un_rechazo_trazado_a_una_regla_ni_una_sonda_sin_dependencia() -> None:
    informe = _informe([
        _sonda("OP-01", 422, ClasificacionSonda.RECHAZO_REGLA, traza_regla="OP-01, precondicion 1",
               motivo_rechazo=MotivoRechazo.REGLA_NEGOCIO),
        _sonda("OP-02", 422, ClasificacionSonda.RECHAZO_CONTRATO, motivo_rechazo=MotivoRechazo.CONTRATO),
        _sonda("OP-03", None, ClasificacionSonda.SIN_DEPENDENCIA, dependencia_faltante="invoices.id"),
    ])

    assert fallas_reparables(informe, _TODO_LLM) == []


def test_un_422_sin_traza_y_un_exito_que_incumple_su_contrato_se_reparan() -> None:
    incumplida = VerificacionPostcondicion(indice=0, texto="El stock baja.", ocl="self.stock = self.stock@pre - q", cumple=False)
    informe = _informe([
        _sonda("OP-01", 422, ClasificacionSonda.RECHAZO_NO_TRAZABLE, motivo_rechazo=MotivoRechazo.REGLA_NEGOCIO),
        _conforme("OP-02", postcondiciones=[incumplida]),
        _conforme("OP-03"),
    ])

    fallas = fallas_reparables(informe, _TODO_LLM)

    assert [f.operacion for f in fallas] == ["OP-01", "OP-02"]
    texto = retroalimentacion(fallas, 1)
    assert "no corresponde a ninguna precondicion" in texto
    assert "self.stock = self.stock@pre - q" in texto


def test_la_retroalimentacion_hace_que_el_c3_pida_solo_los_cuerpos_que_fallaron() -> None:
    psm = psm_con_contratos(psm_valido(), pim_valido())
    puntos = puntos_de_extension(psm)
    previos = {p.identificador: {"origen_pim": p.identificador, "codigo": "..."} for p in puntos}
    texto = retroalimentacion(fallas_reparables(_informe([_500("OP-01"), _conforme("OP-02")]), _TODO_LLM), 1)

    pedir, conservados = repartir_reparacion(texto, puntos, previos)

    assert texto.startswith(MARCA_EJECUCION)
    assert pedir == {"OP-01"}
    assert {c["origen_pim"] for c in conservados} == {p.identificador for p in puntos} - {"OP-01"}


# --------------------------------------------------------------------------
# En el grafo
# --------------------------------------------------------------------------


def _motor() -> LLMPorCapa:
    return LLMPorCapa({
        "CIMArtifact": [cim_valido()],
        "PIMArtifact": [pim_valido()],
        "DecisionArquitectonica": [arq_valido()],
        "DecisionPatrones": [patrones_valido()],
        "PSMArtifact": [psm_valido()],
        "CuerposDeOperaciones": [cuerpos_validos()],
    })


def _correr(motor: LLMPorCapa) -> tuple[dict[str, Any], list[str]]:
    pipeline = build_pipeline(llm=motor)
    estado = initial_state("requisitos de prueba")
    estado["run_id"] = ""
    estado["requisitos"] = requisitos_validos()
    visitados: list[str] = []
    final: dict[str, Any] = {}
    for modo, dato in pipeline.stream(estado, config={"recursion_limit": 150}, stream_mode=["updates", "values"]):
        if modo == "updates":
            visitados.extend(dato.keys())
        else:
            final = dato
    return final, visitados


class _MacroQA:
    """Devuelve un informe por ronda y registra el plan que recibio cada una."""

    def __init__(self, informes: list[dict[str, Any]]) -> None:
        self.informes = informes
        self.planes: list[Any] = []

    def __call__(self, state: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        self.planes.append(kwargs.get("plan_previo"))
        if kwargs.get("plan_previo") is None and kwargs.get("al_planificar"):
            kwargs["al_planificar"]({"plan": "de la primera ronda"})
        return self.informes[min(len(self.planes), len(self.informes)) - 1]


def test_un_500_del_llm_vuelve_al_code_y_la_segunda_ronda_queda_conforme(monkeypatch: pytest.MonkeyPatch) -> None:
    import agents.qa_agent as qa

    macro = _MacroQA([
        _informe([_500("OP-01"), _conforme("OP-02"), _conforme("OP-03")]),
        _informe([_conforme("OP-01"), _conforme("OP-02"), _conforme("OP-03")]),
    ])
    monkeypatch.setattr(qa, "ejecutar_macro_qa", macro)
    motor = _motor()

    final, visitados = _correr(motor)

    assert final["status"] is RunStatus.COMPLETED
    assert visitados.count("code_agente") == 2 and visitados.count("docker_agente") == 2
    # La segunda ronda reutiliza el plan de aceptacion de la primera.
    assert macro.planes == [None, {"plan": "de la primera ronda"}]

    segunda = motor.invocaciones_de("CuerposDeOperaciones")[1][-1].content
    assert MARCA_EJECUCION in segunda and "OP-01" in segunda and "ZeroDivisionError" in segunda
    regenerados = [
        e["detail"].get("regenerados") for e in final["events"]
        if e["type"] == EventType.GENERATION_FINISHED.value and e.get("layer") == "CODE"
    ]
    assert regenerados[-1] == ["OP-01"]

    rondas = final["rondas_en_ejecucion"]
    assert [r["tasa_real"] for r in rondas] == [round(2 / 3, 4), 1.0]
    assert [r["operacion"] for r in rondas[0]["reparables"]] == ["OP-01"]
    assert rondas[1]["reparables"] == []
    assert final["docker_report"]["nivel_alcanzado"] == 4


def test_la_cota_corta_las_rondas_aunque_el_cuerpo_siga_fallando(monkeypatch: pytest.MonkeyPatch) -> None:
    import agents.qa_agent as qa

    monkeypatch.setattr(qa, "ejecutar_macro_qa", _MacroQA([_informe([_500("OP-01"), _conforme("OP-02")])]))

    final, visitados = _correr(_motor())

    # Una ronda inicial y dos reparaciones (MAX_REPARACIONES_EN_EJECUCION=2).
    assert visitados.count("docker_agente") == 3 and visitados.count("code_agente") == 3
    assert final["status"] is RunStatus.COMPLETED
    assert len(final["rondas_en_ejecucion"]) == 3


def test_con_la_cota_en_cero_la_macro_qa_solo_informa(monkeypatch: pytest.MonkeyPatch) -> None:
    import agents.qa_agent as qa
    from config.settings import get_settings

    monkeypatch.setattr(get_settings(), "max_reparaciones_en_ejecucion", 0)
    monkeypatch.setattr(qa, "ejecutar_macro_qa", _MacroQA([_informe([_500("OP-01"), _conforme("OP-02")])]))

    final, visitados = _correr(_motor())

    assert visitados.count("code_agente") == 1
    assert final["rondas_en_ejecucion"][0]["reparables"][0]["operacion"] == "OP-01"


def test_la_traza_lleva_el_detalle_de_la_excepcion_y_solo_los_marcos_del_proyecto() -> None:
    """Sin la linea del campo, el agente reparo a ciegas dos rondas (regresion de M4)."""
    from agents.qa_agent import extracto_de_traza

    log = (
        "ERROR:    Exception in ASGI application\n"
        "Traceback (most recent call last):\n"
        '  File "/usr/local/lib/python3.12/site-packages/fastapi/routing.py", line 301, in app\n'
        "    raw_response = await run_endpoint_function(\n"
        '  File "/app/app/routers/material.py", line 103, in list_idle_materials_endpoint\n'
        "    return [ListIdleMaterialsSalida(**elemento) for elemento in resultado]\n"
        "pydantic_core._pydantic_core.ValidationError: 1 validation error for ListIdleMaterialsSalida\n"
        "average_cost\n"
        "  Field required [type=missing, input_value={'material_id': 1}, input_type=dict]\n"
        "    For further information visit https://errors.pydantic.dev/2.11/v/missing\n"
        'INFO:     172.18.0.1:5 - "GET /x HTTP/1.1" 500 Internal Server Error\n'
    )

    traza = extracto_de_traza(log) or ""

    assert "average_cost" in traza and "Field required" in traza
    assert "fastapi/routing.py" not in traza and "For further information" not in traza
    assert traza.startswith('File "/app/app/routers/material.py"')
