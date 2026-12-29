/** Decisión arquitectónica (ADR-020): tipos y utilidades. */

export type Estilo = "por_capas" | "hexagonal";
export type Adecuacion = "alta" | "media" | "baja";

export interface EvaluacionEstilo {
  estilo: Estilo;
  adecuacion: Adecuacion;
  ventajas: string[];
  desventajas: string[];
}

export interface Factor {
  referencia: string;
  observacion: string;
  favorece: Estilo;
}

export interface DecisionArquitectonica {
  estilo_recomendado: Estilo;
  justificacion: string;
  factores: Factor[];
  evaluaciones: EvaluacionEstilo[];
  estilo_elegido: Estilo | null;
  [otro: string]: unknown;
}

export const ESTILOS: Record<Estilo, { nombre: string; resumen: string }> = {
  por_capas: {
    nombre: "Por capas",
    resumen: "Rutas → servicios → base de datos. Simple y directa.",
  },
  hexagonal: {
    nombre: "Hexagonal",
    resumen: "Dominio aislado mediante puertos y adaptadores. Más estructura, más flexible.",
  },
};

export const ADECUACIONES: Record<Adecuacion, { etiqueta: string; orden: number }> = {
  alta: { etiqueta: "Adecuación alta", orden: 3 },
  media: { etiqueta: "Adecuación media", orden: 2 },
  baja: { etiqueta: "Adecuación baja", orden: 1 },
};

export function esDecisionArquitectonica(valor: unknown): valor is DecisionArquitectonica {
  const v = valor as Record<string, unknown> | null;
  return Boolean(v) && typeof v?.estilo_recomendado === "string" && Array.isArray(v?.evaluaciones);
}

/** El estilo que rige: el elegido por el usuario o, si no eligió, el recomendado. */
export function estiloVigente(d: DecisionArquitectonica): Estilo {
  return d.estilo_elegido ?? d.estilo_recomendado;
}

/** Si el usuario se apartó de la recomendación del agente. */
export function seApartaDeLaRecomendacion(d: DecisionArquitectonica): boolean {
  return estiloVigente(d) !== d.estilo_recomendado;
}

/** Evaluaciones con la recomendada primero y el resto por adecuación. */
export function evaluacionesOrdenadas(d: DecisionArquitectonica): EvaluacionEstilo[] {
  return [...d.evaluaciones].sort((a, b) => {
    if (a.estilo === d.estilo_recomendado) return -1;
    if (b.estilo === d.estilo_recomendado) return 1;
    return (ADECUACIONES[b.adecuacion]?.orden ?? 0) - (ADECUACIONES[a.adecuacion]?.orden ?? 0);
  });
}

export function elegir(d: DecisionArquitectonica, estilo: Estilo): DecisionArquitectonica {
  return { ...d, estilo_elegido: estilo };
}
