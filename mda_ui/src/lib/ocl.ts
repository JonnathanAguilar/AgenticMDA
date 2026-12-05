/** OCL en la interfaz (ADR-022): normalizar y resaltar. */

import type { CondicionPim } from "./modelo-visual";

export interface Condicion {
  texto: string;
  ocl: string | null;
}

/** Una condición en su forma de objeto; las ejecuciones anteriores a OCL traen texto suelto. */
export function normalizarCondicion(condicion: CondicionPim): Condicion {
  return typeof condicion === "string" ? { texto: condicion, ocl: null } : condicion;
}

export type ClaseToken = "palabra" | "operacion" | "cadena" | "numero" | "variable" | "otro";

export interface Token {
  texto: string;
  clase: ClaseToken;
}

const PALABRAS = new Set(["and", "or", "not", "implies", "true", "false", "null", "self", "result"]);
const PATRON = /('[^']*')|(\d+(?:\.\d+)?)|(->\s*[A-Za-z_]\w*)|(@pre)|([A-Za-z_]\w*)|(\s+)|(.)/g;

/** La expresión en tokens con su clase, para pintarla; concatenados reproducen el texto. */
export function tokensOcl(expresion: string): Token[] {
  const tokens: Token[] = [];
  for (const m of expresion.matchAll(PATRON)) {
    const [texto, cadena, numero, coleccion, pre, nombre] = m;
    let clase: ClaseToken = "otro";
    if (cadena) clase = "cadena";
    else if (numero) clase = "numero";
    else if (coleccion || pre) clase = "operacion";
    else if (nombre) clase = PALABRAS.has(nombre) ? "palabra" : "variable";
    tokens.push({ texto, clase });
  }
  return tokens;
}
