/**
 * Lógica pura del panel de revisión humana (ADR-019), separada para probarla sin
 * React: interpretar la edición del revisor y los errores que devuelve la API.
 */

import { ErrorApi } from "./api";

export interface Edicion {
  /** El texto difiere del artefacto vigente (ignorando el formato). */
  cambiado: boolean;
  /** El objeto editado, si el texto es un objeto JSON válido. */
  objeto: Record<string, unknown> | null;
  error: string | null;
}

/** Compara objetos y no texto, para ignorar el reformateo. */
export function analizarEdicion(inicial: string, texto: string): Edicion {
  let objeto: unknown;
  try {
    objeto = JSON.parse(texto);
  } catch (e) {
    return {
      cambiado: texto !== inicial,
      objeto: null,
      error: `JSON inválido: ${(e as Error).message}`,
    };
  }
  if (objeto === null || typeof objeto !== "object" || Array.isArray(objeto)) {
    return { cambiado: true, objeto: null, error: "El artefacto debe ser un objeto JSON." };
  }
  const cambiado = JSON.stringify(objeto) !== JSON.stringify(JSON.parse(inicial));
  return { cambiado, objeto: objeto as Record<string, unknown>, error: null };
}

/** Título y detalle de un error de revisión, con los errores del Micro-QA. */
export function erroresDeRevision(error: Error): { titulo: string; detalle: string } {
  if (error instanceof ErrorApi && error.estado === 422) {
    try {
      const detalle = JSON.parse(error.message) as { mensaje?: string; errores?: string };
      if (detalle.errores) {
        return { titulo: detalle.mensaje ?? "La edición no supera el Micro-QA", detalle: detalle.errores };
      }
    } catch {
      // detalle en texto plano: se muestra tal cual
    }
  }
  return { titulo: "No se pudo enviar la decisión", detalle: error.message };
}
