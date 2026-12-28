"""Arma el grafo del pipeline y lo ejecuta.

Registra las capas en orden (`build_layer_registry`), las conecta en un grafo (`build_graph`) y
corre o reanuda una ejecucion (`run_pipeline`, `reanudar_pipeline`).
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Callable, Mapping
from typing import Any, cast

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from agents.cim_agent import build_user_prompt as cim_build_user_prompt
from agents.requisitos_agent import build_user_prompt as requisitos_build_user_prompt
from agents.requisitos_agent import requisitos_aclarados
from agents.arq_agent import build_user_prompt as arq_build_user_prompt
from agents.patrones_agent import build_user_prompt as patrones_build_user_prompt
from agents.pim_agent import build_user_prompt as pim_build_user_prompt
from agents.prompts import JuegoDePrompts, Paquete, referencia_del_juego
from config.logging_config import get_logger, layer_context
from graph.nodes import (
    LayerSpec,
    build_agent_node,
    make_code_node,
    make_docker_node,
    make_qa_node,
)
from graph.revision import (
    REGENERAR,
    make_revision_node,
    revision_node_name,
    route_after_revision,
)
from graph.router import ABORTAR, AVANZAR, REPARAR, route_after_qa
from schemas.layers.arquitectura import (
    DecisionArquitectonica,
    contexto_arquitectura,
    ensamblar_arquitectura,
)
from schemas.layers.cim import (
    CIMArtifact,
    ModeloNegocio,
    contexto_cim,
    desensamblar_cim,
    ensamblar_cim,
)
from schemas.layers.patrones import DecisionPatrones, contexto_patrones
from schemas.layers.code import CodeArtifact, contexto_code
from schemas.layers.docker import DockerReport
from schemas.layers.pim import MARCA_DEFECTO_ORIGEN, PIMArtifact, PIMCompleto, contexto_pim
from schemas.layers.psm import PSMArtifact, contexto_psm
from schemas.layers.requisitos import RequisitosArtifact, contexto_requisitos
from services.m2t_service import (
    MARCA_DEFECTO_PLANTILLA,
    escribir_en_disco,
    verificar_plataforma,
)
from schemas.state import (
    EventType,
    LayerName,
    MDAPipelineState,
    RunStatus,
    es_estado_terminal,
    initial_state,
    make_event,
    new_run_id,
    utc_now_iso,
)
from services import state_repository

logger = get_logger(__name__)

NODO_FINALIZAR = "finalizar"
NODO_ABORTAR = "abortar"


# --------------------------------------------------------------------------
# Registro de capas
# --------------------------------------------------------------------------

def _requisitos_spec(paquete: Paquete) -> LayerSpec:
    """Describe la capa REQUISITOS: convierte el texto libre en una lista de requisitos y dudas."""
    return LayerSpec(
        layer=LayerName.REQUISITOS,
        schema=RequisitosArtifact,
        system_prompt=paquete.system(),
        build_user_prompt=lambda state: requisitos_build_user_prompt(
            state.get("nl_requirements", ""), paquete
        ),
        state_key="requisitos",
        # Las exclusiones tienen que citar el texto (con las respuestas del usuario).
        build_context=lambda state: contexto_de_capa(LayerName.REQUISITOS, state),
        paquete=paquete,
    )


def _cim_spec(paquete: Paquete) -> LayerSpec:
    """Describe la capa CIM: el modelo del negocio, a partir de los requisitos aprobados."""
    return LayerSpec(
        layer=LayerName.CIM,
        schema=ModeloNegocio,
        system_prompt=paquete.system(),
        # El texto libre con las respuestas del usuario a las dudas, y la lista aprobada.
        build_user_prompt=lambda state: cim_build_user_prompt(
            requisitos_aclarados(state), state.get("requisitos") or {}, paquete
        ),
        state_key="cim",
        build_context=lambda state: contexto_de_capa(LayerName.CIM, state),
        paquete=paquete,
        esquema_aprobado=CIMArtifact,
        ensamblar=lambda state, negocio: ensamblar_cim(negocio, state.get("requisitos") or {}),
        desensamblar=desensamblar_cim,
        verificar=_verificar_cim,
    )


def _verificar_cim(state: Mapping[str, Any], cim: dict[str, Any]) -> tuple[str | None, dict[str, int]]:
    """ADR-061: la semantica del CIM frente a los requisitos aprobados, si esta activada."""
    from config.settings import get_settings
    from schemas.state import attempts_for
    from services.verificacion_cim import verificar_cim

    if not get_settings().verificar_cim_semantica:
        return None, {}
    rechazo, tokens = verificar_cim(cim, state.get("requisitos") or {})
    if rechazo and attempts_for(state, LayerName.CIM) >= get_settings().max_self_healing_attempts:
        # Un falso positivo no puede agotar la cota: en el ultimo intento solo se registra.
        logger.warning("Revision semantica del CIM en el ultimo intento, no rechaza:\n%s", rechazo)
        return None, tokens
    return rechazo, tokens


def _pim_spec(paquete: Paquete) -> LayerSpec:
    """Describe la capa PIM: el modelo logico. Se valida contra el CIM."""
    from agents.pim_agent import puntaje_pim
    from config.settings import get_settings
    from services.transformaciones.cim_a_pim import desensamblar_pim, ensamblar_pim
    from services.transformaciones.crud import completar_crud

    return LayerSpec(
        layer=LayerName.PIM,
        schema=PIMArtifact,
        system_prompt=paquete.system(),
        build_user_prompt=lambda state: pim_build_user_prompt(state.get("cim") or {}, paquete),
        state_key="pim",
        build_context=lambda state: contexto_de_capa(LayerName.PIM, state),
        paquete=paquete,
        # M1: se guarda el PIM completo, con el acceso y el vocabulario del CIM.
        # Reunion 03: antes, el refinamiento PIM -> PIM que completa el CRUD de los
        # catalogos (sin LLM), para que la revision humana ya lo vea.
        esquema_aprobado=PIMCompleto,
        ensamblar=lambda state, pim: ensamblar_pim(completar_crud(pim, state.get("cim")), state.get("cim")),
        desensamblar=desensamblar_pim,
        aplicar_edicion=editar_pim,
        # M3 (ADR-041): mejor de N en el primer intento, con seleccion determinista.
        candidatos=get_settings().candidatos_pim,
        puntuar=lambda state, pim: puntaje_pim(pim, state.get("cim")),
    )


def editar_pim(
    state: Mapping[str, Any], editado: dict[str, Any]
) -> tuple[dict[str, Any] | None, str | None]:
    """Valida una edicion humana del PIM igual que si la hubiera escrito el modelo, y la deja lista."""
    from agents.base import validate_candidate
    from services.transformaciones.cim_a_pim import desensamblar_pim, ensamblar_pim
    from services.transformaciones.crud import completar_crud
    from services.transformaciones.refactorizar import propagar_renombres

    contexto = contexto_de_capa(LayerName.PIM, state)
    # M6e: un atributo renombrado en el editor se propaga al OCL, a las entradas y al
    # resultado sin LLM, como una refactorizacion del modelo.
    editado = propagar_renombres(state.get("pim") or {}, editado).pim
    logico, error = validate_candidate(PIMArtifact, desensamblar_pim(editado), context=contexto)
    if logico is None:
        return None, error
    return validate_candidate(
        PIMCompleto, ensamblar_pim(completar_crud(logico, state.get("cim")), state.get("cim")), context=contexto
    )


def _psm_spec() -> LayerSpec:
    """Describe la capa PSM: se deriva del PIM sin IA.

    Se puede revisar, pero repetirla da lo mismo.
    """
    return LayerSpec(
        layer=LayerName.PSM,
        schema=PSMArtifact,
        system_prompt="",
        build_user_prompt=lambda state: "",
        state_key="psm",
        build_context=lambda state: contexto_de_capa(LayerName.PSM, state),
        reparable=False,
        revisable=True,
        transformar=derivar_psm,
        aplicar_edicion=editar_psm,
    )


def derivar_psm(
    state: Mapping[str, Any], marcas: Any = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Deriva el PSM desde el PIM. Si no se pasan marcas, conserva las del PSM anterior."""
    from services.transformaciones.pim_a_psm import pim_a_psm

    if marcas is None:
        marcas = (state.get("psm") or {}).get("marcas")
    if marcas is None:
        # M6e: una ejecucion desde un PIM editado conserva las marcas de la de origen.
        marcas = (state.get("herencia") or {}).get("marcas_psm")
    psm, informe = pim_a_psm(
        state.get("pim") or {},
        estilo=estilo_elegido(state),
        pila=_plataforma_objetivo()[0],
        marcas=marcas,
        patrones=state.get("patrones"),
        no_funcionales=(state.get("cim") or {}).get("requisitos_no_funcionales"),
    )
    return psm, {
        "naturalezas_inferidas": informe.naturalezas_inferidas,
        "marcas_aplicadas": len(informe.marcas_aplicadas),
        "marcas_huerfanas": informe.marcas_huerfanas,
    }


def editar_psm(
    state: Mapping[str, Any], editado: dict[str, Any]
) -> tuple[dict[str, Any] | None, str | None]:
    """Convierte una edicion humana del PSM en marcas y lo deriva de nuevo.

    Rechaza lo que debe cambiarse en el PIM.
    """
    from pydantic import ValidationError

    from agents.base import format_validation_errors
    from services.transformaciones.pim_a_psm import extraer_marcas

    marcas, error = extraer_marcas(state.get("psm") or {}, editado)
    if marcas is None:
        return None, error
    try:
        psm, _ = derivar_psm(state, marcas)
    except ValidationError as exc:
        return None, format_validation_errors(exc)
    return psm, None


def _arq_spec(paquete: Paquete) -> LayerSpec:
    """Describe la capa ARQ: recomienda el estilo de arquitectura (por capas o hexagonal)."""
    return LayerSpec(
        layer=LayerName.ARQ,
        schema=DecisionArquitectonica,
        system_prompt=paquete.system(),
        build_user_prompt=lambda state: arq_build_user_prompt(
            state.get("cim") or {}, state.get("pim") or {}, paquete
        ),
        state_key="arq",
        build_context=lambda state: contexto_de_capa(LayerName.ARQ, state),
        paquete=paquete,
        ensamblar=lambda state, decision: ensamblar_arquitectura(decision),
    )


def _patrones_spec(paquete: Paquete) -> LayerSpec:
    """Describe la capa PATRONES: decide donde aplicar el patron Strategy. Va antes del PSM."""
    from schemas.layers.patrones import ensamblar_patrones

    return LayerSpec(
        layer=LayerName.PATRONES,
        schema=DecisionPatrones,
        system_prompt=paquete.system(),
        build_user_prompt=lambda state: patrones_build_user_prompt(
            state.get("cim") or {}, state.get("pim") or {}, estilo_elegido(state), paquete
        ),
        state_key="patrones",
        build_context=lambda state: contexto_de_capa(LayerName.PATRONES, state),
        paquete=paquete,
        # D8: el enunciado de cada regla y los patrones del estilo los completa la
        # transformacion, no el validador.
        ensamblar=lambda state, decision: ensamblar_patrones(
            decision, state.get("cim") or {}, estilo_elegido(state)
        ),
    )


def estilo_elegido(state: Mapping[str, Any]) -> Any:
    """Estilo de arquitectura del PSM: el que eligio el usuario en ARQ, o el configurado si no hubo ARQ."""
    from schemas.layers.psm import EstiloArquitectonico

    arq = state.get("arq") or {}
    elegido = arq.get("estilo_elegido") or arq.get("estilo_recomendado")
    return EstiloArquitectonico(elegido) if elegido else _plataforma_objetivo()[1]


def _plataforma_objetivo() -> tuple[Any, Any]:
    """Pila y estilo configurados, que el PSM debe respetar y no elegir."""
    from config.settings import get_settings

    settings = get_settings()
    return settings.target_stack, settings.target_architecture


# Contrato que el Micro-QA aplica a cada capa con modelo. Lo comparten el grafo y la
# validacion de las ediciones humanas (ADR-019), que no pasa por el grafo.
ESQUEMA_DE_CAPA: dict[LayerName, Any] = {
    LayerName.REQUISITOS: RequisitosArtifact,
    # El CIM guardado es el completo: el modelo genera el ModeloNegocio y se ensambla.
    LayerName.CIM: CIMArtifact,
    # El PIM guardado es el completo (M1): el del modelo con el acceso y el vocabulario.
    LayerName.PIM: PIMCompleto,
    LayerName.ARQ: DecisionArquitectonica,
    LayerName.PSM: PSMArtifact,
    LayerName.PATRONES: DecisionPatrones,
    LayerName.CODE: CodeArtifact,
}


def contexto_de_capa(capa: LayerName, state: Mapping[str, Any]) -> dict[str, Any] | None:
    """Artefactos anteriores que una capa necesita para validarse (solo lectura)."""
    if capa is LayerName.REQUISITOS:
        # Fuera del grafo (una edicion) no hay texto y la cita no se comprueba.
        return contexto_requisitos(requisitos_aclarados(state)) if state.get("nl_requirements") else None
    if capa is LayerName.CIM:
        return contexto_cim(state.get("requisitos"))
    if capa is LayerName.PIM:
        return contexto_pim(state.get("cim") or {})
    if capa is LayerName.ARQ:
        return contexto_arquitectura(state.get("cim") or {}, state.get("pim") or {})
    if capa is LayerName.PSM:
        pila = _plataforma_objetivo()[0]
        return contexto_psm(
            state.get("pim") or {}, pila=pila, estilo=estilo_elegido(state),
            derivacion={
                "patrones": state.get("patrones"),
                "no_funcionales": (state.get("cim") or {}).get("requisitos_no_funcionales"),
            },
        )
    if capa is LayerName.PATRONES:
        return contexto_patrones(
            state.get("cim") or {}, state.get("pim") or {}, estilo_elegido(state).value
        )
    if capa is LayerName.CODE:
        # M1: el codigo se valida contra el PSM, que lleva los contratos del PIM.
        return contexto_code(state.get("psm") or {})
    return None


def validar_artefacto(
    capa: LayerName, artefacto: Any, artefactos_previos: Mapping[str, Any]
) -> tuple[dict[str, Any] | None, str | None]:
    """Aplica el Micro-QA de una capa a un artefacto, fuera del grafo.

    La API lo usa para revisar ediciones.
    """
    from agents.base import validate_candidate

    if capa not in ESQUEMA_DE_CAPA:
        return None, f"La capa {capa.value} no admite edicion."
    if not isinstance(artefacto, dict):
        return None, "El artefacto editado debe ser un objeto JSON."
    estado = {clave: artefactos_previos.get(c.value) for c, clave in _CLAVE_DE_CAPA.items()}
    if capa is LayerName.PSM:
        return editar_psm(estado, artefacto)
    if capa is LayerName.PIM:
        return editar_pim(estado, artefacto)
    return validate_candidate(
        ESQUEMA_DE_CAPA[capa], artefacto, context=contexto_de_capa(capa, estado)
    )


def _guardar_codigo(state: MDAPipelineState, artefacto: dict[str, Any]) -> dict[str, Any]:
    """Guarda el codigo aprobado en disco y en la carpeta del proyecto.

    Solo se llama despues de validar.
    """
    archivos = artefacto.get("archivos", [])
    mapa = {archivo["ruta"]: archivo["contenido"] for archivo in archivos}

    run_id = state.get("run_id")
    if run_id:
        try:
            destino = escribir_en_disco(archivos, run_id)
            logger.info("Codigo generado disponible en %s", destino)
        except Exception as exc:  # noqa: BLE001
            # El artefacto ya es valido y esta en el estado: no poder escribirlo en
            # disco degrada la inspeccion manual y la Fase 6, no la ejecucion.
            logger.warning("No se pudo escribir el codigo en disco: %s", exc)
        # C7: la copia del proyecto, lista para levantar, en mda_proyectos/<slug>.
        from services.proyectos import guardar_proyecto

        try:
            carpeta = guardar_proyecto(state, archivos)
            if carpeta is not None:
                logger.info("Proyecto listo en %s", carpeta)
                state_repository.set_metadata(run_id, "proyecto_dir", str(carpeta))
        except Exception as exc:  # noqa: BLE001
            logger.warning("No se pudo guardar la carpeta del proyecto: %s", exc)

    return {"generated_files": mapa}


def _code_spec(paquete: Paquete) -> LayerSpec:
    """Describe la capa CODE: arma el proyecto con plantillas y deja al modelo solo lo que falta."""
    from agents.code_agent import build_user_prompt as code_build_user_prompt

    return LayerSpec(
        layer=LayerName.CODE,
        schema=CodeArtifact,
        system_prompt=paquete.system(),
        build_user_prompt=lambda state: code_build_user_prompt(state.get("psm") or {}, paquete),
        state_key="code",
        build_context=lambda state: contexto_de_capa(LayerName.CODE, state),
        agent_factory=make_code_node,
        on_success=_guardar_codigo,
        paquete=paquete,
    )


def _docker_spec(paquete: Paquete | None = None) -> LayerSpec:
    """Describe la capa DOCKER (Macro-QA): prueba el sistema en ejecucion.

    No es reparable, pero puede devolver al CODE los cuerpos que fallaron.
    """
    return LayerSpec(
        layer=LayerName.DOCKER,
        schema=DockerReport,
        system_prompt="",
        build_user_prompt=lambda state: "",
        state_key="docker_report",
        agent_factory=make_docker_node,
        reparable=False,
        # El agente de aceptacion (R2-F3b): traduce los criterios a escenarios.
        paquete=paquete,
        # M4 (ADR-042): los cuerpos del LLM que fallan al sondearlos vuelven al CODE.
        on_success=_tras_la_macro_qa,
        repara_en=LayerName.CODE,
    )


def _tras_la_macro_qa(state: MDAPipelineState, informe: dict[str, Any]) -> dict[str, Any]:
    """Decide si la Macro-QA devuelve al CODE los cuerpos escritos por el modelo que fallaron, hasta un maximo de rondas."""
    from config.settings import get_settings
    from services.reparacion_en_ejecucion import fallas_reparables, resumen_de_ronda, retroalimentacion

    historial = list(state.get("rondas_en_ejecucion") or [])
    ronda = len(historial) + 1
    fallas = fallas_reparables(informe, state.get("code"))
    historial.append(resumen_de_ronda(informe, fallas, ronda))
    actualizacion: dict[str, Any] = {"rondas_en_ejecucion": historial, "reparar_en_ejecucion": False}
    if not fallas or ronda > get_settings().max_reparaciones_en_ejecucion:
        return actualizacion

    intentos = state.get("attempts") or {}
    # Sin evento propio: la reparacion la registra el CODE al empezar (intento_reparacion
    # con origen «ejecucion»), y la ronda queda en `rondas_en_ejecucion`.
    logger.info(
        "Macro-QA ronda %d: %d cuerpos del LLM fallaron, se devuelven al CODE",
        ronda,
        len(fallas),
        extra=layer_context(state.get("run_id"), LayerName.DOCKER.value, ronda),
    )
    actualizacion.update(
        reparar_en_ejecucion=True,
        feedback=retroalimentacion(fallas, ronda),
        intentos_base={**(state.get("intentos_base") or {}), LayerName.CODE.value: intentos.get(LayerName.CODE.value, 0)},
        historial_rechazos=[],
    )
    return actualizacion


# Capas en que puede arrancar una ejecucion ademas de la primera, y las capas
# aprobadas que necesita de otra ejecucion para hacerlo (C4).
CAPAS_DE_INICIO = (LayerName.PIM, LayerName.PSM)
CAPAS_PREVIAS = {
    LayerName.PIM: (LayerName.REQUISITOS, LayerName.CIM),
    # M6e: desde un PIM editado. ARQ y PATRONES, si los hay, viajan tambien en la semilla.
    LayerName.PSM: (LayerName.REQUISITOS, LayerName.CIM, LayerName.PIM),
}


def huella_de_artefacto(artefacto: Mapping[str, Any]) -> str:
    """Huella (SHA-256) del artefacto: sirve para comprobar que una copia es identica."""
    canonico = json.dumps(artefacto, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def build_layer_registry(
    macro_qa: bool | None = None,
    prompts: JuegoDePrompts | None = None,
    omitir_arq: bool | None = None,
    omitir_patrones: bool | None = None,
    desde: LayerName | None = None,
) -> list[LayerSpec]:
    """Lista de capas de la ejecucion, en orden. Ese orden define como se conecta el grafo.

    Se pueden quitar ARQ, PATRONES y la Macro-QA, o empezar en PIM o PSM con artefactos ya
    aprobados.
    """
    from config.settings import get_settings

    if desde not in (None, *CAPAS_DE_INICIO):
        raise ValueError(f"Una ejecucion solo puede empezar en {[c.value for c in CAPAS_DE_INICIO]}.")

    settings = get_settings()
    if macro_qa is None:
        macro_qa = settings.enable_macro_qa
    if omitir_arq is None:
        omitir_arq = settings.omitir_arq
    if omitir_patrones is None:
        omitir_patrones = settings.omitir_patrones
    if prompts is None:
        from services.prompts_repository import resolver_juego

        prompts = resolver_juego()

    capas = [] if desde in (LayerName.PIM, LayerName.PSM) else [
        _requisitos_spec(prompts[LayerName.REQUISITOS]),
        _cim_spec(prompts[LayerName.CIM]),
    ]
    if desde is not LayerName.PSM:
        capas.append(_pim_spec(prompts[LayerName.PIM]))
        # ARQ y PATRONES deciden marcas sobre el PIM, que la transformacion al PSM aplica (M1).
        if not omitir_arq:
            capas.append(_arq_spec(prompts[LayerName.ARQ]))
        if not omitir_patrones:
            capas.append(_patrones_spec(prompts[LayerName.PATRONES]))
    capas.append(_psm_spec())
    capas.append(_code_spec(prompts[LayerName.CODE]))
    if macro_qa:
        capas.append(_docker_spec(prompts.get(LayerName.DOCKER)))
    return capas


# --------------------------------------------------------------------------
# Nodos terminales
# --------------------------------------------------------------------------


def _nodo_finalizar(state: MDAPipelineState) -> dict[str, Any]:
    """Cierra una ejecucion que completo todas las capas registradas."""
    run_id = state.get("run_id")
    detalle: dict[str, Any] = {
        "intentos": state.get("attempts", {}),
        "tokens": state.get("token_usage", {}),
    }
    informe = state.get("docker_report")
    if informe:
        # La ejecucion se completa aunque la Macro-QA encuentre fallos: el informe
        # no es una puerta (ADR-012). Su veredicto viaja en el cierre para que sea
        # visible sin abrir el artefacto.
        detalle["macro_qa"] = {
            "veredicto": informe.get("veredicto"),
            "nivel": informe.get("nivel_alcanzado"),
            "tasa_conformidad": (informe.get("metricas") or {}).get("tasa_conformidad"),
        }
    if state.get("rondas_en_ejecucion"):
        # M4: la tasa de cada ronda de la Macro-QA, para ver lo que aporto reparar.
        detalle["rondas_en_ejecucion"] = state["rondas_en_ejecucion"]
    evento = make_event(EventType.RUN_COMPLETED, detail=detalle)
    logger.info("Ejecucion completada", extra=layer_context(run_id))
    _consolidar(run_id, state, RunStatus.COMPLETED, evento)
    return {"status": RunStatus.COMPLETED, "events": [evento]}


def clasificar_aborto(state: MDAPipelineState) -> tuple[RunStatus, str]:
    """Dice por que se aborto: defecto de configuracion, defecto en la entrada o reintentos agotados."""
    feedback = state.get("feedback") or ""
    if MARCA_DEFECTO_PLANTILLA in feedback:
        return RunStatus.CONFIG_DEFECT, (
            "defecto de configuracion del prototipo: el motor de plantillas no pudo "
            "generar el proyecto"
        )
    if MARCA_DEFECTO_ORIGEN in feedback:
        return RunStatus.SOURCE_DEFECT, (
            "defecto en el artefacto de entrada: no pudo formalizarse por completo"
        )
    return RunStatus.EXHAUSTED, "cota de reparaciones agotada"


def _nodo_abortar(state: MDAPipelineState) -> dict[str, Any]:
    """Cierra una ejecucion que agoto los reintentos de una capa.

    No cuenta como error del sistema: es un dato sobre el modelo o la entrada.
    """
    run_id = state.get("run_id")
    capa = state.get("current_layer", LayerName.REQUISITOS)
    estado_final, motivo = clasificar_aborto(state)

    evento = make_event(
        EventType.RUN_FAILED,
        capa,
        detail={
            "motivo": motivo,
            "clasificacion": estado_final.value,
            "intentos": state.get("attempts", {}),
            "ultimo_rechazo": state.get("feedback"),
        },
    )
    logger.error(
        "Ejecucion abortada en la capa %s (%s)",
        capa.value,
        motivo,
        extra=layer_context(run_id, capa.value),
    )
    _consolidar(run_id, state, estado_final, evento)
    return {"status": estado_final, "events": [evento]}


def _consolidar(
    run_id: str | None,
    state: MDAPipelineState,
    status: RunStatus,
    evento: dict[str, Any],
) -> None:
    """Guarda el cierre y las metricas en la base. Si falla, no detiene la ejecucion."""
    if not run_id:
        return
    try:
        state_repository.append_event(run_id, evento)
        state_repository.update_run_status(run_id, status)
        state_repository.save_metrics(
            run_id,
            token_usage=state.get("token_usage", {}),
            timings=state.get("timings", {}),
            attempts=state.get("attempts", {}),
            validation_errors=state.get("validation_errors", []),
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("No se pudieron consolidar las metricas en Atlas: %s", exc)


# --------------------------------------------------------------------------
# Construccion del grafo
# --------------------------------------------------------------------------


def _sin_reparacion(state: MDAPipelineState) -> str:
    """Ruta de una capa sin reintentos: como `route_after_qa`, pero sin la opcion de reparar."""
    decision = route_after_qa(state)
    return ABORTAR if decision == REPARAR else decision


# Arista de la Macro-QA al CODE (M4, ADR-042).
REPARAR_EN_EJECUCION = "reparar_en_ejecucion"


def _ruta_tras_macro_qa(state: MDAPipelineState) -> str:
    """Como `_sin_reparacion`, salvo cuando la Macro-QA devolvio cuerpos al CODE."""
    if state.get("is_valid") and state.get("reparar_en_ejecucion"):
        return REPARAR_EN_EJECUCION
    return _sin_reparacion(state)


def build_graph(
    llm: BaseChatModel | None = None,
    registro: list[LayerSpec] | None = None,
    llms: Mapping[LayerName, BaseChatModel] | None = None,
    prompts: JuegoDePrompts | None = None,
    revision_humana: bool = False,
) -> StateGraph:
    """Arma el grafo sin compilarlo: por cada capa, un nodo agente, uno de Micro-QA y, si se pide, uno de revision.

    `llm` y `llms` permiten cambiar el modelo (lo usa la comparativa de modelos).
    """
    capas = (
        registro if registro is not None else build_layer_registry(prompts=prompts)
    )
    if not capas:
        raise ValueError("El registro de capas no puede estar vacio.")

    grafo = StateGraph(MDAPipelineState)

    for spec in capas:
        # `build_agent_node` despacha al constructor que la capa declare. La
        # construccion de aristas de mas abajo sigue siendo indiferente a ello.
        grafo.add_node(
            spec.agent_node,
            cast(Any, build_agent_node(spec, llm=(llms or {}).get(spec.layer, llm))),
        )
        grafo.add_node(spec.qa_node, cast(Any, make_qa_node(spec)))
        if revision_humana and spec.con_revision:
            grafo.add_node(revision_node_name(spec), cast(Any, make_revision_node(spec)))

    grafo.add_node(NODO_FINALIZAR, _nodo_finalizar)
    grafo.add_node(NODO_ABORTAR, _nodo_abortar)

    grafo.add_edge(START, capas[0].agent_node)

    for indice, spec in enumerate(capas):
        # El candidato generado pasa siempre por el Micro-QA: es la unica via.
        grafo.add_edge(spec.agent_node, spec.qa_node)

        siguiente = capas[indice + 1] if indice + 1 < len(capas) else None
        destino_avance = siguiente.agent_node if siguiente else NODO_FINALIZAR

        if spec.reparable:
            revisada = revision_humana
            if revisada:
                # El artefacto aprobado por el Micro-QA espera al revisor antes de
                # alimentar a la capa siguiente. Regenerar es una segunda arista
                # hacia el agente, distinta de la de reparacion: la pide un humano.
                grafo.add_conditional_edges(
                    revision_node_name(spec),
                    route_after_revision,
                    {AVANZAR: destino_avance, REGENERAR: spec.agent_node},
                )
            grafo.add_conditional_edges(
                spec.qa_node,
                route_after_qa,
                {
                    AVANZAR: revision_node_name(spec) if revisada else destino_avance,
                    # ---- Arista ciclica: el bucle de autocorreccion ----
                    REPARAR: spec.agent_node,
                    ABORTAR: NODO_ABORTAR,
                },
            )
        else:
            # Capa sin arista ciclica: la Macro-QA (informe terminal) y el PSM
            # derivado sin LLM (repetirlo da lo mismo). Lo que el router habria
            # reparado se trata como aborto, de modo que la decision sigue siendo la
            # misma funcion pura y la topologia no promete un ciclo.
            revisada = revision_humana and spec.con_revision
            if revisada:
                grafo.add_conditional_edges(
                    revision_node_name(spec),
                    route_after_revision,
                    {AVANZAR: destino_avance, REGENERAR: spec.agent_node},
                )
            destinos = {
                AVANZAR: revision_node_name(spec) if revisada else destino_avance,
                ABORTAR: NODO_ABORTAR,
            }
            verificada = next((c for c in capas if c.layer is spec.repara_en), None)
            if verificada is not None:
                # M4: la unica arista hacia una capa anterior. Devuelve al CODE su propia
                # salida, verificada en ejecucion; ninguna entrada se reabre (ADR-042).
                destinos[REPARAR_EN_EJECUCION] = verificada.agent_node
            grafo.add_conditional_edges(
                spec.qa_node,
                _ruta_tras_macro_qa if verificada is not None else _sin_reparacion,
                destinos,
            )

    grafo.add_edge(NODO_FINALIZAR, END)
    grafo.add_edge(NODO_ABORTAR, END)

    return grafo


def build_pipeline(
    llm: BaseChatModel | None = None,
    checkpointer: Any | None = None,
    registro: list[LayerSpec] | None = None,
    llms: Mapping[LayerName, BaseChatModel] | None = None,
    prompts: JuegoDePrompts | None = None,
    revision_humana: bool = False,
):
    """Compila el grafo para poder ejecutarlo.

    Sin `checkpointer` corre en memoria (lo usan las pruebas).
    """
    return build_graph(
        llm=llm,
        registro=registro,
        llms=llms,
        prompts=prompts,
        revision_humana=revision_humana,
    ).compile(checkpointer=checkpointer)


def modelos_por_capa(llms: Mapping[LayerName, BaseChatModel]) -> dict[str, str]:
    """Nombre del modelo de cada capa, para guardarlo en la ejecucion."""
    from config.llm_factory import nombre_modelo

    return {capa.value: nombre_modelo(motor) for capa, motor in llms.items()}


def prompts_del_registro(registro: list[LayerSpec]) -> JuegoDePrompts:
    """Los prompts que usara cada capa, para guardarlos en la ejecucion."""
    return {spec.layer: spec.paquete for spec in registro if spec.paquete is not None}


def validar_entrada(nl_requirements: str) -> None:
    """Revisa lo basico antes de empezar: requisitos no vacios y plataforma con plantillas.

    La API lo llama antes de aceptar la peticion.
    """
    if not nl_requirements or not nl_requirements.strip():
        raise ValueError("Los requisitos en lenguaje natural no pueden estar vacios.")

    # Se comprueba ANTES de la primera inferencia: una plataforma sin plantillas es
    # un defecto de configuracion, y descubrirlo en la cuarta capa costaria tres
    # capas de tokens para llegar a una conclusion que ya se conoce al arrancar.
    pila, estilo = _plataforma_objetivo()
    verificar_plataforma(pila, estilo)


def registrar_ejecucion(
    run_id: str,
    nl_requirements: str,
    metadata: dict[str, Any] | None = None,
    estricto: bool = False,
) -> None:
    """Guarda la ejecucion en la base y anota el evento de inicio.

    Con `estricto=True` falla si la base no responde (la API lo usa porque sin bitacora no puede
    transmitir).
    """
    from config.settings import get_settings

    settings = get_settings()
    try:
        state_repository.create_run(
            run_id,
            nl_requirements,
            metadata={
                "proveedor": settings.llm_provider.value,
                "modelo": settings.llm_model,
                **(metadata or {}),
            },
        )
        state_repository.update_run_status(run_id, RunStatus.RUNNING)
        # Declarado desde la Fase 1 y emitido desde la Fase 7: es el primer evento
        # que recibe un cliente del stream, antes de que la capa CIM responda.
        state_repository.append_event(
            run_id,
            make_event(
                EventType.RUN_STARTED,
                detail={"modelo": settings.llm_model},
            ),
        )
    except Exception as exc:  # noqa: BLE001
        if estricto:
            raise
        logger.warning("No se pudo registrar la ejecucion en Atlas: %s", exc)


def _cancelar(run_id: str, state: MDAPipelineState) -> MDAPipelineState:
    """Cierra una ejecucion que el usuario detuvo."""
    capa = state.get("current_layer")
    evento = make_event(
        EventType.RUN_CANCELLED,
        capa,
        detail={
            "intentos": state.get("attempts", {}),
            "capas_aprobadas": [
                c.value for c in LayerName.ordered() if state.get(_CLAVE_DE_CAPA[c])
            ],
        },
    )
    logger.warning(
        "Ejecucion cancelada tras la capa %s",
        capa.value if capa else "-",
        extra=layer_context(run_id),
    )
    _consolidar(run_id, state, RunStatus.CANCELLED, evento)
    return cast(
        MDAPipelineState,
        {
            **state,
            "status": RunStatus.CANCELLED,
            "events": [*state.get("events", []), evento],
        },
    )


# Clave del estado donde cada capa deposita su artefacto aprobado.
_CLAVE_DE_CAPA = {
    LayerName.REQUISITOS: "requisitos",
    LayerName.CIM: "cim",
    LayerName.PIM: "pim",
    LayerName.ARQ: "arq",
    LayerName.PSM: "psm",
    LayerName.PATRONES: "patrones",
    LayerName.CODE: "code",
    LayerName.DOCKER: "docker_report",
}


def run_pipeline(
    nl_requirements: str,
    run_id: str | None = None,
    llm: BaseChatModel | None = None,
    checkpointer: Any | None = None,
    persistir: bool = True,
    recursion_limit: int = 50,
    registro: list[LayerSpec] | None = None,
    debe_detenerse: Callable[[], bool] | None = None,
    llms: Mapping[LayerName, BaseChatModel] | None = None,
    prompts: JuegoDePrompts | None = None,
    revision_humana: bool = False,
    semilla: Mapping[LayerName, dict[str, Any]] | None = None,
    desde: LayerName | None = None,
    criterios_aceptacion: dict[str, Any] | None = None,
    herencia: dict[str, Any] | None = None,
) -> MDAPipelineState:
    """Ejecuta el pipeline completo sobre unos requisitos y devuelve el estado final.

    Se puede empezar en PIM o PSM con artefactos aprobados (`semilla`, `desde`), pedir revision
    humana (exige `checkpointer`) o detenerla con `debe_detenerse`. Si queda en revision, el estado
    es `WAITING_REVIEW`.
    """
    validar_entrada(nl_requirements)
    if revision_humana and checkpointer is None:
        raise ValueError(
            "La revision humana exige un checkpointer: sin el, el grafo suspendido "
            "no podria reanudarse."
        )

    run_id = run_id or new_run_id()
    estado = initial_state(nl_requirements, run_id=run_id)
    estado["criterios_aceptacion"] = copy.deepcopy(criterios_aceptacion)
    if herencia:
        estado["herencia"] = copy.deepcopy(herencia)
    if desde is not None:
        faltan = [c.value for c in CAPAS_PREVIAS.get(desde, ()) if not (semilla or {}).get(c)]
        if desde not in CAPAS_DE_INICIO or faltan:
            raise ValueError(f"Arrancar en {desde.value} exige los artefactos aprobados de {faltan}.")
        for capa, artefacto in (semilla or {}).items():
            estado[_CLAVE_DE_CAPA[capa]] = copy.deepcopy(artefacto)  # type: ignore[literal-required]
        estado["current_layer"] = desde

    # Antes de registrar nada: sin prompts resolubles la ejecucion no empieza.
    if registro is None:
        registro = build_layer_registry(prompts=prompts, desde=desde)

    if persistir:
        metadata: dict[str, Any] = {
            "prompts": referencia_del_juego(prompts_del_registro(registro)),
            "modo_revision": "humana" if revision_humana else "automatica",
        }
        if llms:
            metadata["modelos_por_capa"] = modelos_por_capa(llms)
        if criterios_aceptacion:
            from services.aceptacion_congelada import referencia

            metadata["aceptacion_congelada"] = referencia(criterios_aceptacion)
        registrar_ejecucion(run_id, nl_requirements, metadata=metadata)

    pipeline = build_pipeline(
        llm=llm,
        checkpointer=checkpointer,
        registro=registro,
        llms=llms,
        revision_humana=revision_humana,
    )
    return _recorrer(pipeline, estado, run_id, recursion_limit, debe_detenerse)


def reanudar_pipeline(
    run_id: str,
    respuesta: dict[str, Any],
    checkpointer: Any,
    llm: BaseChatModel | None = None,
    recursion_limit: int = 50,
    registro: list[LayerSpec] | None = None,
    debe_detenerse: Callable[[], bool] | None = None,
    llms: Mapping[LayerName, BaseChatModel] | None = None,
    prompts: JuegoDePrompts | None = None,
    desde: LayerName | None = None,
) -> MDAPipelineState:
    """Continua una ejecucion pausada en revision, con la decision del revisor.

    El grafo se rearma igual que al empezar.
    """
    if registro is None:
        registro = build_layer_registry(prompts=prompts, desde=desde)
    pipeline = build_pipeline(
        llm=llm,
        checkpointer=checkpointer,
        registro=registro,
        llms=llms,
        revision_humana=True,
    )
    return _recorrer(
        pipeline, Command(resume=respuesta), run_id, recursion_limit, debe_detenerse
    )


def _recorrer(
    pipeline: Any,
    entrada: Any,
    run_id: str,
    recursion_limit: int,
    debe_detenerse: Callable[[], bool] | None,
) -> MDAPipelineState:
    """Recorre el grafo hasta que termina, se cancela o se pausa."""
    # El thread_id del checkpointer es el propio run_id, de modo que el estado
    # mecanico del grafo y la bitacora de negocio se correlacionen por la misma
    # clave sin necesidad de una tabla de correspondencia.
    configuracion: RunnableConfig = {
        "configurable": {"thread_id": run_id},
        "recursion_limit": recursion_limit,
    }

    # `stream` y no `invoke`: el resultado es el mismo —el ultimo valor es el
    # estado final—, pero entre nodo y nodo el control vuelve aqui, que es el unico
    # punto donde una cancelacion puede atenderse sin interrumpir un nodo a mitad.
    final: dict[str, Any] = {}
    for valor in pipeline.stream(entrada, config=configuracion, stream_mode="values"):
        # Al suspenderse, LangGraph emite el estado con la interrupcion adjunta; no
        # forma parte del contrato de estado.
        final = {clave: v for clave, v in valor.items() if clave != "__interrupt__"}
        if (
            debe_detenerse is not None
            and not es_estado_terminal(final.get("status"))
            and debe_detenerse()
        ):
            return _cancelar(run_id, cast(MDAPipelineState, final))

    if pipeline.checkpointer is not None:
        # `next` no basta: tras una segunda interrupcion en el mismo nodo (una
        # edicion rechazada) LangGraph la informa sin tarea pendiente.
        interrupciones = pipeline.get_state(configuracion).interrupts
        if interrupciones:
            return _suspender(run_id, cast(MDAPipelineState, final), interrupciones[0].value)
    return cast(MDAPipelineState, final)


def _narrar_reparacion(run_id: str, capa: str, reparacion: dict[str, Any]) -> None:
    """Anota en el chat por que el CODE vuelve a repararse, una vez por ronda."""
    from services.narracion import narrar_reparacion

    try:
        previos = state_repository.get_conversacion(run_id, LayerName(capa))
        if any(m.get("ronda_en_ejecucion") == reparacion.get("ronda") for m in previos):
            return
        state_repository.append_mensaje_chat(run_id, LayerName(capa), {
            "rol": "sistema",
            "texto": narrar_reparacion(reparacion),
            "ronda_en_ejecucion": reparacion.get("ronda"),
            "momento": utc_now_iso(),
        })
    except Exception as exc:  # noqa: BLE001 - la bitacora del chat no bloquea la ejecucion
        logger.warning("No se pudo narrar la reparacion en ejecucion de %s: %s", run_id, exc)


def _suspender(
    run_id: str, state: MDAPipelineState, carga: dict[str, Any]
) -> MDAPipelineState:
    """Anota que la ejecucion espera una revision humana y emite el evento `revision_solicitada`."""
    pendiente = {**carga, "solicitada_en": utc_now_iso()}
    evento = make_event(
        EventType.REVIEW_REQUESTED,
        LayerName(carga["capa"]) if carga.get("capa") else None,
        attempt=carga.get("intento"),
        detail=pendiente,
    )
    logger.info(
        "Ejecucion suspendida: revision humana de %s",
        carga.get("capa"),
        extra=layer_context(run_id, carga.get("capa")),
    )
    if run_id:
        try:
            state_repository.set_revision_pendiente(run_id, pendiente)
        except Exception as exc:  # noqa: BLE001
            logger.warning("No se pudo registrar la revision pendiente: %s", exc)
        if carga.get("reparacion"):
            _narrar_reparacion(run_id, carga["capa"], carga["reparacion"])
        _consolidar(run_id, state, RunStatus.WAITING_REVIEW, evento)
    return cast(
        MDAPipelineState,
        {
            **state,
            "status": RunStatus.WAITING_REVIEW,
            "events": [*state.get("events", []), evento],
        },
    )


def cancelar_en_espera(run_id: str, checkpointer: Any | None) -> None:
    """Cancela una ejecucion pausada en revision (no hay hilo que detener)."""
    estado: dict[str, Any] = {}
    if checkpointer is not None:
        punto = checkpointer.get_tuple({"configurable": {"thread_id": run_id}})
        if punto is not None:
            estado = dict(punto.checkpoint.get("channel_values", {}))
    try:
        state_repository.set_revision_pendiente(run_id, None)
    except Exception as exc:  # noqa: BLE001
        logger.warning("No se pudo limpiar la revision pendiente: %s", exc)
    _cancelar(run_id, cast(MDAPipelineState, estado))
