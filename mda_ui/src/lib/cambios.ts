/** Cambios entre dos versiones de un texto y la nota que se deriva. */

import { normalizar } from "./corpus";

export interface Cambios {
  anadidas: number;
  eliminadas: number;
}

// Por encima de este producto de líneas, el diff exacto (LCS, cuadrático) no compensa:
// se cuentan las líneas distintas sin alinear, que basta para un resumen.
const LIMITE_EXACTO = 4_000_000;

function lineas(texto: string): string[] {
  const t = normalizar(texto);
  return t ? t.split("\n").map((l) => l.trimEnd()) : [];
}

/** Líneas añadidas y eliminadas de `antes` a `despues` (subsecuencia común más larga). */
export function contarCambios(antes: string, despues: string): Cambios {
  const a = lineas(antes);
  const b = lineas(despues);
  if (a.length * b.length > LIMITE_EXACTO) {
    const enA = new Set(a);
    const enB = new Set(b);
    return {
      anadidas: b.filter((l) => !enA.has(l)).length,
      eliminadas: a.filter((l) => !enB.has(l)).length,
    };
  }
  // Una sola fila de la tabla de programación dinámica: memoria lineal.
  let previa = new Array<number>(b.length + 1).fill(0);
  for (let i = 1; i <= a.length; i++) {
    const actual = new Array<number>(b.length + 1).fill(0);
    for (let j = 1; j <= b.length; j++) {
      actual[j] = a[i - 1] === b[j - 1] ? previa[j - 1] + 1 : Math.max(previa[j], actual[j - 1]);
    }
    previa = actual;
  }
  const comunes = previa[b.length];
  return { anadidas: b.length - comunes, eliminadas: a.length - comunes };
}

const plural = (n: number, singular: string, plural: string) => `${n} ${n === 1 ? singular : plural}`;

/** «3 líneas añadidas y 1 eliminada», o «Sin cambios en el texto». */
export function resumirCambios({ anadidas, eliminadas }: Cambios): string {
  const partes = [
    anadidas > 0 && plural(anadidas, "línea añadida", "líneas añadidas"),
    eliminadas > 0 && plural(eliminadas, anadidas > 0 ? "eliminada" : "línea eliminada", anadidas > 0 ? "eliminadas" : "líneas eliminadas"),
  ].filter(Boolean);
  return partes.length ? partes.join(" y ") : "Sin cambios en el texto";
}

/**
 * Nota de una versión del corpus: la del autor si la escribió; si no, el resumen
 * automático del cambio.
 */
export function notaDeVersion(notaAutor: string, cambios: Cambios): string {
  return notaAutor.trim() || `${resumirCambios(cambios)} (resumen automático)`;
}

/**
 * Nota con que se publica un prompt: las piezas que cambian («Rol, Petición») y el
 * porqué del autor. Si el autor ya empezó su nota con esas piezas, no se repiten.
 */
export function notaDePublicacion(piezas: string[], porque: string): string {
  const texto = porque.trim();
  if (!piezas.length) return texto;
  const prefijo = piezas.join(", ");
  return texto.startsWith(`${prefijo}:`) ? texto : `${prefijo}: ${texto}`;
}
