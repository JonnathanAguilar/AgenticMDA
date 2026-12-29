/** Lógica pura del chat único (ADR-050): propone al borrador y pide confirmar acciones. */

import type { Capa } from "./eventos";

/** Las capas que se revisan; la Macro-QA es un informe y no tiene chat. */
export const CAPAS_CON_CHAT: readonly Capa[] = ["REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "PSM", "CODE"];

/** Capas donde el chat puede proponer un artefacto (completo, refactorizado o con marcas). */
export const CAPAS_CON_PROPUESTA: readonly Capa[] = ["REQUISITOS", "CIM", "PIM", "PSM"];

export interface AccionChat {
  tipo: "aprobar" | "regenerar";
  comentario?: string | null;
}

export interface MensajeChat {
  rol: "usuario" | "agente" | "sistema";
  texto: string;
  momento?: string;
  /** En el hilo único, la capa sobre la que se conversó. */
  capa?: Capa;
  /** Solo del agente: el artefacto propuesto, si pidió un cambio. */
  propuesta?: Record<string, unknown> | null;
  valida?: boolean;
  errores?: string | null;
  preguntas?: string[];
  /** Lo que cambia la propuesta o la edición, narrado sin LLM. */
  cambios?: string[];
  /** Del agente: una acción que el usuario confirma. */
  accion?: AccionChat | null;
  /** Del sistema: la decisión de revisión que narra. */
  decision?: string;
  /** Del sistema: la ronda de la Macro-QA que devolvió cuerpos al CODE (M4). */
  ronda_en_ejecucion?: number;
}

/** Hilo de una capa: `GET /runs/{id}/chat/{capa}`. */
export interface HiloChat {
  capa: Capa;
  mensajes: MensajeChat[];
  /** La última propuesta válida o, si no hay, el artefacto pendiente. */
  vigente: Record<string, unknown> | null;
}

/** El chat único: `GET /runs/{id}/chat`. */
export interface HiloUnico {
  mensajes: MensajeChat[];
  capa_en_revision: Capa | null;
}

export function tieneChat(capa: Capa): boolean {
  return CAPAS_CON_CHAT.includes(capa);
}

/** La última propuesta del agente que supera el Micro-QA, o null. */
export function ultimaPropuestaValida(mensajes: MensajeChat[]): Record<string, unknown> | null {
  for (let i = mensajes.length - 1; i >= 0; i--) {
    const mensaje = mensajes[i];
    if (mensaje.rol === "agente" && mensaje.valida && mensaje.propuesta) return mensaje.propuesta;
  }
  return null;
}

export type TipoMensaje = "usuario" | "sistema" | "respuesta" | "propuesta" | "propuesta_invalida";

export function tipoDeMensaje(mensaje: MensajeChat): TipoMensaje {
  if (mensaje.rol === "usuario") return "usuario";
  if (mensaje.rol === "sistema") return "sistema";
  if (!mensaje.propuesta) return "respuesta";
  return mensaje.valida ? "propuesta" : "propuesta_invalida";
}

/** Si la propuesta ya está en el borrador del revisor (no hace falta volver a aplicarla). */
export function estaAplicada(propuesta: Record<string, unknown>, borrador: Record<string, unknown> | null): boolean {
  return borrador !== null && JSON.stringify(propuesta) === JSON.stringify(borrador);
}

/**
 * Un tramo del hilo: los mensajes seguidos de una misma capa, para mostrar dónde empieza
 * la conversación sobre cada una.
 */
export interface TramoChat {
  capa: Capa | null;
  mensajes: { mensaje: MensajeChat; indice: number }[];
}

export function tramosPorCapa(mensajes: MensajeChat[]): TramoChat[] {
  const tramos: TramoChat[] = [];
  mensajes.forEach((mensaje, indice) => {
    const capa = mensaje.capa ?? null;
    const ultimo = tramos[tramos.length - 1];
    if (ultimo && ultimo.capa === capa) ultimo.mensajes.push({ mensaje, indice });
    else tramos.push({ capa, mensajes: [{ mensaje, indice }] });
  });
  return tramos;
}

/**
 * Una acción del agente sigue pendiente si es del último mensaje del agente en la capa que
 * espera la revisión y nada la resolvió después (ninguna decisión del sistema en esa capa).
 */
export function accionPendiente(mensajes: MensajeChat[], indice: number, capaEnRevision: Capa | null): boolean {
  const mensaje = mensajes[indice];
  if (!mensaje?.accion || mensaje.rol !== "agente" || !capaEnRevision || mensaje.capa !== capaEnRevision) return false;
  return !mensajes
    .slice(indice + 1)
    .some((m) => m.capa === mensaje.capa && (m.rol === "sistema" || (m.rol === "agente" && m.accion)));
}

/** Una duda del agente de REQUISITOS que sigue sin respuesta, con sus opciones sugeridas. */
export interface DudaPendiente {
  identificador: string;
  pregunta: string;
  motivo: string;
  tema: string | null;
  opciones: string[];
  afecta: string[];
}

/** Las dudas del agente que siguen sin respuesta en el borrador de REQUISITOS. */
export function preguntasPendientes(artefacto: Record<string, unknown> | null): DudaPendiente[] {
  const preguntas = (artefacto?.preguntas ?? []) as {
    identificador?: string;
    pregunta?: string;
    motivo?: string;
    tema?: string;
    opciones_sugeridas?: string[];
    afecta?: string[];
    respuesta?: string | null;
  }[];
  return preguntas
    .filter((p) => p.identificador && p.pregunta && !(p.respuesta ?? "").trim())
    .map((p) => ({
      identificador: p.identificador!,
      pregunta: p.pregunta!,
      motivo: p.motivo ?? "",
      tema: p.tema ?? null,
      opciones: (p.opciones_sugeridas ?? []).filter((o) => o.trim()),
      afecta: p.afecta ?? [],
    }));
}

/**
 * Las preguntas de seguimiento del agente que se muestran como botones: sin las que repiten
 * una duda que ya está en el cuestionario («PA-03: ¿…?»), que se contesta ahí.
 */
export function preguntasDeSeguimiento(preguntas: string[] | undefined, pendientes: DudaPendiente[]): string[] {
  const enCuestionario = pendientes.map((d) => d.identificador);
  return (preguntas ?? []).filter((p) => !enCuestionario.some((id) => p.trimStart().startsWith(id)));
}

/** Un solo mensaje con todas las respuestas del cuestionario. */
export function mensajeDeRespuestas(dudas: DudaPendiente[], respuestas: Record<string, string>): string {
  const lineas = dudas
    .filter((d) => respuestas[d.identificador]?.trim())
    .map((d) => `${d.identificador} («${d.pregunta}»): ${respuestas[d.identificador].trim()}`);
  if (lineas.length === 0) return "";
  if (lineas.length === 1) return `Respuesta a ${lineas[0]}`;
  return ["Respuestas a las dudas:", ...lineas.map((l) => `- ${l}`)].join("\n");
}

/** Lo que el chat puede hacer en cada capa, para el usuario (lo mismo que la guía del agente). */
export const QUE_HACE_EL_CHAT: Record<Capa, string> = {
  REQUISITOS: "Pide cambios a la lista o responde las dudas del agente; si está mal en conjunto, pide rehacerla.",
  CIM: "Pide cambios al modelo del negocio (glosario, actores, historias o reglas) o que lo rehaga.",
  PIM: "Pide cambios al modelo: un cambio de nombre se propaga solo al resto del PIM.",
  ARQ: "Pregunta por la recomendación; si quieres otra, pídele que la rehaga.",
  PATRONES: "Pregunta por las estrategias; si quieres otra decisión, pídele que la rehaga.",
  PSM: "Ajusta tipos, tamaños o qué pasa al borrar; la estructura se cambia en el PIM.",
  CODE: "Pregunta qué hace el código y de dónde sale; si quieres otro comportamiento, pide regenerarlo.",
  DOCKER: "",
};

/**
 * Se puede lanzar otra ejecución desde el CIM de esta si el CIM está aprobado: la
 * ejecución tiene el artefacto y no lo está revisando todavía.
 */
export function puedeLanzarDesdeCim(capas: readonly string[] | undefined, capaEnRevision: string | null | undefined): boolean {
  if (!capas?.includes("CIM")) return false;
  return capaEnRevision !== "REQUISITOS" && capaEnRevision !== "CIM";
}

/** Igual, desde el PIM aprobado (M6e): arranca en el PSM con el PIM (editado o no). */
export function puedeLanzarDesdePim(capas: readonly string[] | undefined, capaEnRevision: string | null | undefined): boolean {
  if (!capas?.includes("PIM")) return false;
  return !["REQUISITOS", "CIM", "PIM"].includes(capaEnRevision ?? "");
}
