/** Líneas de una venta o compra: valor por omisión, importe y total con las fórmulas del PIM. */

import type { Calculado, Campo } from "./modelo";
import type { FilaLista } from "./peticion";

export type Fila = Record<string, unknown>;
/** Filas de cada entidad referenciada, por su identificador: `product -> {"3": {...}}`. */
export type Catalogo = Record<string, Record<string, Fila>>;

function aNumero(valor: unknown): number | null {
  if (valor === undefined || valor === null || valor === "" || typeof valor === "boolean") return null;
  const n = Number(String(valor).replace(",", "."));
  return Number.isNaN(n) ? null : n;
}

/** Lo que el sistema copiaría a un campo vacío: `unit_price` <- `product.unit_price`. */
export function valorSugerido(campo: Campo, fila: FilaLista, elementos: Campo[], catalogo: Catalogo): unknown {
  if (!campo.copia_de) return undefined;
  const foranea = elementos.find((e) => e.nombre === campo.copia_de!.foranea);
  const entidad = foranea?.referencia?.entidad;
  const id = fila[campo.copia_de.foranea];
  if (!entidad || id === undefined || id === "") return undefined;
  return catalogo[entidad]?.[String(id)]?.[campo.copia_de.atributo];
}

/** El valor efectivo de un campo de la línea: el escrito o el que el sistema copiaría. */
export function valorEfectivo(nombre: string, fila: FilaLista, elementos: Campo[], catalogo: Catalogo): number | null {
  const escrito = aNumero(fila[nombre]);
  if (escrito !== null) return escrito;
  const campo = elementos.find((e) => e.nombre === nombre);
  return campo ? aNumero(valorSugerido(campo, fila, elementos, catalogo)) : null;
}

/** Cada atributo calculado de la línea, o null si falta algún operando. */
export function calcularLinea(
  fila: FilaLista,
  elementos: Campo[],
  calculados: Calculado[],
  catalogo: Catalogo,
): Record<string, number | null> {
  const resultado: Record<string, number | null> = {};
  for (const c of calculados) {
    const valores = c.operandos.map((o) => valorEfectivo(o, fila, elementos, catalogo));
    if (valores.some((v) => v === null)) {
      resultado[c.campo] = null;
      continue;
    }
    const [a, b] = valores as number[];
    resultado[c.campo] = c.operador === "*" ? a * b : c.operador === "+" ? a + b : a - b;
  }
  return resultado;
}

/** La suma de un calculado en todas las líneas; null si alguna no se puede calcular. */
export function totalDe(
  campo: string,
  filas: FilaLista[],
  elementos: Campo[],
  calculados: Calculado[],
  catalogo: Catalogo,
): number | null {
  let total = 0;
  for (const fila of filas) {
    const valor = calcularLinea(fila, elementos, calculados, catalogo)[campo];
    if (valor === null || valor === undefined) return null;
    total += valor;
  }
  return total;
}
