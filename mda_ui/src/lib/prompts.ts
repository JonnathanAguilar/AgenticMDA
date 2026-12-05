/** Utilidades de la página de prompts (ADR-018); el backend valida. */

import type { components } from "./api-schema";

export type PiezaCatalogo = components["schemas"]["PiezaCatalogo"];

// Los agentes con prompt, en el orden del pipeline. El PSM no tiene: se deriva sin LLM (ADR-029).
export const AGENTES = ["REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "CODE", "DOCKER", "EDITOR"] as const;
export type Agente = (typeof AGENTES)[number];

/** Cómo se llama cada agente en la interfaz. */
export const NOMBRE_AGENTE: Record<Agente, string> = {
  REQUISITOS: "Requisitos",
  CIM: "CIM",
  PIM: "PIM",
  ARQ: "Arquitectura",
  PATRONES: "Patrones",
  CODE: "Código",
  DOCKER: "Aceptación",
  EDITOR: "Chat",
};

/** Orden y nombre visible de las piezas de un paquete. */
export const PIEZAS: { nombre: string; etiqueta: string; ayuda: string }[] = [
  { nombre: "system", etiqueta: "Rol", ayuda: "Instrucciones permanentes del agente." },
  { nombre: "user", etiqueta: "Petición", ayuda: "Lo que se pide en cada ejecución; recibe la entrada de la capa." },
  {
    nombre: "reparacion",
    etiqueta: "Reparación",
    ayuda: "Envuelve la petición con el rechazo del Micro-QA en cada reintento.",
  },
  { nombre: "diag_truncada", etiqueta: "Diag.: truncada", ayuda: "La respuesta se cortó por longitud." },
  {
    nombre: "diag_malformada",
    etiqueta: "Diag.: malformada",
    ayuda: "La llamada a herramienta no se pudo interpretar.",
  },
  { nombre: "diag_sin_objeto", etiqueta: "Diag.: sin objeto", ayuda: "El modelo cerró sin devolver objeto." },
  {
    nombre: "diag_sin_candidato",
    etiqueta: "Diag.: genérico",
    ayuda: "No se obtuvo nada interpretable.",
  },
];

/** Misma normalización que el backend: saltos Unix y sin blancos en los extremos. */
export function normalizar(texto: string): string {
  return texto.replace(/\r\n?/g, "\n").trim();
}

const VARIABLE = /\{\{\s*([A-Za-z_]\w*)[^}]*\}\}/g;

/** Nombres de las variables `{{ nombre }}` que usa una plantilla. */
export function variablesUsadas(texto: string): Set<string> {
  return new Set(Array.from(texto.matchAll(VARIABLE), (m) => m[1]));
}

/** Variables obligatorias que faltan y desconocidas que sobran, según el catálogo. */
export function revisarVariables(
  texto: string,
  catalogo: PiezaCatalogo | undefined,
): { faltan: string[]; sobran: string[] } {
  if (!catalogo) return { faltan: [], sobran: [] };
  const usadas = variablesUsadas(texto);
  const admitidas = new Set([...catalogo.obligatorias, ...catalogo.opcionales]);
  return {
    faltan: catalogo.obligatorias.filter((v) => !usadas.has(v)),
    sobran: [...usadas].filter((v) => !admitidas.has(v)).sort(),
  };
}

/** Piezas cuyo texto difiere entre dos paquetes, en el orden de `PIEZAS`. */
export function piezasCambiadas(
  antes: Record<string, string> | undefined,
  despues: Record<string, string> | undefined,
): string[] {
  if (!antes || !despues) return [];
  return PIEZAS.map((p) => p.nombre).filter(
    (nombre) => normalizar(antes[nombre] ?? "") !== normalizar(despues[nombre] ?? ""),
  );
}

/** Selección de versión por agente en el formulario: "" es la activa. */
export type SeleccionPrompts = Partial<Record<Agente, string>>;

/**
 * Cuerpo `prompts` de `POST /runs`: solo los agentes que no usan la activa, o
 * `null` si todos la usan.
 */
export function peticionDePrompts(
  seleccion: SeleccionPrompts,
): Record<string, number | "borrador"> | null {
  const fijadas: Record<string, number | "borrador"> = {};
  for (const agente of AGENTES) {
    const valor = seleccion[agente];
    if (!valor) continue;
    fijadas[agente] = valor === "borrador" ? "borrador" : Number(valor);
  }
  return Object.keys(fijadas).length ? fijadas : null;
}

/** Etiqueta compacta de lo que registró una ejecución: "v3", "borrador"… */
export function resumenPrompts(prompts: Record<string, string> | undefined): string | null {
  if (!prompts) return null;
  const valores = AGENTES.map((a) => prompts[a]).filter(Boolean);
  if (!valores.length) return null;
  // Las ejecuciones antiguas registran menos agentes: se colapsa si todos los registrados coinciden.
  if (new Set(valores).size === 1) return valores[0];
  return AGENTES.filter((a) => prompts[a]).map((a) => `${a} ${prompts[a]}`).join(" · ");
}

/** Etiquetas por agente a partir de `metadata.prompts` de una ejecución. */
export function etiquetasDeMetadata(metadata: Record<string, unknown> | undefined): Record<string, string> {
  const prompts = (metadata?.prompts ?? {}) as Record<string, { version?: number | null; estado?: string }>;
  return Object.fromEntries(
    Object.entries(prompts).map(([agente, ref]) => [
      agente,
      ref.estado === "publicada" ? `v${ref.version}` : String(ref.estado),
    ]),
  );
}
