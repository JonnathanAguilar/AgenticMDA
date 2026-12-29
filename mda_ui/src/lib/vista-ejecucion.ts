/**
 * Qué muestra la vista de una ejecución y qué cifras la resumen.
 *
 * Lógica pura, sin React: se prueba aislada (`__tests__/vista-ejecucion.test.ts`).
 */

import { CAPAS, type Capa, type EstadoEjecucion, type EventoPipeline, type InfoCapa } from "./eventos";

/** Lo que ocupa el área principal: el artefacto de una capa, el grafo o la bitácora. */
/** Lo que ocupa el área principal. El grafo no es una vista: siempre está arriba. */
export type Vista = Capa | "bitacora" | "trazabilidad";

export function esVista(valor: string | null | undefined): valor is Vista {
  return valor === "bitacora" || valor === "trazabilidad" || (CAPAS as readonly string[]).includes(valor ?? "");
}

const TRABAJANDO = new Set(["generando", "validando", "rechazada"]);

/** Vista por defecto: capa en revisión, la que trabaja, la última aprobada o la bitácora. */
export function vistaQueSigue(ejecucion: EstadoEjecucion): Vista {
  if (ejecucion.revision && !ejecucion.terminal) return ejecucion.revision.capa;
  const trabajando = CAPAS.find((c) => TRABAJANDO.has(ejecucion.capas[c].estado));
  if (trabajando) return trabajando;
  const aprobadas = CAPAS.filter((c) => ejecucion.capas[c].estado === "aprobada");
  return aprobadas.at(-1) ?? "bitacora";
}

/** Capas copiadas de otra ejecución, mostradas como heredadas. */
export function conHeredadas(
  ejecucion: EstadoEjecucion,
  conArtefacto: readonly string[] | undefined,
  desde: string | null | undefined,
): EstadoEjecucion {
  const inicio = CAPAS.indexOf((desde ?? "") as Capa);
  if (inicio <= 0 || !conArtefacto) return ejecucion;
  let capas = ejecucion.capas;
  for (const capa of CAPAS.slice(0, inicio)) {
    if (capas[capa].estado === "pendiente" && conArtefacto.includes(capa)) {
      capas = { ...capas, [capa]: { ...capas[capa], estado: "heredada" } };
    }
  }
  return capas === ejecucion.capas ? ejecucion : { ...ejecucion, capas };
}

export interface Cifras {
  aprobadas: number;
  total: number;
  tokens: number;
  /** Reparaciones del Micro-QA y regeneraciones pedidas por el revisor. */
  reparaciones: number;
  /** Del primer al último evento; `null` sin eventos. */
  segundos: number | null;
}

export function cifras(capas: Record<Capa, InfoCapa>, bitacora: EventoPipeline[]): Cifras {
  const infos = CAPAS.map((c) => capas[c]);
  const primero = bitacora[0] ? Date.parse(bitacora[0].timestamp) : NaN;
  const ultimo = bitacora.at(-1) ? Date.parse(bitacora.at(-1)!.timestamp) : NaN;
  return {
    aprobadas: infos.filter((i) => i.estado === "aprobada" || i.estado === "heredada").length,
    total: CAPAS.length,
    tokens: infos.reduce((suma, i) => suma + i.tokens, 0),
    reparaciones: infos.reduce((suma, i) => suma + Math.max(i.intentos - 1, 0), 0),
    segundos: Number.isFinite(primero) && Number.isFinite(ultimo) ? Math.max((ultimo - primero) / 1000, 0) : null,
  };
}

/**
 * El título de una ejecución: el del caso del corpus o, si no viene de uno, el dominio
 * del negocio que dedujo el CIM («Gimnasio de barrio»). Solo sin CIM, «Texto libre».
 */
export function tituloDeEjecucion(tituloCaso: string | null | undefined, dominio: string | null | undefined): string {
  if (tituloCaso) return tituloCaso;
  const texto = (dominio ?? "").trim();
  return texto ? texto.charAt(0).toLocaleUpperCase("es") + texto.slice(1) : "Texto libre";
}

export interface DesgloseTokens {
  total: number;
  /** Los agentes que construyen las capas (REQUISITOS … CODE). */
  agentes: number;
  /** El chat único (EDITOR). */
  chat: number;
  /** El agente de aceptación de la Macro-QA (DOCKER). */
  aceptacion: number;
}

/** Tokens de una ejecución según `metrics.token_usage`, igual que el historial. */
export function desgloseTokens(porCapa: unknown): DesgloseTokens | null {
  if (!porCapa || typeof porCapa !== "object") return null;
  const total = (capa: string) => Number(((porCapa as Record<string, { total?: number }>)[capa] ?? {}).total ?? 0);
  const capas = Object.keys(porCapa);
  if (!capas.length) return null;
  const chat = total("EDITOR");
  const aceptacion = total("DOCKER");
  const todo = capas.reduce((suma, c) => suma + total(c), 0);
  return { total: todo, agentes: todo - chat - aceptacion, chat, aceptacion };
}

/** «45 s», «3 min 12 s», «1 h 04 min». */
export function formatearDuracion(segundos: number | null): string {
  if (segundos === null) return "—";
  const s = Math.round(segundos);
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
  return `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")} min`;
}
