"""Nodo de revision humana: pausa el grafo tras una capa hasta que una persona decide.

Puede aprobar, editar (se valida con el mismo Micro-QA) o pedir regenerar con un comentario.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from langgraph.types import interrupt

from agents.base import validate_candidate
from config.logging_config import get_logger, layer_context
from graph.nodes import MARCA_REVISION_HUMANA, LayerSpec, NodeFn, _registrar_evento
from schemas.state import (
    EventType,
    LayerName,
    MDAPipelineState,
    attempts_for,
    make_event,
    utc_now_iso,
)
from services import state_repository

logger = get_logger(__name__)

APROBAR = "aprobar"
EDITAR = "editar"
REGENERAR = "regenerar"
DECISIONES = (APROBAR, EDITAR, REGENERAR)

# Cota de cambios que se registran por revision: una edicion masiva no debe inflar
# el documento de la ejecucion. El recuento total se conserva aparte.
MAXIMO_CAMBIOS = 200

# Claves que identifican a un elemento de una lista mejor que su posicion: con ellas
# el diff dice «cambio la entidad invoice» y no «cambio el elemento 3».
_CLAVES_DE_IDENTIDAD = ("identificador", "id", "ruta", "nombre", "origen_pim")


def revision_node_name(spec: LayerSpec) -> str:
    return f"{spec.layer.value.lower()}_revision"


# --------------------------------------------------------------------------
# Diferencias entre el artefacto generado y el editado
# --------------------------------------------------------------------------


def _clave_de(elemento: Any) -> str | None:
    if isinstance(elemento, dict):
        for clave in _CLAVES_DE_IDENTIDAD:
            valor = elemento.get(clave)
            if isinstance(valor, (str, int)):
                return f"{clave}={valor}"
    return None


def _indexar(lista: list[Any]) -> dict[str, Any] | None:
    """Indexa una lista por la identidad de sus elementos, si todos la tienen."""
    indice: dict[str, Any] = {}
    for elemento in lista:
        clave = _clave_de(elemento)
        if clave is None or clave in indice:
            return None
        indice[clave] = elemento
    return indice


def diferencias(antes: Any, despues: Any, ruta: str = "") -> list[dict[str, str]]:
    """Lista lo que cambio entre dos artefactos: agregado, eliminado y modificado."""
    if isinstance(antes, dict) and isinstance(despues, dict):
        cambios: list[dict[str, str]] = []
        for clave in antes.keys() | despues.keys():
            subruta = f"{ruta}.{clave}" if ruta else str(clave)
            if clave not in despues:
                cambios.append({"ruta": subruta, "tipo": "eliminado"})
            elif clave not in antes:
                cambios.append({"ruta": subruta, "tipo": "agregado"})
            else:
                cambios.extend(diferencias(antes[clave], despues[clave], subruta))
        return sorted(cambios, key=lambda c: c["ruta"])

    if isinstance(antes, list) and isinstance(despues, list):
        previo, nuevo = _indexar(antes), _indexar(despues)
        if previo is None or nuevo is None:
            previo = {str(i): v for i, v in enumerate(antes)}
            nuevo = {str(i): v for i, v in enumerate(despues)}
        cambios = []
        for clave in previo.keys() | nuevo.keys():
            subruta = f"{ruta}[{clave}]"
            if clave not in nuevo:
                cambios.append({"ruta": subruta, "tipo": "eliminado"})
            elif clave not in previo:
                cambios.append({"ruta": subruta, "tipo": "agregado"})
            else:
                cambios.extend(diferencias(previo[clave], nuevo[clave], subruta))
        return sorted(cambios, key=lambda c: c["ruta"])

    if antes != despues:
        return [{"ruta": ruta or "$", "tipo": "modificado"}]
    return []


# --------------------------------------------------------------------------
# Validacion de una edicion
# --------------------------------------------------------------------------


def validar_edicion(
    spec: LayerSpec, artefacto: Any, state: MDAPipelineState
) -> tuple[dict[str, Any] | None, str | None]:
    """Valida un artefacto editado con las mismas reglas que uno generado."""
    if not isinstance(artefacto, dict):
        return None, "El artefacto editado debe ser un objeto JSON."
    if spec.aplicar_edicion is not None:
        # El PSM no acepta el artefacto editado tal cual: lo traduce a marcas y se
        # vuelve a derivar (ADR-029).
        return spec.aplicar_edicion(state, artefacto)
    contexto = spec.build_context(state) if spec.build_context else None
    if contexto is not None:
        # Lo que solo vigila al modelo (que una exclusion cite el texto) no aplica a quien
        # aprueba: una exclusion pedida en el chat cita la conversacion, no el texto.
        contexto = {**contexto, "edicion_humana": True}
    return validate_candidate(spec.esquema_del_artefacto, artefacto, context=contexto)


# --------------------------------------------------------------------------
# Retroalimentacion de una regeneracion
# --------------------------------------------------------------------------


def retroalimentacion_humana(
    comentario: str,
    artefacto: dict[str, Any] | None,
    incluir_artefacto: bool,
    editado: bool = False,
) -> str:
    """Arma el pedido para el agente cuando el revisor pide regenerar: aclara que el artefacto era valido y que el cambio lo pide una persona."""
    partes = [
        f"{MARCA_REVISION_HUMANA} El artefacto anterior supero la validacion "
        "automatica, pero el revisor humano pidio los siguientes cambios:",
        comentario.strip(),
    ]
    if incluir_artefacto and artefacto is not None:
        encabezado = (
            "El revisor ya edito el artefacto a mano; parte de SU version, que es la "
            "que refleja lo que quiere. Respeta lo que elimino o cambio, completa lo "
            "que su edicion dejo incoherente y aplica el comentario:"
            if editado
            else "Artefacto que el revisor rechazo. Conserva todo lo que el comentario no "
            "pide cambiar:"
        )
        partes.append(
            encabezado + "\n```json\n"
            + json.dumps(artefacto, ensure_ascii=False, indent=2)
            + "\n```"
        )
    return "\n\n".join(partes)


# --------------------------------------------------------------------------
# Nodo de revision
# --------------------------------------------------------------------------


def _segundos_desde(inicio: str | None) -> float | None:
    if not inicio:
        return None
    try:
        return round((datetime.fromisoformat(utc_now_iso()) - datetime.fromisoformat(inicio)).total_seconds(), 3)
    except ValueError:
        return None


def _leer_respuesta(respuesta: Any) -> tuple[str | None, str | None]:
    """Decision de la respuesta del revisor y, si es invalida, el motivo."""
    if not isinstance(respuesta, dict):
        return None, "La respuesta de revision debe ser un objeto con 'decision'."
    decision = respuesta.get("decision")
    if decision not in DECISIONES:
        return None, f"Decision desconocida: {decision!r}. Validas: {', '.join(DECISIONES)}."
    if decision == REGENERAR and not str(respuesta.get("comentario") or "").strip():
        return None, "Regenerar exige un comentario que explique que cambiar."
    if decision == EDITAR and respuesta.get("artefacto") is None:
        return None, "Editar exige el artefacto editado."
    return decision, None


AVISO_FUERA_DE_ALCANCE = (
    "El negocio queda fuera del alcance del sistema (gestion comercial). Para continuar, "
    "confirma que quieres seguir de todos modos (acepta_fuera_de_alcance)."
)


def negocio_fuera_de_alcance(capa: str, artefacto: Any) -> bool:
    """Si la lista de requisitos dice que el negocio entero queda fuera del alcance (M6a)."""
    if capa != "REQUISITOS" or not isinstance(artefacto, dict):
        return False
    alcance = artefacto.get("alcance_del_negocio")
    return isinstance(alcance, dict) and alcance.get("en_alcance") is False


def make_revision_node(spec: LayerSpec) -> NodeFn:
    """Construye el nodo de revision humana de una capa."""

    def nodo_revision(state: MDAPipelineState) -> dict[str, Any]:
        """Pausa con `interrupt` y espera la decision.

        Al reanudarse, el nodo se ejecuta otra vez desde el inicio.
        """
        run_id = state.get("run_id")
        capa = spec.layer.value
        intento = attempts_for(state, spec.layer)
        regeneraciones = dict(state.get("regeneraciones") or {})
        generado = state.get(spec.state_key)

        errores: str | None = None
        carga: dict[str, Any] = {"capa": capa, "intento": intento, "regeneraciones": regeneraciones.get(capa, 0)}
        if spec.layer is LayerName.CODE:
            # M4 con revision humana: el CODE reparado tras la Macro-QA vuelve a revisarse.
            from services.reparacion_en_ejecucion import ronda_por_revisar

            if reparacion := ronda_por_revisar(state.get("rondas_en_ejecucion")):
                carga["reparacion"] = reparacion
        while True:
            respuesta = interrupt({**carga, "errores": errores})
            decision, errores = _leer_respuesta(respuesta)
            if decision is None:
                continue

            valido: dict[str, Any] | None = None
            if decision == EDITAR:
                valido, errores = validar_edicion(spec, respuesta["artefacto"], state)
                if valido is None:
                    # Nunca entra un artefacto que el Micro-QA rechazaria: el nodo
                    # vuelve a esperar, con los errores a la vista del revisor.
                    continue
            fuera = decision != REGENERAR and negocio_fuera_de_alcance(
                capa, valido if valido is not None else generado
            )
            if fuera and not respuesta.get("acepta_fuera_de_alcance"):
                # M6a: seguir con un negocio fuera del alcance lo decide el usuario, y queda escrito.
                errores = AVISO_FUERA_DE_ALCANCE
                continue
            break

        comentario = str(respuesta.get("comentario") or "").strip() or None
        # Regenerar partiendo de una edicion: el revisor cambio algo (borro un actor) y
        # pide al agente que ajuste el resto segun su comentario. La edicion es solo el
        # punto de partida —no se valida: lo que el agente devuelva pasara por el
        # Micro-QA completo—, y en la capa de codigo no aplica, porque su candidato es
        # el ensamblaje con las plantillas y no la salida del modelo.
        base = generado
        partio_de_edicion = (
            decision == REGENERAR
            and (spec.agent_factory is None and spec.transformar is None)
            and isinstance(respuesta.get("artefacto"), dict)
            and respuesta["artefacto"] != generado
        )
        if partio_de_edicion:
            base = respuesta["artefacto"]
        cambios = diferencias(generado, valido if valido is not None else base)
        registro: dict[str, Any] = {
            "capa": capa,
            "decision": decision,
            "partio_de_edicion": partio_de_edicion,
            "comentario": comentario,
            "intento": intento,
            "solicitada_en": respuesta.get("solicitada_en"),
            "resuelta_en": utc_now_iso(),
            "segundos": _segundos_desde(respuesta.get("solicitada_en")),
            "total_cambios": len(cambios),
            "cambios": cambios[:MAXIMO_CAMBIOS],
        }
        if fuera:
            registro["acepta_fuera_de_alcance"] = True
        evento = make_event(
            EventType.REVIEW_RESOLVED,
            spec.layer,
            attempt=intento,
            detail={k: v for k, v in registro.items() if k != "cambios"},
        )
        _registrar_evento(run_id, evento)
        logger.info(
            "Revision humana de %s: %s", capa, decision, extra=layer_context(run_id, capa)
        )

        # Los pedidos del revisor siguen vigentes mientras la capa no se apruebe: las
        # reparaciones del Micro-QA que sigan a esta regeneracion los vuelven a recibir.
        comentarios = dict(state.get("comentarios_revisor") or {})
        if decision == REGENERAR:
            comentarios[capa] = [*comentarios.get(capa, []), comentario or ""]
        else:
            comentarios.pop(capa, None)

        actualizacion: dict[str, Any] = {
            "revision_decision": decision,
            "revisiones": [registro],
            "events": [evento],
            "comentarios_revisor": comentarios,
        }

        if decision == REGENERAR:
            regeneraciones[capa] = regeneraciones.get(capa, 0) + 1
            actualizacion.update(
                {
                    "is_valid": False,
                    "feedback": retroalimentacion_humana(
                        comentario or "",
                        # El agente parte de la forma que el mismo genera (ADR-027).
                        spec.desensamblar(base) if spec.desensamblar and base else base,
                        incluir_artefacto=(spec.agent_factory is None and spec.transformar is None),
                        editado=partio_de_edicion,
                    ),
                    "regeneraciones": regeneraciones,
                    # La cota de autocorreccion vuelve a empezar desde aqui.
                    "intentos_base": {
                        **(state.get("intentos_base") or {}),
                        capa: intento,
                    },
                }
            )
        elif decision == EDITAR and valido is not None:
            actualizacion[spec.state_key] = valido
            if run_id:
                try:
                    if generado is not None:
                        state_repository.save_original_artifact(run_id, spec.layer, generado)
                    state_repository.save_artifact(run_id, spec.layer, valido)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("No se pudo persistir la edicion: %s", exc)
            if spec.on_success is not None:
                # El efecto de la capa (escribir el codigo en disco) debe reflejar lo
                # que finalmente se aprobo, no lo que se genero.
                try:
                    actualizacion.update(spec.on_success(state, valido))
                except Exception as exc:  # noqa: BLE001
                    logger.warning("El efecto posterior de la edicion fallo: %s", exc)

        if run_id:
            try:
                state_repository.append_revision(run_id, registro)
            except Exception as exc:  # noqa: BLE001
                logger.warning("No se pudo registrar la revision: %s", exc)

        return actualizacion

    nodo_revision.__name__ = revision_node_name(spec)
    return nodo_revision


def route_after_revision(state: MDAPipelineState) -> str:
    """Tras la revision: volver al agente si se pidio regenerar, avanzar si no."""
    return REGENERAR if state.get("revision_decision") == REGENERAR else "avanzar"
