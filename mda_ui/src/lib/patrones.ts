/** Decisión de patrones (ADR-020): tipos y utilidades. */

export interface AplicacionEstrategia {
  regla: string;
  operaciones: string[];
  justificacion: string;
  aplicar: boolean;
  enunciado: string | null;
}

export interface ReglaDescartada {
  regla: string;
  motivo: string;
}

export interface DecisionPatrones {
  resumen: string;
  estrategias: AplicacionEstrategia[];
  descartadas: ReglaDescartada[];
  patrones_del_estilo: string[];
  [otro: string]: unknown;
}

export function esDecisionPatrones(valor: unknown): valor is DecisionPatrones {
  const v = valor as Record<string, unknown> | null;
  return Boolean(v) && typeof v?.resumen === "string" && Array.isArray(v?.estrategias);
}

/** Activa o desactiva la estrategia de una regla: la decisión del usuario. */
export function alternarEstrategia(d: DecisionPatrones, regla: string, aplicar: boolean): DecisionPatrones {
  return {
    ...d,
    estrategias: d.estrategias.map((e) => (e.regla === regla ? { ...e, aplicar } : e)),
  };
}

/** Cuántas estrategias quedarán en el código generado. */
export function estrategiasActivas(d: DecisionPatrones): number {
  return d.estrategias.filter((e) => e.aplicar).length;
}
