"""Estado compartido del pipeline (`MDAPipelineState`): lo unico por lo que se comunican los nodos del grafo.

Tambien define las capas, los estados de una ejecucion, los tipos de evento y funciones para crear
el estado inicial y los eventos.
"""

from __future__ import annotations

import operator
from datetime import datetime, timezone
from enum import Enum
from typing import Annotated, Any, TypedDict
from uuid import uuid4


class LayerName(str, Enum):
    """Capas del pipeline MDA, en orden de ejecucion."""

    # Primer paso del CIM (ADR-027): la lista de requisitos que el usuario aprueba,
    # con las dudas que el agente no pudo resolver.
    REQUISITOS = "REQUISITOS"
    # Segundo paso del CIM: el modelo del negocio sobre la lista aprobada.
    CIM = "CIM"
    PIM = "PIM"
    # Decision arquitectonica entre el PIM y el PSM (ADR-020): el agente recomienda
    # un estilo y el usuario elige.
    ARQ = "ARQ"
    # Patrones de diseño (ADR-020): donde aplicar Strategy. Desde M1 (ADR-039) es una
    # marca sobre el PIM y va antes del PSM, que lleva las politicas al codigo.
    PATRONES = "PATRONES"
    PSM = "PSM"
    CODE = "CODE"
    DOCKER = "DOCKER"
    # No es una capa: el agente del chat de refinamiento de REQUISITOS y CIM (C4). Esta
    # en el enum porque sus prompts se versionan en Atlas como los de las capas; no
    # figura en `ordered()`, de modo que el grafo no lo conoce.
    EDITOR = "EDITOR"

    @classmethod
    def ordered(cls) -> list[LayerName]:
        return [cls.REQUISITOS, cls.CIM, cls.PIM, cls.ARQ, cls.PATRONES, cls.PSM, cls.CODE, cls.DOCKER]

    def next_layer(self) -> LayerName | None:
        """Capa siguiente, o None si es la ultima. Lo consume el router."""
        secuencia = self.ordered()
        indice = secuencia.index(self)
        return secuencia[indice + 1] if indice + 1 < len(secuencia) else None


class RunStatus(str, Enum):
    """Estado de una ejecucion completa del pipeline."""

    PENDING = "pendiente"
    RUNNING = "corriendo"
    COMPLETED = "completado"
    FAILED = "fallido"
    # Se agotaron los reintentos de autocorreccion en alguna capa: el
    # resultado se conserva para el analisis, pero no se considera valido.
    EXHAUSTED = "agotado"
    # La incoherencia proviene del artefacto de ENTRADA y no del intento actual:
    # una historia del CIM que no pudo formalizarse como operacion del PIM, por
    # ejemplo. Como el pipeline es unidireccional, el sistema no puede repararla
    # retrocediendo, de modo que se detiene y lo reporta. Se distingue de
    # EXHAUSTED porque el diagnostico es otro: no es que el modelo no converja,
    # es que la entrada es defectuosa.
    SOURCE_DEFECT = "defecto_origen"
    # El fallo esta en el prototipo y no en el modelo ni en la entrada: una
    # plataforma sin plantillas, o una plantilla defectuosa. Se distingue porque no
    # debe contar como error del pipeline en las metricas de evaluacion. Un motor
    # determinista falla siempre igual, de modo que atribuir su fallo al LLM
    # falsearia la comparativa del Objetivo 3.
    CONFIG_DEFECT = "defecto_configuracion"
    # Detenida a peticion del usuario desde la API. La cancelacion es cooperativa:
    # se comprueba entre nodos, de modo que ningun nodo queda interrumpido a mitad
    # y la limpieza de la Macro-QA siempre termina.
    CANCELLED = "cancelado"
    # Suspendida en un nodo de revision humana (ADR-019): el grafo esta en el
    # checkpointer y espera la decision del revisor. No es terminal: al reanudarse
    # vuelve a `corriendo`. Tampoco ocupa un hilo mientras espera.
    WAITING_REVIEW = "esperando_revision"


class EventType(str, Enum):
    """Tipos de evento de la bitacora, compartidos con el frontend via SSE."""

    RUN_STARTED = "ejecucion_iniciada"
    # Se emite ANTES de invocar al modelo (desde la Fase 7), para que el stream
    # muestre que capa esta trabajando mientras trabaja, y no al terminar.
    LAYER_STARTED = "capa_iniciada"
    # La invocacion del modelo termino: lleva tokens, segundos y, si lo hubo, el
    # error de transporte del intento. Separado del inicio porque esos datos solo
    # existen despues de la llamada.
    GENERATION_FINISHED = "generacion_terminada"
    LAYER_COMPLETED = "capa_completada"
    VALIDATION_FAILED = "validacion_fallida"
    REPAIR_ATTEMPT = "intento_reparacion"
    # Una etapa de la Macro-QA terminada (construccion, arranque, DDL...). Se emite
    # en cuanto ocurre, porque la capa DOCKER tarda minutos y la interfaz de la
    # Fase 7 debe poder mostrar su avance y no solo su resultado.
    MACRO_QA_STAGE = "etapa_macro_qa"
    # Un lote de lineas de salida de Docker mientras una etapa corre. Solo se
    # registra en la bitacora de Atlas, para el stream; no entra en `events` del
    # estado, que es la fuente de las metricas (ADR-014).
    MACRO_QA_LOG = "log_macro_qa"
    # El grafo se suspendio para que un humano revise el artefacto de una capa
    # (ADR-019). Lo emite quien detecta la suspension, no el nodo: el nodo se
    # reejecuta al reanudarse y lo duplicaria.
    REVIEW_REQUESTED = "revision_solicitada"
    # El revisor aprobo, edito o pidio regenerar. Lleva la decision y los cambios.
    REVIEW_RESOLVED = "revision_resuelta"
    RUN_COMPLETED = "ejecucion_completada"
    RUN_FAILED = "ejecucion_fallida"
    RUN_CANCELLED = "ejecucion_cancelada"


# Estados tras los cuales una ejecucion ya no emitira mas eventos. Los consume el
# stream SSE para saber cuando cerrar, y el gestor de ejecuciones para rechazar la
# cancelacion de algo que ya termino.
ESTADOS_TERMINALES: frozenset[RunStatus] = frozenset(
    {
        RunStatus.COMPLETED,
        RunStatus.FAILED,
        RunStatus.EXHAUSTED,
        RunStatus.SOURCE_DEFECT,
        RunStatus.CONFIG_DEFECT,
        RunStatus.CANCELLED,
    }
)



def es_estado_terminal(estado: RunStatus | str | None) -> bool:
    """Si la ejecucion ya termino y no emitira mas eventos.

    Acepta el estado como texto, que es como llega de la base.
    """
    if estado is None:
        return False
    try:
        return RunStatus(estado) in ESTADOS_TERMINALES
    except ValueError:
        return False


# Eventos que cierran la bitacora de una ejecucion: siempre son los ultimos.
EVENTOS_TERMINALES: frozenset[str] = frozenset(
    {
        EventType.RUN_COMPLETED.value,
        EventType.RUN_FAILED.value,
        EventType.RUN_CANCELLED.value,
    }
)


class MDAPipelineState(TypedDict, total=False):
    """Estado compartido por todos los nodos del grafo.

    `total=False`: los nodos emiten actualizaciones parciales, nunca el
    estado completo.
    """

    # --- Identidad y entrada ---------------------------------------------
    run_id: str
    nl_requirements: str
    created_at: str
    status: RunStatus

    # --- Artefactos por capa (JSON validado) ------------------------------
    # Requisitos aprobados (primer paso del CIM, ADR-027), con las dudas del agente y
    # las respuestas del usuario.
    requisitos: dict[str, Any] | None
    cim: dict[str, Any] | None
    pim: dict[str, Any] | None
    # Recomendacion del agente arquitecto y estilo elegido por el usuario.
    arq: dict[str, Any] | None
    psm: dict[str, Any] | None
    # Patrones de diseno recomendados y elegidos (estrategias por regla de calculo).
    patrones: dict[str, Any] | None
    # Artefacto de la capa de codigo: inventario de archivos con su procedencia
    # (plantilla, modelo o ambos), tal como el Micro-QA lo aprobo.
    code: dict[str, Any] | None
    # M6e: lo que una ejecucion desde un PIM editado hereda de la de origen: las marcas
    # del PSM y los cuerpos del LLM por la huella de su contrato.
    herencia: dict[str, Any] | None
    # Vista plana del mismo artefacto: ruta relativa -> contenido. La consumen la
    # escritura en disco, el streaming de la Fase 7 y la construccion de la imagen
    # de la Fase 6, ninguna de las cuales necesita la procedencia de cada archivo.
    generated_files: dict[str, str] | None
    # Informe de la Macro-QA (capa DOCKER): hasta donde llego el sistema generado al
    # ejecutarse. Es un informe y no una puerta: no condiciona el estado final.
    docker_report: dict[str, Any] | None

    # --- Traspaso entre el nodo generador y el nodo Micro-QA --------------
    # Al materializarse el bucle como arista ciclica, generar y validar son
    # nodos distintos y deben comunicarse por el estado. `pending_output` es el
    # candidato SIN validar que produce el agente y consume el Micro-QA.
    pending_output: dict[str, Any] | None
    # Salida cruda del intento, para la bitacora: es la evidencia de la
    # alucinacion cuando el candidato resulta rechazado.
    pending_raw: str | None
    # Diagnostico del nodo generador cuando no logro extraer ningun candidato
    # (truncamiento, llamada malformada). Lo consume el Micro-QA como
    # retroalimentacion, porque es mas accionable que un "no interpretable".
    pending_diagnostic: str | None

    # --- Control del bucle de autocorreccion ------------------------------
    current_layer: LayerName
    # Intentos consumidos por capa: {"CIM": 1, "PIM": 3}. Contra esto el
    # router compara `max_self_healing_attempts` para cortar el bucle.
    attempts: dict[str, int]
    is_valid: bool
    # Mensaje de reparacion que se reinyecta al agente tras un fallo de
    # esquema. None cuando no hay nada que corregir.
    feedback: str | None
    # Historico acumulado de errores de validacion de toda la ejecucion:
    # es la metrica cruda de "consistencia iterativa".
    validation_errors: Annotated[list[str], operator.add]
    # Rechazos de la capa en curso desde su ultima aprobacion (M3, D13). La reparacion
    # los recibe todos y no solo el vigente, para no reintroducir lo ya corregido.
    historial_rechazos: list[str]

    # --- Reparacion en ejecucion (M4, ADR-042) ----------------------------
    # La Macro-QA encontro cuerpos del LLM que fallan al sondearlos y el grafo vuelve al
    # CODE para regenerarlos. Lo pone el Micro-QA de DOCKER y lo consume el CODE.
    reparar_en_ejecucion: bool
    # Un resumen por ronda de la Macro-QA: rutas, conformes y lo que se mando reparar.
    rondas_en_ejecucion: list[dict[str, Any]]
    # El plan de aceptacion de la primera ronda: las siguientes lo reutilizan.
    plan_aceptacion: dict[str, Any] | None
    # M5: los criterios de aceptacion congelados del caso (`services/aceptacion_congelada`).
    # Con ellos el plan se arma sobre un instrumento fijo y no sobre las historias del CIM.
    criterios_aceptacion: dict[str, Any] | None

    # --- Revision humana entre fases (ADR-019) ----------------------------
    # Ultima decision del revisor: la consulta el ruteo que sigue al nodo de
    # revision para volver al agente (regenerar) o avanzar (aprobar, editar).
    revision_decision: str | None
    # Intentos que la capa ya habia consumido cuando el revisor pidio regenerar.
    # El router descuenta esta base: una regeneracion pedida por un humano no
    # consume la cota de autocorreccion, que mide al motor y no al revisor.
    intentos_base: dict[str, int]
    # Regeneraciones pedidas por el revisor, por capa.
    regeneraciones: dict[str, int]
    # Comentarios del revisor que siguen vigentes, por capa. Se acumulan con cada
    # regeneracion y se borran al aprobar o editar. Si el candidato regenerado no
    # supera el Micro-QA, la reparacion los vuelve a recibir: sin esto, el pedido
    # del humano se perdia tras el primer rechazo automatico (R2-F1).
    comentarios_revisor: dict[str, list[str]]
    # Registro de cada revision resuelta: capa, decision, comentario y cambios.
    revisiones: Annotated[list[dict[str, Any]], operator.add]

    # --- Trazabilidad y metricas ------------------------------------------
    events: Annotated[list[dict[str, Any]], operator.add]
    # Consumo acumulado por capa: {"CIM": {"input": 1200, "output": 800}}.
    token_usage: dict[str, dict[str, int]]
    # Latencia en segundos por capa, incluyendo los reintentos.
    timings: dict[str, float]


def utc_now_iso() -> str:
    """Timestamp UTC en ISO-8601, formato unico de fechas del pipeline."""
    return datetime.now(timezone.utc).isoformat()


def new_run_id() -> str:
    """Identificador de ejecucion legible y ordenable por fecha."""
    return f"run-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{uuid4().hex[:6]}"


def initial_state(
    nl_requirements: str,
    run_id: str | None = None,
) -> MDAPipelineState:
    """Estado inicial completo para una nueva ejecucion del pipeline."""
    return MDAPipelineState(
        run_id=run_id or new_run_id(),
        nl_requirements=nl_requirements,
        created_at=utc_now_iso(),
        status=RunStatus.PENDING,
        requisitos=None,
        cim=None,
        pim=None,
        arq=None,
        psm=None,
        patrones=None,
        code=None,
        generated_files=None,
        docker_report=None,
        pending_output=None,
        pending_raw=None,
        pending_diagnostic=None,
        current_layer=LayerName.REQUISITOS,
        attempts={},
        is_valid=False,
        feedback=None,
        validation_errors=[],
        historial_rechazos=[],
        reparar_en_ejecucion=False,
        rondas_en_ejecucion=[],
        plan_aceptacion=None,
        criterios_aceptacion=None,
        revision_decision=None,
        intentos_base={},
        regeneraciones={},
        comentarios_revisor={},
        revisiones=[],
        events=[],
        token_usage={},
        timings={},
    )


def make_event(
    event_type: EventType,
    layer: LayerName | None = None,
    attempt: int | None = None,
    detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evento normalizado para la bitacora, MongoDB y el stream SSE."""
    return {
        "type": event_type.value,
        "layer": layer.value if layer else None,
        "attempt": attempt,
        "timestamp": utc_now_iso(),
        "detail": detail or {},
    }


def attempts_for(state: MDAPipelineState, layer: LayerName) -> int:
    """Intentos ya consumidos por una capa (0 si aun no se ejecuto)."""
    return state.get("attempts", {}).get(layer.value, 0)


def bump_attempt(state: MDAPipelineState, layer: LayerName) -> dict[str, int]:
    """Copia de los intentos con uno mas para la capa (no modifica el original)."""
    actualizado = dict(state.get("attempts", {}))
    actualizado[layer.value] = actualizado.get(layer.value, 0) + 1
    return actualizado
