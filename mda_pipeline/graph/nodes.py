"""Crea los nodos del grafo para cada capa.

Cada capa tiene un nodo agente (genera un candidato), uno de Micro-QA (lo valida) y, si se pide, uno
de revision. Separarlos hace que el reintento sea una arista del grafo.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel

from agents.base import build_repair_prompt, invoke_once, validate_candidate
from agents.prompts import Paquete
from config.logging_config import get_logger, layer_context
from schemas.state import (
    EventType,
    LayerName,
    MDAPipelineState,
    attempts_for,
    bump_attempt,
    make_event,
)
from services import state_repository
from services.reparacion_en_ejecucion import MARCA_EJECUCION

logger = get_logger(__name__)

# Nodo -> funcion que recibe el estado y devuelve una actualizacion parcial.
NodeFn = Callable[[MDAPipelineState], dict[str, Any]]

# Marca de la retroalimentacion que no viene del validador sino del revisor humano
# (ADR-019). La bitacora la usa para distinguir una regeneracion de una reparacion.
MARCA_REVISION_HUMANA = "[REVISION_HUMANA]"
# Diagnostico que el nodo generador deja cuando la llamada fallo por red o API (M0).
MARCA_FALLO_TRANSPORTE = "[FALLO_DE_TRANSPORTE]"

# Encabezado con el que una reparacion recibe los pedidos vigentes del revisor.
ENCABEZADO_COMENTARIOS_REVISOR = (
    "Esta version la pidio el revisor humano y sus pedidos siguen vigentes: corrige "
    "los errores de validacion sin deshacer lo que pidio."
)


def con_comentarios_del_revisor(
    feedback: str | None, state: MDAPipelineState, capa: str
) -> str | None:
    """Agrega al reintento los pedidos del revisor que siguen vigentes, para que el agente no los deshaga."""
    if not feedback or feedback.startswith(MARCA_REVISION_HUMANA):
        return feedback
    comentarios = [c for c in (state.get("comentarios_revisor") or {}).get(capa, []) if c]
    if not comentarios:
        return feedback
    pedidos = "\n".join(f"- {c}" for c in comentarios)
    return f"{feedback}\n\n{ENCABEZADO_COMENTARIOS_REVISOR}\n{pedidos}"


@dataclass(frozen=True)
class LayerSpec:
    """Todo lo que el grafo necesita saber de una capa: su esquema, sus prompts, de donde sale su resultado y como se valida.

    Los campos opcionales cambian el comportamiento: `agent_factory` (nodo propio), `transformar`
    (sin IA), `reparable`, `revisable`, `candidatos` (mejor de N) y `repara_en` (devolver a otra
    capa).
    """

    layer: LayerName
    schema: type[BaseModel]
    system_prompt: str
    build_user_prompt: Callable[[MDAPipelineState], str]
    state_key: str
    build_context: Callable[[MDAPipelineState], dict[str, Any] | None] | None = None
    agent_factory: Callable[["LayerSpec", BaseChatModel | None], NodeFn] | None = None
    on_success: Callable[[MDAPipelineState, dict[str, Any]], dict[str, Any]] | None = None
    paquete: Paquete | None = None
    esquema_aprobado: type[BaseModel] | None = None
    ensamblar: Callable[[MDAPipelineState, dict[str, Any]], dict[str, Any]] | None = None
    desensamblar: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    reparable: bool = True
    revisable: bool | None = None
    transformar: Callable[[MDAPipelineState], tuple[dict[str, Any], dict[str, Any]]] | None = None
    aplicar_edicion: (
        Callable[[MDAPipelineState, dict[str, Any]], tuple[dict[str, Any] | None, str | None]] | None
    ) = None
    candidatos: int = 1
    puntuar: Callable[[MDAPipelineState, dict[str, Any]], Any] | None = None
    repara_en: LayerName | None = None
    # ADR-061: verificacion posterior al Micro-QA determinista (la semantica del CIM). Devuelve la
    # retroalimentacion si rechaza y los tokens que gasto, que se suman a la capa.
    verificar: Callable[[MDAPipelineState, dict[str, Any]], tuple[str | None, dict[str, int]]] | None = None

    @property
    def con_revision(self) -> bool:
        """Si el grafo inserta un nodo de revision humana tras esta capa."""
        return self.reparable if self.revisable is None else self.revisable

    @property
    def esquema_del_artefacto(self) -> type[BaseModel]:
        """Contrato del artefacto guardado: el que valida las ediciones humanas."""
        return self.esquema_aprobado or self.schema

    @property
    def sin_candidato(self) -> str | None:
        return self.paquete.diagnostico("sin_candidato") if self.paquete else None

    @property
    def agent_node(self) -> str:
        return f"{self.layer.value.lower()}_agente"

    @property
    def qa_node(self) -> str:
        return f"{self.layer.value.lower()}_qa"


def _acumular_tokens(
    previo: dict[str, dict[str, int]], layer: LayerName, adicion: dict[str, int]
) -> dict[str, dict[str, int]]:
    """Suma los tokens de un intento al total de la capa y devuelve un mapa nuevo."""
    actualizado = {capa: dict(valores) for capa, valores in previo.items()}
    destino = actualizado.setdefault(
        layer.value, {"input": 0, "output": 0, "total": 0}
    )
    # Tambien `cache_read` y `cache_creation` cuando el proveedor los informa: el
    # costo de la ejecucion los cobra a otro precio (M0).
    for clave, valor in adicion.items():
        destino[clave] = destino.get(clave, 0) + int(valor)
    return actualizado


def _acumular_tiempo(
    previo: dict[str, float], layer: LayerName, segundos: float
) -> dict[str, float]:
    """Suma la latencia de un intento al acumulado de la capa."""
    actualizado = dict(previo)
    actualizado[layer.value] = round(actualizado.get(layer.value, 0.0) + segundos, 3)
    return actualizado


def _registrar_evento(run_id: str | None, evento: dict[str, Any]) -> None:
    """Guarda el evento en la base en cuanto ocurre.

    Si falla, solo avisa: no detiene la ejecucion.
    """
    if not run_id:
        return
    try:
        state_repository.append_event(run_id, evento)
    except Exception as exc:  # noqa: BLE001
        logger.warning("No se pudo registrar el evento en Atlas: %s", exc)


def _emitir_inicio(
    spec: LayerSpec, run_id: str | None, intento: int, feedback: str | None
) -> dict[str, Any]:
    """Anota el inicio de un intento antes de llamar al modelo, para que el stream muestre que capa trabaja."""
    evento = make_event(
        EventType.REPAIR_ATTEMPT if feedback else EventType.LAYER_STARTED,
        spec.layer,
        attempt=intento,
        detail=(
            {"origen": "revision_humana"}
            if feedback and feedback.startswith(MARCA_REVISION_HUMANA)
            else {"origen": "ejecucion"}
            if feedback and feedback.startswith(MARCA_EJECUCION)
            else {"con_comentario_revisor": True}
            if feedback and ENCABEZADO_COMENTARIOS_REVISOR in feedback
            else None
        ),
    )
    _registrar_evento(run_id, evento)
    return evento


def _emitir_fin_generacion(
    spec: LayerSpec,
    run_id: str | None,
    intento: int,
    resultado: Any,
    **extra: Any,
) -> dict[str, Any]:
    """Evento con el costo y el resultado de transporte de una invocacion."""
    evento = make_event(
        EventType.GENERATION_FINISHED,
        spec.layer,
        attempt=intento,
        detail={
            "tokens": resultado.token_usage,
            "segundos": round(resultado.elapsed, 2),
            "error_transporte": resultado.transport_error,
            **extra,
        },
    )
    _registrar_evento(run_id, evento)
    return evento


def _origenes_de_cuerpos(candidato: dict[str, Any] | None) -> dict[str, int]:
    """`{plantilla, ocl, llm}` -> cuantas operaciones tienen cada origen de cuerpo."""
    cuenta = {"plantilla": 0, "ocl": 0, "llm": 0}
    for decision in (candidato or {}).get("cuerpos", []):
        cuenta[str(decision.get("origen"))] = cuenta.get(str(decision.get("origen")), 0) + 1
    return cuenta


def _tras_fallo_de_transporte(state: MDAPipelineState, error: str) -> dict[str, Any]:
    """Estado tras un fallo de red o de la API: cuenta el intento pero conserva el candidato y el aviso anteriores."""
    return {
        "pending_output": state.get("pending_output"),
        "pending_raw": state.get("pending_raw"),
        "pending_diagnostic": f"{MARCA_FALLO_TRANSPORTE} {error}",
        "validation_errors": [error],
    }


def _paquete(spec: LayerSpec) -> Paquete:
    if spec.paquete is None:
        raise ValueError(f"La capa {spec.layer.value} invoca a un modelo y no tiene prompts.")
    return spec.paquete


def _validar(
    spec: LayerSpec,
    state: MDAPipelineState,
    candidato: dict[str, Any] | None,
    diagnostico: str | None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Micro-QA de una capa: valida el candidato y, si hace falta, lo ensambla.

    Lo usan el nodo QA y la seleccion de candidatos.
    """
    contexto = spec.build_context(state) if spec.build_context else None
    artefacto, feedback = validate_candidate(
        spec.schema,
        candidato,
        context=contexto,
        diagnostico=diagnostico,
        sin_candidato=spec.sin_candidato,
    )
    if artefacto is not None and spec.ensamblar is not None:
        # El candidato valido se completa con los artefactos previos; el resultado
        # se revalida con su propio contrato, que nunca deberia rechazarlo.
        artefacto, feedback = validate_candidate(
            spec.esquema_del_artefacto, spec.ensamblar(state, artefacto), context=contexto
        )
    return artefacto, feedback


def rechazos_previos(state: MDAPipelineState) -> list[str]:
    """Los rechazos de la capa en curso antes del vigente (M3, D13)."""
    vigente = state.get("feedback")
    return [r for r in state.get("historial_rechazos") or [] if r != vigente]


def _ronda_de_candidatos(
    spec: LayerSpec,
    state: MDAPipelineState,
    peticion: str,
    intento: int,
    llm: BaseChatModel | None,
) -> tuple[Any, dict[str, Any]]:
    """Mejor de N (M3): K candidatos en paralelo y el elegido, con el detalle del evento."""
    from agents.seleccion import mejor_de_n
    from config.settings import get_settings

    if llm is None:
        from config.llm_factory import get_llm

        llm = get_llm()

    def invocar(motor: Any, indice: int) -> Any:
        return invoke_once(
            schema=spec.schema,
            system_prompt=spec.system_prompt,
            user_prompt=peticion,
            layer=spec.layer,
            paquete=_paquete(spec),
            run_id=state.get("run_id"),
            attempt=intento,
            llm=motor,
        )

    resultado, candidatos, elegido = mejor_de_n(
        spec.candidatos,
        invocar,
        lambda llamada: _validar(spec, state, llamada.candidate, llamada.parsing_error),
        llm,
        get_settings().temperatura_candidatos,
        (lambda artefacto: spec.puntuar(state, artefacto)) if spec.puntuar else None,
    )
    logger.info(
        "Capa %s: %d candidatos, validos %d, elegido el %d",
        spec.layer.value,
        len(candidatos),
        sum(c.valido for c in candidatos),
        elegido.indice,
        extra=layer_context(state.get("run_id"), spec.layer.value, intento),
    )
    return resultado, {"candidatos": [c.resumen() for c in candidatos], "elegido": elegido.indice}


def make_agent_node(spec: LayerSpec, llm: BaseChatModel | None = None) -> NodeFn:
    """Crea el nodo agente de una capa: llama al modelo, deja un candidato sin validar y cuenta el intento."""

    def nodo_agente(state: MDAPipelineState) -> dict[str, Any]:
        """Un intento: arma el pedido (con el rechazo anterior si es reintento), llama al modelo y anota tokens y tiempo."""
        run_id = state.get("run_id")
        intento = attempts_for(state, spec.layer) + 1
        feedback = con_comentarios_del_revisor(state.get("feedback"), state, spec.layer.value)
        contexto = layer_context(run_id, spec.layer.value, intento)

        # La retroalimentacion presente en el estado es la senal de que este es
        # un reintento: la coloco el nodo Micro-QA al rechazar el candidato.
        peticion = spec.build_user_prompt(state)
        caracteres_peticion = len(peticion)
        if feedback:
            # Un rechazo del Micro-QA adjunta la respuesta rechazada, para corregirla en
            # vez de rehacerla (ADR-028). Una regeneracion del revisor ya trae el
            # artefacto en su retroalimentacion (graph/revision.py).
            rechazado = (
                None
                if feedback.startswith(MARCA_REVISION_HUMANA)
                else state.get("pending_output")
            )
            peticion = build_repair_prompt(
                peticion,
                feedback,
                intento,
                _paquete(spec),
                candidato=rechazado,
                # Los rechazos anteriores de la capa, para no oscilar (M3, D13).
                previos=None if rechazado is None else rechazos_previos(state),
            )

        inicio = _emitir_inicio(spec, run_id, intento, feedback)

        seleccion: dict[str, Any] = {}
        if spec.candidatos > 1 and not (feedback and feedback.startswith(MARCA_REVISION_HUMANA)):
            # Mejor de N (M3) en cada ronda: en una reparacion, los K corrigen al rechazado
            # elegido. Solo con la primera ronda, el medio y el complejo de la regresion
            # no tuvieron ningun valido y el puntaje no llego a aplicarse. Una
            # regeneracion del revisor pide uno: el humano dijo que cambiar.
            resultado, detalle = _ronda_de_candidatos(spec, state, peticion, intento, llm)
            seleccion = {"seleccion": detalle}
        else:
            resultado = invoke_once(
                schema=spec.schema,
                system_prompt=spec.system_prompt,
                user_prompt=peticion,
                layer=spec.layer,
                paquete=_paquete(spec),
                run_id=run_id,
                attempt=intento,
                llm=llm,
            )

        # El tamano de la peticion es la medida de la proyeccion de contexto (fase C):
        # lo que la capa recibe, sin el rol, que es fijo.
        fin = _emitir_fin_generacion(
            spec,
            run_id,
            intento,
            resultado,
            caracteres_peticion=caracteres_peticion,
            metodo=resultado.metodo,
            **seleccion,
        )

        actualizacion: dict[str, Any] = {
            "current_layer": spec.layer,
            "pending_output": resultado.candidate,
            "pending_raw": resultado.raw,
            "pending_diagnostic": resultado.parsing_error,
            "attempts": bump_attempt(state, spec.layer),
            "token_usage": _acumular_tokens(
                state.get("token_usage", {}), spec.layer, resultado.token_usage
            ),
            "timings": _acumular_tiempo(
                state.get("timings", {}), spec.layer, resultado.elapsed
            ),
            "events": [inicio, fin],
        }

        if resultado.transport_error:
            logger.error(
                "Capa %s: fallo de transporte en el intento %d",
                spec.layer.value,
                intento,
                extra=contexto,
            )
            actualizacion.update(_tras_fallo_de_transporte(state, resultado.transport_error))

        return actualizacion

    nodo_agente.__name__ = spec.agent_node
    return nodo_agente


def make_qa_node(spec: LayerSpec) -> NodeFn:
    """Crea el nodo Micro-QA de una capa: valida el candidato y marca `is_valid` y el aviso para el reintento."""

    def nodo_qa(state: MDAPipelineState) -> dict[str, Any]:
        """Si el candidato es valido lo guarda como artefacto; si no, deja el error para el reintento."""
        run_id = state.get("run_id")
        intento = attempts_for(state, spec.layer)
        contexto = layer_context(run_id, spec.layer.value, intento)

        diagnostico_previo = state.get("pending_diagnostic") or ""
        if diagnostico_previo.startswith(MARCA_FALLO_TRANSPORTE):
            # Sin respuesta no hay nada que validar: el intento cuenta y la
            # retroalimentacion vigente (la del ultimo rechazo, si lo hubo) se mantiene.
            evento = make_event(
                EventType.VALIDATION_FAILED,
                spec.layer,
                attempt=intento,
                detail={"errores": diagnostico_previo, "fallo_de_transporte": True},
            )
            _registrar_evento(run_id, evento)
            return {
                "is_valid": False,
                "feedback": state.get("feedback"),
                "pending_diagnostic": None,
                "validation_errors": [f"[{spec.layer.value} intento {intento}] {diagnostico_previo}"],
                "events": [evento],
            }

        # El contexto trae los artefactos de capas anteriores que los validadores
        # cruzados consultan. Se construye a partir del estado en cada ejecucion
        # del nodo, de modo que siempre refleje lo ya aprobado.
        artefacto, feedback = _validar(
            spec, state, state.get("pending_output"), state.get("pending_diagnostic")
        )
        gasto: dict[str, Any] = {}
        if artefacto is not None and spec.verificar is not None:
            # ADR-061: solo un artefacto que paso el Micro-QA determinista se revisa por su significado.
            rechazo, tokens = spec.verificar(state, artefacto)
            if tokens:
                gasto["token_usage"] = _acumular_tokens(state.get("token_usage", {}), spec.layer, tokens)
            if rechazo:
                artefacto, feedback = None, rechazo

        if artefacto is not None:
            logger.info(
                "Micro-QA aprobo la capa %s en el intento %d",
                spec.layer.value,
                intento,
                extra=contexto,
            )
            evento = make_event(
                EventType.LAYER_COMPLETED,
                spec.layer,
                attempt=intento,
                detail={"reparado": intento > 1},
            )
            _registrar_evento(run_id, evento)

            if run_id:
                try:
                    state_repository.save_artifact(run_id, spec.layer, artefacto)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("No se pudo persistir el artefacto: %s", exc)

            aprobado: dict[str, Any] = {
                spec.state_key: artefacto,
                "is_valid": True,
                "feedback": None,
                # El candidato ya fue promovido a artefacto: limpiarlo evita que
                # un nodo posterior lo confunda con su propia entrada.
                "pending_output": None,
                "pending_raw": None,
                "pending_diagnostic": None,
                # La capa siguiente empieza sin rechazos previos (M3).
                "historial_rechazos": [],
                "events": [evento],
                **gasto,
            }

            if spec.on_success is not None:
                # Se ejecuta despues de validar y de persistir, nunca antes: un
                # efecto secundario sobre un artefacto rechazado seria irreversible.
                try:
                    efecto = dict(spec.on_success(state, artefacto))
                    # Los eventos del efecto se suman a los del Micro-QA, no los reemplazan.
                    eventos_del_efecto = efecto.pop("events", [])
                    aprobado.update(efecto)
                    aprobado["events"] = [*aprobado["events"], *eventos_del_efecto]
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "El efecto posterior de la capa %s fallo: %s",
                        spec.layer.value,
                        exc,
                    )

            return aprobado

        logger.warning(
            "Micro-QA rechazo la capa %s en el intento %d:\n%s",
            spec.layer.value,
            intento,
            feedback,
            extra=contexto,
        )
        evento = make_event(
            EventType.VALIDATION_FAILED,
            spec.layer,
            attempt=intento,
            detail={"errores": feedback, "salida_cruda": state.get("pending_raw")},
        )
        _registrar_evento(run_id, evento)

        return {
            "is_valid": False,
            "feedback": feedback,
            "historial_rechazos": [*(state.get("historial_rechazos") or []), feedback],
            "validation_errors": [f"[{spec.layer.value} intento {intento}] {feedback}"],
            "events": [evento],
            **gasto,
        }

    nodo_qa.__name__ = spec.qa_node
    return nodo_qa


def make_code_node(spec: LayerSpec, llm: BaseChatModel | None = None) -> NodeFn:
    """Crea el nodo agente de la capa CODE. El candidato es el esqueleto de plantillas mas los cuerpos del modelo.

    Un error de plantillas no se reintenta: se marca como defecto de configuracion.
    """
    from agents.code_agent import generar_candidato
    from services.m2t_service import MARCA_DEFECTO_PLANTILLA, ErrorDePlantillas

    # El paquete se toma de la especificacion, igual que en las demas
    # capas, para que se resuelva en el registro y no aqui.
    paquete = _paquete(spec)

    def nodo_code(state: MDAPipelineState) -> dict[str, Any]:
        """Un intento de la capa CODE, incluidas las rondas de reparacion que pide la Macro-QA."""
        run_id = state.get("run_id")
        intento = attempts_for(state, spec.layer) + 1
        feedback = con_comentarios_del_revisor(state.get("feedback"), state, spec.layer.value)
        contexto = layer_context(run_id, spec.layer.value, intento)

        base: dict[str, Any] = {
            "current_layer": spec.layer,
            "attempts": bump_attempt(state, spec.layer),
            "reparar_en_ejecucion": False,
        }
        # M4: la Macro-QA devolvio cuerpos que fallan al sondearlos. Se corrige el codigo
        # aprobado: la memoria C3 conserva sus cuerpos y pide de nuevo los senalados.
        en_ejecucion = bool(feedback and feedback.startswith(MARCA_EJECUCION))
        if not feedback or feedback.startswith(MARCA_REVISION_HUMANA):
            rechazado = None
        else:
            rechazado = state.get("code") if en_ejecucion else state.get("pending_output")

        inicio = _emitir_inicio(spec, run_id, intento, feedback)

        try:
            # MDA estricto (M1): el codigo se genera SOLO desde el PSM.
            resultado, candidato = generar_candidato(
                psm=state.get("psm") or {},
                feedback=feedback,
                intento=intento,
                run_id=run_id,
                llm=llm,
                paquete=paquete,
                # C3: el candidato rechazado, para conservar sus cuerpos validos. Una
                # regeneracion pedida por el revisor parte de cero.
                rechazado=rechazado,
                # Los rechazos anteriores viajan aparte: el C3 lee del vigente que
                # operaciones volver a pedir, y los previos no deben ampliarlas (M3).
                previos=rechazos_previos(state),
                # M6e: los cuerpos de la ejecucion de origen cuyo contrato no cambio.
                heredados=(state.get("herencia") or {}).get("cuerpos"),
            )
        except ErrorDePlantillas as exc:
            logger.error(
                "Capa %s: defecto del motor de plantillas en el intento %d: %s",
                spec.layer.value,
                intento,
                exc,
                extra=contexto,
            )
            evento = make_event(
                EventType.VALIDATION_FAILED,
                spec.layer,
                attempt=intento,
                detail={"errores": str(exc), "defecto_de_plantilla": True},
            )
            _registrar_evento(run_id, evento)
            # No hay candidato ni llamada al modelo: cero tokens gastados. Se emite
            # como rechazo para que el flujo siga siendo el mismo, y la marca
            # permite al nodo terminal clasificarlo como defecto de configuracion.
            return {
                **base,
                "pending_output": None,
                "pending_raw": None,
                "pending_diagnostic": str(exc),
                "is_valid": False,
                "feedback": str(exc),
                "validation_errors": [
                    f"[{spec.layer.value} intento {intento}] {MARCA_DEFECTO_PLANTILLA} {exc}"
                ],
                "events": [inicio, evento],
            }

        fin = _emitir_fin_generacion(
            spec,
            run_id,
            intento,
            resultado,
            archivos=len(candidato["archivos"]) if candidato else 0,
            caracteres_peticion=resultado.caracteres_peticion,
            # Cuantos cuerpos salieron del PIM y cuantos del modelo (R2-F3).
            cuerpos=_origenes_de_cuerpos(candidato),
            # Reparacion con memoria (C3): que se volvio a pedir y que se conservo.
            regenerados=resultado.regenerados,
            conservados=resultado.conservados,
            # M6e: cuerpos reutilizados de la ejecucion de origen, sin llamar al modelo.
            heredados=resultado.heredados,
            metodo=resultado.metodo,
        )

        actualizacion: dict[str, Any] = {
            **base,
            "pending_output": candidato,
            "pending_raw": resultado.raw,
            "pending_diagnostic": resultado.parsing_error,
            "token_usage": _acumular_tokens(
                state.get("token_usage", {}), spec.layer, resultado.token_usage
            ),
            "timings": _acumular_tiempo(
                state.get("timings", {}), spec.layer, resultado.elapsed
            ),
            "events": [inicio, fin],
        }

        if resultado.transport_error:
            logger.error(
                "Capa %s: fallo de transporte en el intento %d",
                spec.layer.value,
                intento,
                extra=contexto,
            )
            actualizacion.update(_tras_fallo_de_transporte(state, resultado.transport_error))

        return actualizacion

    nodo_code.__name__ = spec.agent_node
    return nodo_code


class LotesDeLog:
    """Junta las lineas de salida de Docker en lotes, para no llenar la bitacora con un evento por linea.

    Publica un lote cada cierto tiempo o numero de lineas, y al terminar cada etapa.
    """

    def __init__(
        self,
        publicar: Callable[[str, list[str]], None],
        intervalo_s: float = 1.0,
        maximo_lote: int = 50,
        maximo_por_etapa: int = 2000,
        longitud_linea: int = 500,
    ) -> None:
        self._publicar = publicar
        self._intervalo = intervalo_s
        self._maximo_lote = maximo_lote
        self._maximo_por_etapa = maximo_por_etapa
        self._longitud = longitud_linea
        self._pendientes: dict[str, list[str]] = {}
        self._totales: dict[str, int] = {}
        self._ultimo: dict[str, float] = {}
        self._lock = threading.Lock()

    def agregar(self, etapa: str, linea: str) -> None:
        if not linea.strip():
            # BuildKit separa sus pasos con lineas vacias: no aportan al stream.
            return
        with self._lock:
            total = self._totales.get(etapa, 0)
            if total > self._maximo_por_etapa:
                return
            self._totales[etapa] = total + 1
            if total == self._maximo_por_etapa:
                linea = f"[... salida truncada tras {self._maximo_por_etapa} lineas ...]"
            elif len(linea) > self._longitud:
                linea = linea[: self._longitud] + " [...]"
            pendientes = self._pendientes.setdefault(etapa, [])
            pendientes.append(linea)
            ahora = time.monotonic()
            vencido = ahora - self._ultimo.setdefault(etapa, ahora) >= self._intervalo
            if len(pendientes) < self._maximo_lote and not vencido:
                return
            lote = self._extraer(etapa, ahora)
        self._publicar(etapa, lote)

    def vaciar(self, etapa: str) -> None:
        with self._lock:
            lote = self._extraer(etapa, time.monotonic())
        if lote:
            self._publicar(etapa, lote)

    def vaciar_todo(self) -> None:
        with self._lock:
            etapas = list(self._pendientes)
        for etapa in etapas:
            self.vaciar(etapa)

    def _extraer(self, etapa: str, ahora: float) -> list[str]:
        lote = self._pendientes.pop(etapa, [])
        self._ultimo[etapa] = ahora
        return lote


def make_docker_node(spec: LayerSpec, llm: BaseChatModel | None = None) -> NodeFn:
    """Crea el nodo de la capa DOCKER: corre la Macro-QA y deja su informe como candidato.

    Un fallo del propio prototipo se marca como defecto de configuracion.
    """
    from pydantic import ValidationError

    from agents.qa_agent import ejecutar_macro_qa
    from services.m2t_service import MARCA_DEFECTO_PLANTILLA

    # Desde R2-F3b la capa infiere una cosa: el plan de aceptacion (ADR-031).

    def nodo_docker(state: MDAPipelineState) -> dict[str, Any]:
        run_id = state.get("run_id")
        intento = attempts_for(state, spec.layer) + 1
        contexto = layer_context(run_id, spec.layer.value, intento)
        eventos: list[dict[str, Any]] = []

        lotes = LotesDeLog(
            lambda etapa, lineas: _registrar_evento(
                run_id,
                make_event(
                    EventType.MACRO_QA_LOG,
                    spec.layer,
                    attempt=intento,
                    detail={"etapa": etapa, "lineas": lineas},
                ),
            )
        )

        def notificar(etapa: Any) -> None:
            # Lo que quede de su salida se publica antes que la etapa misma, para
            # que el cliente reciba los logs de una etapa antes de su resultado.
            lotes.vaciar(etapa.nombre.value)
            # Cada etapa se registra en cuanto termina: la Macro-QA tarda minutos, y
            # la bitacora debe reflejar su avance mientras ocurre.
            evento = make_event(
                EventType.MACRO_QA_STAGE,
                spec.layer,
                attempt=intento,
                detail=etapa.model_dump(mode="json"),
            )
            _registrar_evento(run_id, evento)
            eventos.append(evento)

        inicio = make_event(EventType.LAYER_STARTED, spec.layer, attempt=intento)
        _registrar_evento(run_id, inicio)

        candidato: dict[str, Any] | None = None
        diagnostico: str | None = None
        # M4: el plan de aceptacion se pide una vez; las rondas de reparacion lo reutilizan.
        plan: dict[str, Any] = {"vigente": state.get("plan_aceptacion")}
        cronometro = time.perf_counter()
        try:
            informe = ejecutar_macro_qa(
                dict(state),
                notificar=notificar,
                notificar_log=lambda etapa, linea: lotes.agregar(etapa.value, linea),
                paquete_aceptacion=spec.paquete,
                llm=llm,
                plan_previo=plan["vigente"],
                al_planificar=lambda nuevo: plan.update(vigente=nuevo),
            )
            # Se valida aqui, ademas de en el Micro-QA, para distinguir un informe
            # defectuoso —defecto del prototipo— de cualquier otro rechazo.
            spec.schema.model_validate(informe)
            candidato = informe
        except ValidationError as exc:
            diagnostico = (
                f"{MARCA_DEFECTO_PLANTILLA} El informe de la Macro-QA no cumple su "
                f"propio esquema: {exc}"
            )
        except Exception as exc:  # noqa: BLE001
            diagnostico = (
                f"{MARCA_DEFECTO_PLANTILLA} La Macro-QA fallo por un defecto del "
                f"prototipo: {type(exc).__name__}: {exc}"
            )
        segundos = time.perf_counter() - cronometro
        lotes.vaciar_todo()

        if diagnostico:
            logger.error("Capa %s: %s", spec.layer.value, diagnostico, extra=contexto)
        else:
            logger.info(
                "Macro-QA terminada: veredicto %s, nivel %s",
                candidato["veredicto"],
                candidato["nivel_alcanzado"],
                extra=contexto,
            )

        aceptacion = (candidato or {}).get("aceptacion") or {}
        tokens = aceptacion.get("tokens") or {}
        intentos = bump_attempt(state, spec.layer)
        # C1 (F13): cada reparacion del plan de aceptacion es un intento mas de la capa.
        intentos[spec.layer.value] += max(0, (aceptacion.get("intentos") or 0) - 1)
        return {
            "current_layer": spec.layer,
            "attempts": intentos,
            "pending_output": candidato,
            "pending_raw": None,
            "pending_diagnostic": diagnostico,
            "plan_aceptacion": plan["vigente"],
            "timings": _acumular_tiempo(state.get("timings", {}), spec.layer, segundos),
            "token_usage": _acumular_tokens(state.get("token_usage", {}), spec.layer, tokens)
            if tokens else state.get("token_usage", {}),
            "events": [inicio, *eventos],
        }

    nodo_docker.__name__ = spec.agent_node
    return nodo_docker


def make_transform_node(spec: LayerSpec, llm: BaseChatModel | None = None) -> NodeFn:
    """Crea el nodo de una capa que se deriva sin IA (el PSM).

    Si falla, el defecto esta en la entrada.
    """
    from schemas.layers.pim import MARCA_DEFECTO_ORIGEN

    if spec.transformar is None:
        raise ValueError(f"La capa {spec.layer.value} no declara su transformacion.")

    def nodo_transformacion(state: MDAPipelineState) -> dict[str, Any]:
        run_id = state.get("run_id")
        intento = attempts_for(state, spec.layer) + 1
        inicio = _emitir_inicio(spec, run_id, intento, None)
        base: dict[str, Any] = {
            "current_layer": spec.layer,
            "attempts": bump_attempt(state, spec.layer),
            "pending_raw": None,
        }
        tiempo = time.perf_counter()
        try:
            artefacto, detalle = spec.transformar(state)
        except Exception as exc:  # noqa: BLE001 - cualquier fallo es un defecto de origen
            diagnostico = (
                f"{MARCA_DEFECTO_ORIGEN} La transformacion determinista de "
                f"{spec.layer.value} no pudo derivar el artefacto: {exc}"
            )
            logger.error(diagnostico, extra=layer_context(run_id, spec.layer.value, intento))
            return {**base, "pending_output": None, "pending_diagnostic": diagnostico, "events": [inicio]}

        evento = make_event(
            EventType.GENERATION_FINISHED,
            spec.layer,
            attempt=intento,
            detail={
                "tokens": {"input": 0, "output": 0, "total": 0},
                "segundos": round(time.perf_counter() - tiempo, 3),
                "error_transporte": None,
                "determinista": True,
                **detalle,
            },
        )
        _registrar_evento(run_id, evento)
        return {
            **base,
            "pending_output": artefacto,
            "pending_diagnostic": None,
            "timings": _acumular_tiempo(
                state.get("timings", {}), spec.layer, time.perf_counter() - tiempo
            ),
            "events": [inicio, evento],
        }

    nodo_transformacion.__name__ = spec.agent_node
    return nodo_transformacion


def build_agent_node(spec: LayerSpec, llm: BaseChatModel | None = None) -> NodeFn:
    """Elige el nodo agente de la capa: el propio, el de transformacion o el generico."""
    fabrica = spec.agent_factory or (
        make_transform_node if spec.transformar is not None else make_agent_node
    )
    return fabrica(spec, llm)
