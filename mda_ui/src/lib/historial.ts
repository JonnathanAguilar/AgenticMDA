/**
 * Filtros del historial de ejecuciones.
 *
 * Lógica pura, sin React: se prueba aislada (`__tests__/historial.test.ts`).
 */

import { ESTADOS_TERMINALES, type EjecucionResumen } from "./api";

/** Estados agrupados como los piensa quien busca una ejecución. */
export const FILTROS_ESTADO = {
  todos: { etiqueta: "Todos los estados", estados: null },
  en_curso: { etiqueta: "En curso o en revisión", estados: ["pendiente", "corriendo", "esperando_revision"] },
  completado: { etiqueta: "Completadas", estados: ["completado"] },
  con_problemas: {
    etiqueta: "Fallidas o con defecto",
    estados: ["fallido", "agotado", "defecto_origen", "defecto_configuracion"],
  },
  cancelado: { etiqueta: "Canceladas", estados: ["cancelado"] },
} as const satisfies Record<string, { etiqueta: string; estados: readonly string[] | null }>;

export type FiltroEstado = keyof typeof FILTROS_ESTADO;

/** El caso de una ejecución: el del corpus, o el base si se editó el texto. */
export function casoDe(e: EjecucionResumen): string | null {
  return e.caso ?? e.caso_base ?? null;
}

export function filtrarEjecuciones(
  ejecuciones: EjecucionResumen[],
  filtro: { caso: string | null; estado: FiltroEstado },
): EjecucionResumen[] {
  const estados = FILTROS_ESTADO[filtro.estado].estados as readonly string[] | null;
  return ejecuciones.filter(
    (e) => (filtro.caso === null || casoDe(e) === filtro.caso) && (estados === null || estados.includes(e.status)),
  );
}

/** Si vale la pena volver a preguntar: alguna sigue en marcha. */
export function hayEnCurso(ejecuciones: EjecucionResumen[] | undefined): boolean {
  return (ejecuciones ?? []).some((e) => !ESTADOS_TERMINALES.has(e.status));
}
