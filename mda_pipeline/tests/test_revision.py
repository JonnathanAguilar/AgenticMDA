"""Pruebas de la revision humana entre fases (ADR-019), sin red."""

from __future__ import annotations

import copy
import dataclasses
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agents.prompts import paquete_generico
from config.settings import get_settings
from graph.nodes import ENCABEZADO_COMENTARIOS_REVISOR, MARCA_REVISION_HUMANA
from graph.pipeline import (
    _cim_spec,
    build_graph,
    build_layer_registry,
    reanudar_pipeline,
    run_pipeline,
    validar_artefacto,
)
from graph.revision import diferencias
from schemas.layers.cim import contexto_cim, ensamblar_cim
from schemas.state import EventType, LayerName, RunStatus
from services import state_repository
from tests.dobles import LLMPorCapa, LLMSimulado
from tests.fixtures.artefactos import (
    arq_valido,
    cuerpos_validos,
    patrones_valido,
    pim_valido,
    psm_valido,
    requisitos_validos,
)
from tests.test_api import RepositorioEnMemoria
from tests.test_cim_schema import cim_valido

RUN = "run-revision"


@pytest.fixture
def repo(monkeypatch: pytest.MonkeyPatch, tmp_path) -> RepositorioEnMemoria:
    repositorio = RepositorioEnMemoria()
    for nombre in (
        "create_run", "update_run_status", "append_event", "save_artifact", "save_metrics",
        "get_events_after", "get_run_summary", "get_artifact", "list_runs",
        "set_revision_pendiente", "append_revision", "save_original_artifact",
        "get_artifacts", "get_original_artifact",
    ):
        monkeypatch.setattr(state_repository, nombre, getattr(repositorio, nombre))
    monkeypatch.setattr(get_settings(), "generated_output_dir", str(tmp_path))
    repositorio.create_run(RUN, "requisitos de prueba")
    return repositorio


def _cim_invalido() -> dict[str, Any]:
    datos = cim_valido()
    datos["historias_usuario"][0]["actor"] = "warehouse_keeper"
    return datos


def _solo_cim() -> list[Any]:
    """Solo la capa CIM, con la lista aprobada fija en lugar de la capa REQUISITOS."""
    lista = requisitos_validos()
    return [
        dataclasses.replace(
            _cim_spec(paquete_generico(LayerName.CIM)),
            build_context=lambda state: contexto_cim(lista),
            ensamblar=lambda state, negocio: ensamblar_cim(negocio, lista),
        )
    ]


def _cuatro_capas() -> LLMPorCapa:
    return LLMPorCapa(
        {
            "CIMArtifact": [cim_valido()],
            "PIMArtifact": [pim_valido()],
            "DecisionArquitectonica": [arq_valido()],
            "DecisionPatrones": [patrones_valido()],
            "PSMArtifact": [psm_valido()],
            "CuerposDeOperaciones": [cuerpos_validos()],
        }
    )


class Sesion:
    """Una ejecucion con revision humana: arranca, se suspende y se reanuda."""

    def __init__(self, motor: Any, registro: list[Any]) -> None:
        self.motor = motor
        self.registro = registro
        self.saver = InMemorySaver()

    def arrancar(self) -> dict[str, Any]:
        return run_pipeline(
            "requisitos de prueba",
            run_id=RUN,
            llm=self.motor,
            registro=self.registro,
            checkpointer=self.saver,
            persistir=False,
            revision_humana=True,
        )

    def decidir(self, **respuesta: Any) -> dict[str, Any]:
        return reanudar_pipeline(
            RUN, respuesta, checkpointer=self.saver, llm=self.motor, registro=self.registro
        )


# --------------------------------------------------------------------------
# Topologia
# --------------------------------------------------------------------------


def test_sin_revision_el_grafo_no_cambia() -> None:
    """El modo automatico es exactamente el grafo anterior: los experimentos no cambian."""
    nodos = set(build_graph(registro=build_layer_registry(macro_qa=True)).nodes)
    assert not any(nodo.endswith("_revision") for nodo in nodos)


def test_con_revision_cada_capa_reparable_tiene_su_nodo() -> None:
    nodos = set(
        build_graph(registro=build_layer_registry(macro_qa=True), revision_humana=True).nodes
    )
    assert {"cim_revision", "pim_revision", "psm_revision", "code_revision"} <= nodos
    # La Macro-QA es un informe terminal (ADR-012): no se revisa.
    assert "docker_revision" not in nodos


def test_la_revision_exige_checkpointer() -> None:
    with pytest.raises(ValueError, match="checkpointer"):
        run_pipeline(
            "requisitos", registro=_solo_cim(), persistir=False, revision_humana=True
        )


# --------------------------------------------------------------------------
# Suspension y aprobacion
# --------------------------------------------------------------------------


def test_la_ejecucion_se_suspende_tras_aprobar_el_micro_qa(repo: RepositorioEnMemoria) -> None:
    final = Sesion(LLMSimulado([cim_valido()]), _solo_cim()).arrancar()

    assert final["status"] is RunStatus.WAITING_REVIEW
    assert final["cim"] is not None
    documento = repo.runs[RUN]
    assert documento["status"] == RunStatus.WAITING_REVIEW.value
    assert documento["revision_pendiente"]["capa"] == "CIM"
    assert documento["revision_pendiente"]["solicitada_en"]
    assert EventType.REVIEW_REQUESTED.value in repo.tipos(RUN)


def test_aprobar_todas_las_capas_completa_la_ejecucion(repo: RepositorioEnMemoria) -> None:
    sesion = Sesion(_cuatro_capas(), build_layer_registry(macro_qa=False))

    final = sesion.arrancar()
    revisadas = []
    while final["status"] is RunStatus.WAITING_REVIEW:
        revisadas.append(repo.runs[RUN]["revision_pendiente"]["capa"])
        final = sesion.decidir(decision="aprobar")

    assert revisadas == ["REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "PSM", "CODE"]
    assert final["status"] is RunStatus.COMPLETED
    assert [r["decision"] for r in final["revisiones"]] == ["aprobar"] * 7
    assert len(repo.runs[RUN]["revisiones"]) == 7


def test_la_revision_no_suma_latencia_al_motor(repo: RepositorioEnMemoria) -> None:
    sesion = Sesion(LLMSimulado([cim_valido()]), _solo_cim())
    antes = sesion.arrancar()["timings"]
    despues = sesion.decidir(decision="aprobar")["timings"]
    assert despues == antes


# --------------------------------------------------------------------------
# Edicion
# --------------------------------------------------------------------------


def test_una_edicion_valida_reemplaza_el_artefacto(repo: RepositorioEnMemoria) -> None:
    sesion = Sesion(LLMSimulado([cim_valido()]), _solo_cim())
    sesion.arrancar()

    editado = cim_valido()
    editado["glosario"][1]["definicion"] = "Articulo en venta, con precio y existencias."
    final = sesion.decidir(decision="editar", artefacto=editado, comentario="precisar")

    assert final["status"] is RunStatus.COMPLETED
    assert final["cim"]["glosario"][1]["definicion"].startswith("Articulo en venta")
    revision = final["revisiones"][0]
    assert revision["decision"] == "editar"
    assert revision["cambios"] == [
        {"ruta": "glosario[identificador=product].definicion", "tipo": "modificado"}
    ]
    # El generado se conserva: contra el se miden los cambios del revisor.
    assert repo.runs[RUN]["artefactos_originales"]["CIM"] == cim_valido()
    assert repo.runs[RUN]["artifacts"]["CIM"]["glosario"][1] == editado["glosario"][1]


def test_una_edicion_invalida_no_avanza(repo: RepositorioEnMemoria) -> None:
    """Un humano no puede introducir un artefacto que el Micro-QA rechazaria."""
    sesion = Sesion(LLMSimulado([cim_valido()]), _solo_cim())
    sesion.arrancar()

    final = sesion.decidir(decision="editar", artefacto=_cim_invalido())

    assert final["status"] is RunStatus.WAITING_REVIEW
    assert final["cim"] == cim_valido()
    pendiente = repo.runs[RUN]["revision_pendiente"]
    assert "warehouse_keeper" in pendiente["errores"]

    # Tras el rechazo, la revision sigue abierta y admite otra decision.
    final = sesion.decidir(decision="aprobar")
    assert final["status"] is RunStatus.COMPLETED


def test_una_decision_desconocida_vuelve_a_esperar(repo: RepositorioEnMemoria) -> None:
    sesion = Sesion(LLMSimulado([cim_valido()]), _solo_cim())
    sesion.arrancar()
    final = sesion.decidir(decision="publicar")
    assert final["status"] is RunStatus.WAITING_REVIEW
    assert "Decision desconocida" in repo.runs[RUN]["revision_pendiente"]["errores"]


def test_validar_artefacto_usa_el_contexto_de_la_ejecucion() -> None:
    """La API valida una edicion del PIM contra el CIM aprobado de la ejecucion."""
    valido, errores = validar_artefacto(LayerName.PIM, pim_valido(), {"CIM": cim_valido()})
    assert valido is not None and errores is None

    pim = pim_valido()
    pim["entidades"][0]["identificador"] = "inexistente"
    valido, errores = validar_artefacto(LayerName.PIM, pim, {"CIM": cim_valido()})
    assert valido is None and errores


# --------------------------------------------------------------------------
# Regeneracion
# --------------------------------------------------------------------------


def test_regenerar_devuelve_el_comentario_al_agente(repo: RepositorioEnMemoria) -> None:
    motor = LLMSimulado([cim_valido(), cim_valido()])
    sesion = Sesion(motor, _solo_cim())
    sesion.arrancar()

    final = sesion.decidir(decision="regenerar", comentario="Falta el actor proveedor")

    assert final["status"] is RunStatus.WAITING_REVIEW
    assert final["attempts"]["CIM"] == 2
    assert final["regeneraciones"] == {"CIM": 1}
    peticion = motor.invocaciones[1][-1].content
    assert MARCA_REVISION_HUMANA in peticion
    assert "Falta el actor proveedor" in peticion
    # En las capas de modelo a modelo viaja el artefacto rechazado, para conservarlo.
    assert '"identificador": "store_clerk"' in peticion

    inicio = [e for e in repo.eventos if e["type"] == EventType.REPAIR_ATTEMPT.value][-1]
    assert inicio["detail"] == {"origen": "revision_humana"}


def test_regenerar_puede_partir_de_una_edicion(repo: RepositorioEnMemoria) -> None:
    """Borrar un actor y pedir que el agente ajuste el resto (caso real de la revisión)."""
    motor = LLMSimulado([cim_valido(), cim_valido()])
    sesion = Sesion(motor, _solo_cim())
    sesion.arrancar()

    editado = cim_valido()
    editado["actores"] = [a for a in editado["actores"] if a["identificador"] != "store_clerk"]
    final = sesion.decidir(
        decision="regenerar", artefacto=editado, comentario="Atiendo yo solo la tienda"
    )

    assert final["status"] is RunStatus.WAITING_REVIEW
    peticion = motor.invocaciones[1][-1].content
    assert "parte de SU version" in peticion
    # El agente recibe la versión del revisor, sin el actor que borró.
    assert '"identificador": "store_owner"' in peticion
    assert '"identificador": "store_clerk"' not in peticion.split("```json")[1]
    revision = final["revisiones"][0]
    assert revision["partio_de_edicion"] is True
    assert revision["cambios"] == [{"ruta": "actores[identificador=store_clerk]", "tipo": "eliminado"}]


def test_regenerar_sin_edicion_no_marca_partida(repo: RepositorioEnMemoria) -> None:
    sesion = Sesion(LLMSimulado([cim_valido(), cim_valido()]), _solo_cim())
    sesion.arrancar()
    final = sesion.decidir(decision="regenerar", artefacto=cim_valido(), comentario="otra")
    assert final["revisiones"][0]["partio_de_edicion"] is False


def test_el_pedido_del_revisor_sobrevive_a_los_rechazos_del_micro_qa(
    repo: RepositorioEnMemoria,
) -> None:
    """Si la regeneracion no valida, las reparaciones siguen recibiendo el pedido (R2-F1)."""
    respuestas = [cim_valido(), _cim_invalido(), _cim_invalido(), cim_valido()]
    motor = LLMSimulado(copy.deepcopy(respuestas))
    sesion = Sesion(motor, _solo_cim())
    sesion.arrancar()

    final = sesion.decidir(decision="regenerar", comentario="Falta el actor proveedor")

    assert final["status"] is RunStatus.WAITING_REVIEW
    assert final["comentarios_revisor"] == {"CIM": ["Falta el actor proveedor"]}
    # Invocaciones: generacion, regeneracion (rechazada), dos reparaciones.
    for reparacion in motor.invocaciones[2:4]:
        peticion = reparacion[-1].content
        assert ENCABEZADO_COMENTARIOS_REVISOR in peticion
        assert "Falta el actor proveedor" in peticion
    reparaciones = [e for e in repo.eventos if e["type"] == EventType.REPAIR_ATTEMPT.value]
    assert reparaciones[-1]["detail"] == {"con_comentario_revisor": True}

    # Aprobar cierra el pedido: no se arrastra a la capa siguiente ni a otra revision.
    final = sesion.decidir(decision="aprobar")
    assert final["comentarios_revisor"] == {}


def test_una_reparacion_sin_pedidos_no_cambia(repo: RepositorioEnMemoria) -> None:
    motor = LLMSimulado([_cim_invalido(), cim_valido()])
    Sesion(motor, _solo_cim()).arrancar()
    assert ENCABEZADO_COMENTARIOS_REVISOR not in motor.invocaciones[1][-1].content


def test_regenerar_no_consume_la_cota_de_autocorreccion(repo: RepositorioEnMemoria) -> None:
    """Tres intentos antes de la revision y dos reparaciones despues: no aborta."""
    cota = get_settings().max_self_healing_attempts
    assert cota == 3
    respuestas = [_cim_invalido(), _cim_invalido(), cim_valido()] * 2
    sesion = Sesion(LLMSimulado(copy.deepcopy(respuestas)), _solo_cim())
    assert sesion.arrancar()["attempts"]["CIM"] == 3

    final = sesion.decidir(decision="regenerar", comentario="otra redaccion")

    assert final["status"] is RunStatus.WAITING_REVIEW
    assert final["attempts"]["CIM"] == 6
    assert final["intentos_base"] == {"CIM": 3}


# --------------------------------------------------------------------------
# Diferencias
# --------------------------------------------------------------------------


def test_diferencias_identifica_elementos_por_su_clave() -> None:
    antes = {"entidades": [{"identificador": "a", "x": 1}, {"identificador": "b", "x": 2}]}
    despues = {"entidades": [{"identificador": "b", "x": 3}, {"identificador": "c", "x": 1}]}
    assert diferencias(antes, despues) == [
        {"ruta": "entidades[identificador=a]", "tipo": "eliminado"},
        {"ruta": "entidades[identificador=b].x", "tipo": "modificado"},
        {"ruta": "entidades[identificador=c]", "tipo": "agregado"},
    ]


def test_diferencias_sin_clave_compara_por_posicion() -> None:
    assert diferencias({"l": [1, 2]}, {"l": [1, 3, 4]}) == [
        {"ruta": "l[1]", "tipo": "modificado"},
        {"ruta": "l[2]", "tipo": "agregado"},
    ]


def test_sin_cambios_no_hay_diferencias() -> None:
    assert diferencias(cim_valido(), cim_valido()) == []
