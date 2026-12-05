/**
 * Informes (C6): una lectura que devuelve cifras se muestra como tabla y, si tiene una
 * columna que nombra cada fila y una cifra, como un gráfico de barras simple.
 */

import type { Operacion } from "./modelo";

export interface Barra {
  etiqueta: string;
  valor: number;
}

export interface Grafico {
  columnaEtiqueta: string;
  columnaValor: string;
  barras: Barra[];
}

const MAXIMO_BARRAS = 20;

function numerico(valor: unknown): number | null {
  if (typeof valor === "number") return Number.isFinite(valor) ? valor : null;
  if (typeof valor === "string" && valor.trim() !== "" && !Number.isNaN(Number(valor))) return Number(valor);
  return null;
}

/** El gráfico de un informe, o null si los datos no tienen esa forma. */
export function graficoDe(op: Operacion, datos: unknown): Grafico | null {
  if (!op.informe || !Array.isArray(datos) || datos.length < 2) return null;
  const filas = datos as Record<string, unknown>[];
  const columnas = op.salida.length ? op.salida.map((c) => c.nombre) : Object.keys(filas[0] ?? {});
  const cifra = columnas.find(
    (c) => c !== "id" && !c.endsWith("_id") && filas.every((f) => numerico(f[c]) !== null),
  );
  const nombre = columnas.find((c) => c !== cifra && filas.every((f) => typeof f[c] === "string" && numerico(f[c]) === null));
  if (!cifra || !nombre) return null;
  return {
    columnaEtiqueta: nombre,
    columnaValor: cifra,
    barras: filas.slice(0, MAXIMO_BARRAS).map((f) => ({ etiqueta: String(f[nombre]), valor: numerico(f[cifra])! })),
  };
}
