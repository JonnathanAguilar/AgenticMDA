/** Dudas del agente de requisitos (ADR-025, ADR-027); una respuesta vacía la omite. */

export type TemaPregunta = "alcance" | "actores" | "reglas" | "datos" | "calidad";

export interface PreguntaAclaratoria {
  identificador: string;
  tema: TemaPregunta;
  pregunta: string;
  motivo: string;
  opciones_sugeridas: string[];
  // Los RF que cambiarían según la respuesta. Las ejecuciones anteriores no lo tienen.
  afecta?: string[];
  respuesta: string | null;
}

/** Un artefacto con dudas: la lista de requisitos (o las aclaraciones de ADR-025). */
export interface ConPreguntas {
  preguntas: PreguntaAclaratoria[];
  [otro: string]: unknown;
}

export const TEMAS: Record<TemaPregunta, string> = {
  alcance: "Alcance",
  actores: "Quién usa el sistema",
  reglas: "Reglas del negocio",
  datos: "Datos",
  calidad: "Calidad del sistema",
};

/** Las preguntas con la respuesta de una cambiada; vacía (o solo espacios) la omite. */
export function responder<T extends ConPreguntas>(
  datos: T,
  indice: number,
  respuesta: string | null,
): T {
  return {
    ...datos,
    preguntas: datos.preguntas.map((p, i) => (i === indice ? { ...p, respuesta } : p)),
  };
}

export function respondida(pregunta: PreguntaAclaratoria): boolean {
  return Boolean(pregunta.respuesta?.trim());
}

/** Cuántas preguntas llegarán al CIM con su respuesta. */
export function contarRespondidas(datos: ConPreguntas): number {
  return datos.preguntas.filter(respondida).length;
}
