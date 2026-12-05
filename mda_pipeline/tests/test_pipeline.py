"""Pruebas del grafo de estado y de la arista ciclica."""

from __future__ import annotations

import copy
import json
import os
from typing import Any

import pytest

from agents.prompts import paquete_generico
from graph.pipeline import _cim_spec, build_pipeline, run_pipeline
from graph.router import ABORTAR, AVANZAR, REPARAR
from schemas.layers.psm import EstiloArquitectonico, PilaTecnologica
from schemas.layers.pim import PIMArtifact
from schemas.state import EventType, LayerName, RunStatus, initial_state
from tests.dobles import TOKENS_POR_INTENTO, LLMPorCapa, LLMQueFalla, LLMSimulado
from tests.fixtures import cargar_caso
from tests.fixtures.artefactos import (
    arq_valido,
    cuerpos_validos,
    patrones_valido,
    pim_valido,
    psm_valido,
    requisitos_validos,
)
from tests.test_cim_schema import cim_valido


def _cim_con_actor_inexistente() -> dict[str, Any]:
    datos = cim_valido()
    datos["historias_usuario"][0]["actor"] = "warehouse_keeper"
    return datos


def _cim_con_termino_inexistente() -> dict[str, Any]:
    datos = cim_valido()
    datos["reglas_negocio"][0]["terminos_glosario"] = ["tax_rate"]
    return datos


def _correr(motor: Any, registro: list[Any] | None) -> tuple[dict[str, Any], list[str]]:
    """Ejecuta el grafo y devuelve (estado final, secuencia de nodos visitados)."""
    pipeline = build_pipeline(llm=motor, registro=registro)

    estado = initial_state("requisitos de prueba")
    # run_id vacio desactiva la persistencia en Atlas: la suite no debe escribir.
    estado["run_id"] = ""
    # La lista aprobada del primer paso, para los registros que empiezan en el CIM. Si
    # el registro incluye REQUISITOS, esa capa la reemplaza.
    estado["requisitos"] = requisitos_validos()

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


def _ejecutar(
    respuestas: list[dict[str, Any]], llm: Any | None = None
) -> tuple[dict[str, Any], list[str]]:
    """Ejecuta el grafo con SOLO la capa CIM registrada."""
    motor = llm if llm is not None else LLMSimulado(respuestas)
    return _correr(motor, registro=[_cim_spec(paquete_generico(LayerName.CIM))])


# --------------------------------------------------------------------------
# Topologia
# --------------------------------------------------------------------------


def test_cada_capa_tiene_su_arista_ciclica() -> None:
    """El bucle debe ser una arista del grafo, no codigo de control."""
    grafo = build_pipeline().get_graph()
    aristas = {(a.source, a.target, a.data) for a in grafo.edges}

    for capa in ("cim", "pim", "code"):
        assert (f"{capa}_qa", f"{capa}_agente", REPARAR) in aristas
        assert (f"{capa}_agente", f"{capa}_qa", None) in aristas


def test_el_psm_se_deriva_sin_arista_ciclica() -> None:
    """Repetir una transformacion determinista da lo mismo: no hay bucle (ADR-029)."""
    aristas = {(a.source, a.target, a.data) for a in build_pipeline().get_graph().edges}
    assert ("psm_agente", "psm_qa", None) in aristas
    assert not any(o == "psm_qa" and d == "psm_agente" for o, d, _ in aristas)


def test_el_grafo_es_unidireccional() -> None:
    """Ninguna arista puede retroceder a una capa anterior."""
    orden = {"cim": 0, "pim": 1, "psm": 2, "code": 3, "docker": 4}
    grafo = build_pipeline().get_graph()
    # M4 (ADR-042): la unica excepcion. La Macro-QA devuelve al CODE su propia salida
    # verificada en ejecucion; no reabre la entrada de ninguna capa.
    excepcion = ("docker_qa", "code_agente")

    for arista in grafo.edges:
        if (arista.source, arista.target) == excepcion:
            continue
        capa_origen = arista.source.split("_")[0]
        capa_destino = arista.target.split("_")[0]
        if capa_origen in orden and capa_destino in orden:
            assert orden[capa_destino] >= orden[capa_origen], (
                f"La arista {arista.source} -> {arista.target} retrocede a una "
                "capa anterior, lo que rompe la unidireccionalidad."
            )


def test_las_aristas_de_avance_encadenan_las_capas() -> None:
    """El orden del registro define el encadenamiento, sin declararlo a mano."""
    aristas = {
        (a.source, a.target) for a in build_pipeline().get_graph().edges if a.data == AVANZAR
    }

    assert ("cim_qa", "pim_agente") in aristas
    assert ("pim_qa", "arq_agente") in aristas
    # M1: ARQ y PATRONES marcan el PIM; el PSM es la ultima capa antes del codigo.
    assert ("arq_qa", "patrones_agente") in aristas
    assert ("patrones_qa", "psm_agente") in aristas
    assert ("psm_qa", "code_agente") in aristas
    assert ("code_qa", "docker_agente") in aristas
    # Solo la ultima capa registrada conduce al cierre.
    assert ("docker_qa", "finalizar") in aristas
    assert ("code_qa", "finalizar") not in aristas


def test_el_grafo_tiene_los_nodos_esperados() -> None:
    nodos = set(build_pipeline().get_graph().nodes)

    # Generacion y validacion son nodos distintos por capa: es lo que permite que
    # el bucle sea una arista entre ellos.
    esperados = {
        f"{capa}_{sufijo}"
        for capa in ("cim", "pim", "psm", "code", "docker")
        for sufijo in ("agente", "qa")
    }
    assert esperados | {"finalizar", "abortar"} <= nodos


def test_el_grafo_se_exporta_como_diagrama() -> None:
    """El diagrama de la tesis se genera del codigo, no se dibuja aparte."""
    mermaid = build_pipeline().get_graph().draw_mermaid()

    assert "cim_agente" in mermaid
    assert "cim_qa" in mermaid
    assert "reparar" in mermaid


# --------------------------------------------------------------------------
# Recorrido del ciclo
# --------------------------------------------------------------------------


def test_artefacto_valido_no_recorre_el_ciclo() -> None:
    final, visitados = _ejecutar([cim_valido()])

    assert visitados == ["cim_agente", "cim_qa", "finalizar"]
    assert final["status"] is RunStatus.COMPLETED
    assert final["cim"]["dominio"]


def test_una_reparacion_recorre_el_ciclo_una_vez() -> None:
    """Caso central de la fase: el flujo vuelve al nodo generador."""
    final, visitados = _ejecutar([_cim_con_actor_inexistente(), cim_valido()])

    assert visitados == ["cim_agente", "cim_qa", "cim_agente", "cim_qa", "finalizar"]
    assert final["status"] is RunStatus.COMPLETED
    assert final["cim"] is not None


def test_dos_reparaciones_recorren_el_ciclo_dos_veces() -> None:
    final, visitados = _ejecutar(
        [_cim_con_actor_inexistente(), _cim_con_termino_inexistente(), cim_valido()]
    )

    assert visitados.count("cim_agente") == 3
    assert visitados.count("cim_qa") == 3
    assert visitados[-1] == "finalizar"
    assert final["status"] is RunStatus.COMPLETED


def test_agotar_la_cota_conduce_al_nodo_abortar() -> None:
    """El ciclo se corta en la cota y el resultado es EXHAUSTED, no FAILED."""
    final, visitados = _ejecutar([_cim_con_actor_inexistente()])

    assert visitados.count("cim_agente") == 3  # cota por defecto
    assert visitados[-1] == ABORTAR
    assert "finalizar" not in visitados
    assert final["status"] is RunStatus.EXHAUSTED
    assert final.get("cim") is None


# --------------------------------------------------------------------------
# Estado y metricas acumuladas a traves del ciclo
# --------------------------------------------------------------------------


def test_los_intentos_se_contabilizan_por_capa() -> None:
    final, _ = _ejecutar([_cim_con_actor_inexistente(), cim_valido()])

    assert final["attempts"] == {LayerName.CIM.value: 2}


def test_los_tokens_se_acumulan_a_traves_del_ciclo() -> None:
    """El costo de la reparacion debe quedar imputado a la capa."""
    final, _ = _ejecutar([_cim_con_actor_inexistente(), cim_valido()])

    consumo = final["token_usage"][LayerName.CIM.value]
    assert consumo["total"] == TOKENS_POR_INTENTO["total"] * 2
    assert consumo["input"] == TOKENS_POR_INTENTO["input"] * 2


def test_los_errores_de_validacion_se_acumulan() -> None:
    """Es la metrica cruda de consistencia iterativa del Objetivo 1."""
    final, _ = _ejecutar(
        [_cim_con_actor_inexistente(), _cim_con_termino_inexistente(), cim_valido()]
    )

    errores = final["validation_errors"]
    assert len(errores) == 2
    assert "warehouse_keeper" in errores[0]
    assert "tax_rate" in errores[1]


def test_la_bitacora_registra_la_secuencia_del_ciclo() -> None:
    """Los eventos deben permitir reconstruir el bucle a posteriori."""
    final, _ = _ejecutar([_cim_con_actor_inexistente(), cim_valido()])

    tipos = [evento["type"] for evento in final["events"]]
    assert tipos == [
        # El inicio se emite antes de invocar al modelo y el costo de la llamada
        # llega aparte, al terminar (Fase 7): el stream ve la capa trabajando.
        EventType.LAYER_STARTED.value,
        EventType.GENERATION_FINISHED.value,
        EventType.VALIDATION_FAILED.value,
        # El segundo intento se distingue del primero: es una reparacion.
        EventType.REPAIR_ATTEMPT.value,
        EventType.GENERATION_FINISHED.value,
        EventType.LAYER_COMPLETED.value,
        EventType.RUN_COMPLETED.value,
    ]


def test_el_inicio_no_lleva_costo_y_la_generacion_si() -> None:
    """Los tokens solo existen despues de la llamada: viajan en su propio evento."""
    final, _ = _ejecutar([cim_valido()])

    inicio, fin = final["events"][0], final["events"][1]
    assert inicio["type"] == EventType.LAYER_STARTED.value
    assert inicio["detail"] == {}
    assert fin["type"] == EventType.GENERATION_FINISHED.value
    assert fin["detail"]["tokens"]["total"] == TOKENS_POR_INTENTO["total"]


def test_el_evento_de_rechazo_conserva_la_salida_cruda() -> None:
    """La salida rechazada es la evidencia de la alucinacion estructural."""
    final, _ = _ejecutar([_cim_con_actor_inexistente(), cim_valido()])

    rechazo = next(
        e for e in final["events"] if e["type"] == EventType.VALIDATION_FAILED.value
    )
    assert "warehouse_keeper" in rechazo["detail"]["salida_cruda"]
    assert "warehouse_keeper" in rechazo["detail"]["errores"]


def test_la_retroalimentacion_se_limpia_al_aprobar() -> None:
    """Un feedback residual haria que la capa siguiente creyera estar reparando."""
    final, _ = _ejecutar([_cim_con_actor_inexistente(), cim_valido()])

    assert final["feedback"] is None
    assert final["is_valid"] is True
    # El candidato ya fue promovido a artefacto.
    assert final["pending_output"] is None


def test_la_reparacion_reinyecta_el_error_en_el_nodo_generador() -> None:
    """Verifica el traspaso de feedback entre nodos a traves del estado."""
    llm = LLMSimulado([_cim_con_actor_inexistente(), cim_valido()])
    _ejecutar([], llm=llm)

    segundo_intento = llm.invocaciones[1][-1].content
    assert segundo_intento.startswith("[CIM:reparacion]")
    assert "warehouse_keeper" in segundo_intento


def test_la_reparacion_adjunta_la_respuesta_rechazada() -> None:
    """Sin su respuesta anterior, el modelo la rehace desde cero y cada intento trae
    errores nuevos en lugar de corregir el vigente (ADR-028)."""
    rechazado = _cim_con_actor_inexistente()
    llm = LLMSimulado([rechazado, cim_valido()])
    _ejecutar([], llm=llm)

    primero = llm.invocaciones[0][-1].content
    segundo = llm.invocaciones[1][-1].content
    adjunto = segundo.split("Esta fue tu respuesta anterior", 1)[1]
    # El valor erroneo viaja dentro del JSON adjunto (el error lo cita con comillas
    # simples; el JSON, con dobles), junto con lo que si era correcto.
    assert '"warehouse_keeper"' in adjunto
    assert json.dumps(rechazado["dominio"], ensure_ascii=False) in adjunto
    # El primer intento no tiene nada que corregir.
    assert "respuesta anterior" not in primero


# --------------------------------------------------------------------------
# Encadenamiento de las cuatro capas
# --------------------------------------------------------------------------


def _motor_de_cuatro_capas(**sobrescritos: list[dict[str, Any]]) -> LLMPorCapa:
    """Motor que alimenta las cuatro capas con artefactos coherentes entre si."""
    respuestas = {
        "CIMArtifact": [cim_valido()],
        "PIMArtifact": [pim_valido()],
        "DecisionArquitectonica": [arq_valido()],
        "DecisionPatrones": [patrones_valido()],
        "PSMArtifact": [psm_valido()],
        "CuerposDeOperaciones": [cuerpos_validos()],
    }
    respuestas.update(sobrescritos)
    return LLMPorCapa(respuestas)


def test_el_pipeline_completo_recorre_las_cuatro_capas() -> None:
    final, visitados = _correr(_motor_de_cuatro_capas(), registro=None)

    assert visitados == [
        "requisitos_agente",
        "requisitos_qa",
        "cim_agente",
        "cim_qa",
        "pim_agente",
        "pim_qa",
        "arq_agente",
        "arq_qa",
        # M1: PATRONES marca el PIM antes de la transformacion al PSM.
        "patrones_agente",
        "patrones_qa",
        "psm_agente",
        "psm_qa",
        "code_agente",
        "code_qa",
        "docker_agente",
        "docker_qa",
        "finalizar",
    ]
    assert final["status"] is RunStatus.COMPLETED
    assert final["cim"] is not None
    assert final["pim"] is not None
    assert final["psm"] is not None
    assert final["code"] is not None


def test_cada_capa_usa_el_motor_que_se_le_asigna() -> None:
    """La asignacion heterogenea del Objetivo 3: un motor por agente."""
    from graph.pipeline import build_layer_registry, modelos_por_capa, run_pipeline

    general = _motor_de_cuatro_capas()
    solo_pim = LLMPorCapa({"PIMArtifact": [pim_valido()]})
    solo_code = LLMPorCapa({"CuerposDeOperaciones": [cuerpos_validos()]})

    final = run_pipeline(
        cargar_caso("facturacion_tienda"),
        llm=general,
        llms={LayerName.PIM: solo_pim, LayerName.CODE: solo_code},
        persistir=False,
        registro=build_layer_registry(macro_qa=False),
    )

    assert final["status"] is RunStatus.COMPLETED
    assert solo_pim.intentos_de("PIMArtifact") == 1
    assert solo_code.intentos_de("CuerposDeOperaciones") == 1
    # El motor general solo atendio las capas que no tienen asignacion propia.
    assert general.intentos_de("CIMArtifact") == 1
    # El PSM se deriva sin LLM (ADR-029): ningun motor lo atiende.
    assert general.intentos_de("PSMArtifact") == 0
    assert general.intentos_de("PIMArtifact") == 0
    assert general.intentos_de("CuerposDeOperaciones") == 0
    assert modelos_por_capa({LayerName.PIM: solo_pim}) == {"PIM": "LLMPorCapa"}


def test_la_capa_de_codigo_expone_el_mapa_de_archivos() -> None:
    """`generated_files` es la vista plana que la Fase 6 y el streaming consumen."""
    final, _ = _correr(_motor_de_cuatro_capas(), registro=None)

    archivos = final["generated_files"]
    assert "app/main.py" in archivos
    assert "sql/schema.sql" in archivos
    # Una funcion de servicio por operacion del PIM.
    for nombre in ("register_sale", "void_invoice", "summarize_daily_sales"):
        assert f"def {nombre}(" in archivos[f"app/services/{nombre}.py"]


def test_el_esqueleto_es_la_mayor_parte_del_codigo_generado() -> None:
    """Cifra que sostiene la justificacion de Jinja2 del ADR-001."""
    final, _ = _correr(_motor_de_cuatro_capas(), registro=None)

    origenes = [archivo["origen"] for archivo in final["code"]["archivos"]]
    de_plantilla = origenes.count("plantilla")
    mixtos = origenes.count("mixto")

    assert mixtos == 3  # una por operacion del PIM
    assert de_plantilla > mixtos


def test_una_reparacion_intermedia_no_reejecuta_las_capas_anteriores() -> None:
    """Consecuencia directa de la unidireccionalidad."""
    pim_malo = copy.deepcopy(pim_valido())
    pim_malo["entidades"][2]["identificador"] = "supplier"
    pim_malo["relaciones"][0]["destino"] = "supplier"

    motor = _motor_de_cuatro_capas(PIMArtifact=[pim_malo, pim_valido()])
    final, visitados = _correr(motor, registro=None)

    assert visitados == [
        "requisitos_agente",
        "requisitos_qa",
        "cim_agente",
        "cim_qa",
        "pim_agente",
        "pim_qa",
        "pim_agente",  # <-- arista ciclica del PIM
        "pim_qa",
        "arq_agente",
        "arq_qa",
        # M1: PATRONES marca el PIM antes de la transformacion al PSM.
        "patrones_agente",
        "patrones_qa",
        "psm_agente",
        "psm_qa",
        "code_agente",
        "code_qa",
        "docker_agente",
        "docker_qa",
        "finalizar",
    ]
    # El CIM se genero una sola vez.
    assert motor.intentos_de("CIMArtifact") == 1
    assert motor.intentos_de("PIMArtifact") == 2
    assert final["status"] is RunStatus.COMPLETED


def test_la_cota_se_consume_por_capa() -> None:
    """Una capa que repara no reduce la cuota de las siguientes."""
    pim_malo = copy.deepcopy(pim_valido())
    pim_malo["operaciones"][0]["entidad_propietaria"] = "supplier"
    cuerpos_malos = copy.deepcopy(cuerpos_validos())
    cuerpos_malos["cuerpos"] = cuerpos_malos["cuerpos"][:1]

    motor = _motor_de_cuatro_capas(
        PIMArtifact=[pim_malo, pim_valido()],
        CuerposDeOperaciones=[cuerpos_malos, cuerpos_validos()],
    )
    final, _ = _correr(motor, registro=None)

    assert final["attempts"] == {
        "REQUISITOS": 1, "CIM": 1, "PIM": 2, "ARQ": 1, "PSM": 1, "PATRONES": 1, "CODE": 2, "DOCKER": 1
    }
    assert final["status"] is RunStatus.COMPLETED


def test_el_artefacto_aprobado_es_inmutable() -> None:
    """Prueba directa de la unidireccionalidad a nivel de datos."""
    cim_esperado = cim_valido()
    # El Micro-QA normaliza el PIM (condiciones como {texto, ocl}, ADR-022): lo aprobado
    # es esa forma, y ninguna capa posterior debe cambiarla.
    pim_esperado = PIMArtifact.model_validate(pim_valido()).model_dump(mode="json")

    final, _ = _correr(_motor_de_cuatro_capas(), registro=None)

    from services.transformaciones.cim_a_pim import desensamblar_pim
    from services.transformaciones.crud import completar_crud

    assert final["cim"] == cim_esperado
    # El PIM guardado es el completo (M1): lo del modelo, intacto, mas lo derivado del CIM
    # y el CRUD de los catalogos (reunion 03), que solo agrega operaciones.
    guardado = desensamblar_pim(final["pim"])
    assert guardado == completar_crud(pim_esperado, cim_esperado)
    assert guardado["operaciones"][: len(pim_esperado["operaciones"])] == pim_esperado["operaciones"]


def test_el_contexto_de_validacion_llega_a_la_capa_siguiente() -> None:
    """Sin el CIM en el contexto, el PIM no podria detectar una entidad inventada."""
    pim_malo = copy.deepcopy(pim_valido())
    pim_malo["entidades"][0]["identificador"] = "warehouse"
    for relacion in pim_malo["relaciones"]:
        if relacion["origen"] == "invoice":
            relacion["origen"] = "warehouse"
    for operacion in pim_malo["operaciones"]:
        operacion["entidad_propietaria"] = "warehouse"

    final, visitados = _correr(
        _motor_de_cuatro_capas(PIMArtifact=[pim_malo]), registro=None
    )

    assert visitados[-1] == ABORTAR
    assert final.get("psm") is None
    # El rechazo cita el termino ausente y las alternativas del glosario del CIM.
    assert any("warehouse" in error for error in final["validation_errors"])


def test_una_capa_intermedia_que_agota_la_cota_detiene_el_pipeline() -> None:
    """Las capas posteriores no se ejecutan si una anterior no produjo artefacto."""
    pim_malo = copy.deepcopy(pim_valido())
    pim_malo["relaciones"][0]["destino"] = "supplier"

    motor = _motor_de_cuatro_capas(PIMArtifact=[pim_malo])
    final, visitados = _correr(motor, registro=None)

    assert visitados[-1] == ABORTAR
    assert "psm_agente" not in visitados
    assert motor.intentos_de("PSMArtifact") == 0
    assert final["status"] is RunStatus.EXHAUSTED
    # El CIM aprobado se conserva: el resultado parcial es analizable.
    assert final["cim"] is not None
    assert final.get("psm") is None


def test_las_metricas_se_imputan_a_la_capa_correspondiente() -> None:
    pim_malo = copy.deepcopy(pim_valido())
    pim_malo["relaciones"][0]["destino"] = "supplier"

    final, _ = _correr(
        _motor_de_cuatro_capas(PIMArtifact=[pim_malo, pim_valido()]), registro=None
    )

    consumo = final["token_usage"]
    assert consumo["CIM"]["total"] == TOKENS_POR_INTENTO["total"]
    # El PIM consumio dos intentos: el fallido y la reparacion.
    assert consumo["PIM"]["total"] == TOKENS_POR_INTENTO["total"] * 2
    # El PSM se deriva sin LLM (ADR-029): no consume tokens.
    assert "PSM" not in consumo


def test_la_bitacora_distingue_las_capas() -> None:
    final, _ = _correr(_motor_de_cuatro_capas(), registro=None)

    capas = [evento["layer"] for evento in final["events"] if evento["layer"]]
    # Tres eventos por capa con modelo y dos en DOCKER (sin etapas, con run_id vacio).
    assert capas == (
        ["REQUISITOS"] * 3 + ["CIM"] * 3 + ["PIM"] * 3 + ["ARQ"] * 3 + ["PATRONES"] * 3 + ["PSM"] * 3 + ["CODE"] * 3 + ["DOCKER"] * 2
    )


# --------------------------------------------------------------------------
# Defecto de configuracion: un fallo que no es del modelo ni de la entrada
# --------------------------------------------------------------------------


def _sin_plantillas(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deja el registro apuntando a un directorio de plantillas inexistente."""
    from services import m2t_service

    monkeypatch.setitem(
        m2t_service.REGISTRO_PLANTILLAS,
        (PilaTecnologica.FASTAPI_POSTGRESQL, EstiloArquitectonico.POR_CAPAS),
        "directorio_que_no_existe",
    )


def test_una_plantilla_ausente_se_clasifica_como_defecto_de_configuracion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tercer diagnostico terminal, introducido en la Fase 5."""
    _sin_plantillas(monkeypatch)

    final, visitados = _correr(_motor_de_cuatro_capas(), registro=None)

    assert visitados[-1] == ABORTAR
    assert final["status"] is RunStatus.CONFIG_DEFECT
    assert final["status"] is not RunStatus.EXHAUSTED
    assert any("DEFECTO_DE_PLANTILLA" in e for e in final["validation_errors"])
    # Las tres capas anteriores si produjeron su artefacto: el defecto es local.
    assert final["psm"] is not None
    assert final.get("code") is None


def test_un_defecto_de_plantilla_no_consume_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """El esqueleto se renderiza ANTES de llamar al proveedor, a proposito."""
    _sin_plantillas(monkeypatch)

    motor = _motor_de_cuatro_capas()
    final, _ = _correr(motor, registro=None)

    assert final["token_usage"].get("CODE") is None
    assert motor.intentos_de("CuerposDeOperaciones") == 0


# --------------------------------------------------------------------------
# Capa DOCKER: terminal por diseno (ADR-012)
# --------------------------------------------------------------------------


def test_la_capa_docker_no_tiene_arista_ciclica() -> None:
    """Informe, no puerta: nada que reparar sin retroceder a la capa de codigo."""
    aristas = {(a.source, a.target) for a in build_pipeline().get_graph().edges}

    assert ("docker_qa", "docker_agente") not in aristas
    assert ("docker_qa", "finalizar") in aristas
    assert ("docker_qa", "abortar") in aristas


def test_la_topologia_completa_tiene_seis_aristas_ciclicas() -> None:
    """Una por capa con modelo: REQUISITOS, CIM, PIM, ARQ, PATRONES y CODE (el PSM no, ADR-029)."""
    grafo = build_pipeline().get_graph()

    assert len(grafo.nodes) == 20
    # 33 hasta M3, mas la arista de la Macro-QA al CODE (M4, ADR-042).
    assert len(grafo.edges) == 34
    assert sum(1 for a in grafo.edges if a.data == REPARAR) == 6
    assert [(a.source, a.target) for a in grafo.edges if a.data == "reparar_en_ejecucion"] == [
        ("docker_qa", "code_agente")
    ]


def test_desactivar_la_macro_qa_retira_la_capa_del_grafo() -> None:
    from graph.pipeline import build_layer_registry

    registro = build_layer_registry(macro_qa=False)
    nodos = set(build_pipeline(registro=registro).get_graph().nodes)

    assert "docker_agente" not in nodos
    aristas = {(a.source, a.target) for a in build_pipeline(registro=registro).get_graph().edges}
    assert ("code_qa", "finalizar") in aristas


def test_los_flags_de_experimento_retiran_arq_y_patrones() -> None:
    """C0: sin ARQ el PSM sigue al PIM con el estilo configurado; sin PATRONES, el CODE."""
    from graph.pipeline import build_layer_registry, estilo_elegido

    completo = [c.layer for c in build_layer_registry(macro_qa=False)]
    assert LayerName.ARQ in completo and LayerName.PATRONES in completo

    registro = build_layer_registry(macro_qa=False, omitir_arq=True, omitir_patrones=True)
    assert [c.layer for c in registro] == [
        LayerName.REQUISITOS, LayerName.CIM, LayerName.PIM, LayerName.PSM, LayerName.CODE,
    ]
    aristas = {(a.source, a.target) for a in build_pipeline(registro=registro).get_graph().edges}
    assert ("pim_qa", "psm_agente") in aristas
    assert ("psm_qa", "code_agente") in aristas
    assert estilo_elegido({}) is EstiloArquitectonico.POR_CAPAS


def test_los_flags_de_experimento_se_leen_de_la_configuracion(monkeypatch: pytest.MonkeyPatch) -> None:
    from config.settings import get_settings
    from graph.pipeline import build_layer_registry

    monkeypatch.setattr(get_settings(), "omitir_arq", True)
    monkeypatch.setattr(get_settings(), "omitir_patrones", True)
    capas = [c.layer for c in build_layer_registry(macro_qa=False)]
    assert LayerName.ARQ not in capas and LayerName.PATRONES not in capas


def test_un_experimento_sin_arq_ni_patrones_se_completa_por_capas() -> None:
    from graph.pipeline import build_layer_registry

    registro = build_layer_registry(macro_qa=False, omitir_arq=True, omitir_patrones=True)[1:]
    final, visitados = _correr(_motor_de_cuatro_capas(), registro=registro)

    assert final["status"] is RunStatus.COMPLETED
    assert "arq_agente" not in visitados and "patrones_agente" not in visitados
    assert final["psm"]["estilo_arquitectonico"] == EstiloArquitectonico.POR_CAPAS.value
    assert final.get("patrones") is None


def test_sin_run_id_la_macro_qa_se_omite_y_la_ejecucion_se_completa() -> None:
    final, _ = _correr(_motor_de_cuatro_capas(), registro=None)

    assert final["status"] is RunStatus.COMPLETED
    assert final["docker_report"]["veredicto"] == "omitido"
    # La capa no consume tokens: no invoca a ningun modelo.
    assert "DOCKER" not in final["token_usage"]
    assert "DOCKER" in final["timings"]


def test_el_cierre_incluye_el_veredicto_de_la_macro_qa() -> None:
    final, _ = _correr(_motor_de_cuatro_capas(), registro=None)

    cierre = final["events"][-1]
    assert cierre["type"] == EventType.RUN_COMPLETED.value
    assert cierre["detail"]["macro_qa"]["veredicto"] == "omitido"


def test_una_macro_qa_con_fallos_no_impide_completar(monkeypatch: pytest.MonkeyPatch) -> None:
    """El informe registra el fallo; la ejecucion no retrocede ni aborta."""
    import agents.qa_agent as qa

    informe = {
        "veredicto": "ddl_fallido",
        "nivel_alcanzado": 2,
        "motivo": "PostgreSQL rechazo el DDL.",
        "metricas": {
            "rutas_totales": 0, "conformes": 0, "codigo_inesperado": 0,
            "rechazos_4xx": 0, "errores_5xx": 0, "sin_respuesta": 0,
            "tasa_conformidad": 0.0,
        },
    }
    monkeypatch.setattr(qa, "ejecutar_macro_qa", lambda *a, **k: informe)

    motor = _motor_de_cuatro_capas()
    final, visitados = _correr(motor, registro=None)

    assert final["status"] is RunStatus.COMPLETED
    assert final["docker_report"]["veredicto"] == "ddl_fallido"
    assert visitados.count("code_agente") == 1  # sin retroceso
    assert motor.intentos_de("CuerposDeOperaciones") == 1


def test_un_defecto_de_la_macro_qa_es_defecto_de_configuracion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un informe lo produce el prototipo: si falla, no es culpa del motor evaluado."""
    import agents.qa_agent as qa

    def explotar(*_: Any, **__: Any) -> dict[str, Any]:
        raise RuntimeError("fallo inesperado del prototipo")

    monkeypatch.setattr(qa, "ejecutar_macro_qa", explotar)

    final, visitados = _correr(_motor_de_cuatro_capas(), registro=None)

    assert visitados[-3:] == ["docker_agente", "docker_qa", ABORTAR]
    assert final["status"] is RunStatus.CONFIG_DEFECT
    # Una sola vez: la capa no tiene reintentos.
    assert final["attempts"]["DOCKER"] == 1
    # El codigo aprobado se conserva.
    assert final["code"] is not None


def test_un_informe_que_no_cumple_su_esquema_es_defecto_de_configuracion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import agents.qa_agent as qa

    monkeypatch.setattr(
        qa, "ejecutar_macro_qa", lambda *a, **k: {"veredicto": "evaluado", "nivel_alcanzado": 9}
    )

    final, _ = _correr(_motor_de_cuatro_capas(), registro=None)

    assert final["status"] is RunStatus.CONFIG_DEFECT
    assert final.get("docker_report") is None


# --------------------------------------------------------------------------
# Fallos de transporte
# --------------------------------------------------------------------------


def test_fallo_de_transporte_agota_la_cota_y_aborta() -> None:
    """Sin salida del modelo no hay nada que reparar, pero el ciclo se recorre."""
    llm = LLMQueFalla("500 Internal Server Error")
    final, visitados = _ejecutar([], llm=llm)

    assert llm.llamadas == 3
    assert visitados[-1] == ABORTAR
    assert final["status"] is RunStatus.EXHAUSTED


# --------------------------------------------------------------------------
# Validacion de entradas
# --------------------------------------------------------------------------


def test_requisitos_vacios_se_rechazan_antes_de_construir_el_grafo() -> None:
    with pytest.raises(ValueError, match="no pueden estar vacios"):
        run_pipeline("   ", persistir=False)


def test_registro_de_capas_vacio_se_rechaza() -> None:
    from graph.pipeline import build_graph

    with pytest.raises(ValueError, match="no puede estar vacio"):
        build_graph(registro=[])


# --------------------------------------------------------------------------
# Integracion con el LLM real
# --------------------------------------------------------------------------

requiere_llm = pytest.mark.skipif(
    os.getenv("RUN_LLM_TESTS") != "1",
    reason="Prueba con LLM real: exportar RUN_LLM_TESTS=1 para ejecutarla.",
)


@requiere_llm
def test_pipeline_real_produce_las_cuatro_capas() -> None:
    final = run_pipeline(cargar_caso("facturacion_tienda"), persistir=False)

    assert final["status"] is RunStatus.COMPLETED, final["validation_errors"]
    for capa in (LayerName.CIM, LayerName.PIM, LayerName.PSM, LayerName.CODE):
        assert final[capa.value.lower()] is not None
        assert final["token_usage"][capa.value]["total"] > 0


@requiere_llm
def test_el_codigo_real_generado_compila() -> None:
    """Comprobacion independiente del Micro-QA."""
    import ast

    final = run_pipeline(cargar_caso("facturacion_tienda"), persistir=False)
    assert final["status"] is RunStatus.COMPLETED, final["validation_errors"]

    archivos = final["generated_files"]
    modulos = [ruta for ruta in archivos if ruta.endswith(".py")]
    assert len(modulos) >= 10

    for ruta in modulos:
        compile(ast.parse(archivos[ruta]), filename=ruta, mode="exec")


@requiere_llm
def test_la_cadena_real_llega_hasta_la_funcion_de_servicio() -> None:
    """Prolonga la cadena de la Fase 4 un eslabon mas, hasta el codigo."""
    final = run_pipeline(cargar_caso("facturacion_tienda"), persistir=False)
    assert final["status"] is RunStatus.COMPLETED, final["validation_errors"]

    pim, archivos = final["pim"], final["generated_files"]

    for operacion in pim["operaciones"]:
        ruta = f"app/services/{operacion['nombre']}.py"
        assert ruta in archivos, f"{operacion['identificador']} sin modulo de servicio"
        contenido = archivos[ruta]
        assert f"def {operacion['nombre']}(" in contenido
        # El encabezado que la plantilla genera cita la historia de origen, de modo
        # que el archivo es autotrazable sin consultar los artefactos.
        assert operacion["origen_cim"] in contenido


@requiere_llm
def test_el_esqueleto_domina_el_codigo_real_generado() -> None:
    """Cifra de la tesis: cuanto del codigo es transformacion y cuanto inferencia."""
    final = run_pipeline(cargar_caso("facturacion_tienda"), persistir=False)
    assert final["status"] is RunStatus.COMPLETED, final["validation_errors"]

    origenes = [archivo["origen"] for archivo in final["code"]["archivos"]]
    assert origenes.count("mixto") == len(final["pim"]["operaciones"])
    assert origenes.count("plantilla") > origenes.count("mixto")


@requiere_llm
def test_la_cadena_de_trazabilidad_real_es_recorrible() -> None:
    """Verifica de extremo a extremo la cadena historia -> operacion -> ruta."""
    final = run_pipeline(cargar_caso("simple_tienda_barrio"), persistir=False)
    assert final["status"] is RunStatus.COMPLETED, final["validation_errors"]

    cim, pim, psm = final["cim"], final["pim"], final["psm"]

    historias = {h["identificador"] for h in cim["historias_usuario"]}
    terminos = {t["identificador"] for t in cim["glosario"]}
    entidades = {e["identificador"] for e in pim["entidades"]}
    operaciones = {o["identificador"] for o in pim["operaciones"]}

    # Toda entidad proviene del glosario; toda historia origina una operacion.
    assert entidades <= terminos
    assert {o["origen_cim"] for o in pim["operaciones"]} == historias

    # Toda entidad se materializa y toda operacion se expone.
    assert {t["origen_pim"] for t in psm["tablas"]} == entidades
    assert {r["origen_pim"] for r in psm["rutas"]} == operaciones

    # La cadena completa es recorrible para cada historia del negocio.
    origen_por_operacion = {o["identificador"]: o["origen_cim"] for o in pim["operaciones"]}
    historias_con_ruta = {origen_por_operacion[r["origen_pim"]] for r in psm["rutas"]}
    assert historias_con_ruta == historias


@requiere_llm
def test_pipeline_real_cuenta_los_rechazos_y_las_reparaciones() -> None:
    """Con llamadas reales, las metricas del bucle de autocorreccion son coherentes."""
    final = run_pipeline(cargar_caso("simple_tienda_barrio"), persistir=False)

    intentos = final["attempts"]
    assert intentos[LayerName.CIM.value] >= 1

    # Los rechazos se acumulan en todas las capas.
    reparaciones = sum(consumidos - 1 for consumidos in intentos.values())
    rechazos = len(final["validation_errors"])

    if final["status"] is RunStatus.COMPLETED:
        assert rechazos == reparaciones
    else:
        # Al abortar, el ultimo intento tambien dejo su rechazo registrado.
        assert rechazos >= reparaciones


# --------------------------------------------------------------------------
# Lotes de logs de la Macro-QA
# --------------------------------------------------------------------------


def _lotes(**kwargs: Any):
    from graph.nodes import LotesDeLog

    publicados: list[tuple[str, list[str]]] = []
    return LotesDeLog(lambda etapa, lineas: publicados.append((etapa, lineas)), **kwargs), publicados


def test_los_logs_se_publican_por_lotes_y_no_por_linea() -> None:
    lotes, publicados = _lotes(maximo_lote=3, intervalo_s=60)
    for i in range(7):
        lotes.agregar("construccion", f"linea {i}")

    assert [len(l) for _, l in publicados] == [3, 3]
    lotes.vaciar("construccion")
    assert publicados[-1] == ("construccion", ["linea 6"])


def test_los_logs_recortan_lineas_largas_y_truncan_la_etapa() -> None:
    lotes, publicados = _lotes(maximo_lote=1000, maximo_por_etapa=3, longitud_linea=10)
    for _ in range(6):
        lotes.agregar("construccion", "x" * 50)
    lotes.vaciar_todo()

    lineas = publicados[0][1]
    assert len(lineas) == 4  # tres lineas y la marca de truncado
    assert lineas[0] == "x" * 10 + " [...]"
    assert "truncada" in lineas[-1]


def test_los_logs_no_entran_en_los_eventos_del_estado(monkeypatch: pytest.MonkeyPatch) -> None:
    """Observabilidad transitoria: solo van a Atlas, no a las metricas."""
    import agents.qa_agent as qa
    from schemas.layers.docker import NombreEtapa

    informe_base: dict[str, Any] = {
        "veredicto": "omitido",
        "nivel_alcanzado": 0,
        "motivo": "prueba",
        "metricas": {
            "rutas_totales": 0, "conformes": 0, "codigo_inesperado": 0,
            "rechazos_4xx": 0, "errores_5xx": 0, "sin_respuesta": 0, "tasa_conformidad": 0.0,
        },
    }

    def falsa(estado, notificar=None, notificar_log=None, **_):
        for i in range(5):
            notificar_log(NombreEtapa.CONSTRUCCION, f"paso {i}")
        return informe_base

    monkeypatch.setattr(qa, "ejecutar_macro_qa", falsa)
    final, _ = _correr(_motor_de_cuatro_capas(), registro=None)

    assert final["status"] is RunStatus.COMPLETED
    assert not any(e["type"] == EventType.MACRO_QA_LOG.value for e in final["events"])


def test_los_logs_descartan_las_lineas_vacias() -> None:
    lotes, publicados = _lotes()
    for linea in ("#1 building", "", "   ", "#2 done"):
        lotes.agregar("construccion", linea)
    lotes.vaciar_todo()

    assert publicados == [("construccion", ["#1 building", "#2 done"])]
