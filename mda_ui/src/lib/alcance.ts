/** Exclusiones del alcance; las descripciones están en el esquema del backend. */

export type CategoriaExclusion =
  | "integracion_externa"
  | "otra_funcionalidad"
  | "otra_plataforma"
  | "autenticacion_federada"
  | "estados_complejos"
  | "tiempo_real"
  | "analitica_compleja";

export interface ExclusionAlcance {
  identificador: string;
  cita: string;
  categoria: CategoriaExclusion;
  motivo: string;
  alternativa: string | null;
}

export const CATEGORIAS_EXCLUSION: Record<CategoriaExclusion, { etiqueta: string; ayuda: string }> = {
  integracion_externa: { etiqueta: "Integración externa", ayuda: "Conectarse con otro sistema: SRI, pagos, correo, mensajería" },
  otra_funcionalidad: { etiqueta: "Otra funcionalidad", ayuda: "Fuera de ventas, inventario, compras, facturación y reportes" },
  otra_plataforma: { etiqueta: "Otra plataforma", ayuda: "Algo distinto de una aplicación web, o una tecnología concreta" },
  autenticacion_federada: { etiqueta: "Ingreso con otra cuenta", ayuda: "Ingresar con Google, Microsoft o similares" },
  estados_complejos: { etiqueta: "Flujo de varios pasos", ayuda: "Aprobaciones encadenadas o estados complejos" },
  tiempo_real: { etiqueta: "Tiempo real", ayuda: "Que algo se actualice al instante en varias pantallas" },
  analitica_compleja: { etiqueta: "Analítica compleja", ayuda: "Proyecciones, predicción o tableros con filtros cruzados" },
};

/** Las exclusiones de un artefacto; las ejecuciones anteriores no las tienen. */
export function exclusionesDe(artefacto: { fuera_de_alcance?: ExclusionAlcance[] } | null | undefined): ExclusionAlcance[] {
  return Array.isArray(artefacto?.fuera_de_alcance) ? artefacto.fuera_de_alcance : [];
}

/** El artefacto sin la exclusión del índice dado (inmutable). */
export function quitarExclusion<T extends { fuera_de_alcance?: ExclusionAlcance[] }>(artefacto: T, indice: number): T {
  return { ...artefacto, fuera_de_alcance: exclusionesDe(artefacto).filter((_, i) => i !== indice) };
}
