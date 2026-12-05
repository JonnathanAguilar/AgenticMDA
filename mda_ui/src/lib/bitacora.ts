/**
 * La bitácora de una ejecución, agrupada y filtrable.
 *
 * Lógica pura, sin React: se prueba aislada (`__tests__/bitacora.test.ts`).
 */

import type { Capa, EventoPipeline } from "./eventos";

export interface GrupoBitacora {
  /** Estable entre renders: el id del primer evento del grupo. */
  clave: string;
  /** `null`: eventos de la ejecución, no de una capa (inicio, fin). */
  capa: Capa | null;
  eventos: EventoPipeline[];
}

/**
 * Eventos consecutivos de la misma capa, en un grupo. Una capa que vuelve a aparecer
 * más tarde (regenerada a pedido del revisor) abre un grupo nuevo: el orden manda.
 */
export function agruparBitacora(eventos: EventoPipeline[]): GrupoBitacora[] {
  const grupos: GrupoBitacora[] = [];
  for (const evento of eventos) {
    const ultimo = grupos.at(-1);
    if (ultimo && ultimo.capa === evento.layer) ultimo.eventos.push(evento);
    else grupos.push({ clave: evento.id, capa: evento.layer, eventos: [evento] });
  }
  return grupos;
}

/** Lo que pide atención: rechazos, reparaciones, fallos, cancelaciones. */
export function esProblema(evento: EventoPipeline): boolean {
  const d = evento.detail ?? {};
  switch (evento.type) {
    case "validacion_fallida":
    case "ejecucion_fallida":
    case "ejecucion_cancelada":
      return true;
    case "intento_reparacion":
      return d.origen !== "revision_humana";
    case "etapa_macro_qa":
      return !d.exito;
    case "generacion_terminada":
      return Boolean(d.error_transporte);
    default:
      return false;
  }
}

export interface FiltroBitacora {
  capa: Capa | null;
  soloProblemas: boolean;
}

export function filtrarBitacora(eventos: EventoPipeline[], filtro: FiltroBitacora): EventoPipeline[] {
  return eventos.filter(
    (e) => (filtro.capa === null || e.layer === filtro.capa) && (!filtro.soloProblemas || esProblema(e)),
  );
}
