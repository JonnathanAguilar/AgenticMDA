/** Validación en pantalla con los obligatorios y los CHECK del PSM; decide el servidor. */

import { nombreCampo } from "./formato";
import type { Campo, Operacion } from "./modelo";
import type { FilaLista, Valores, ValorFormulario } from "./peticion";

function vacio(valor: ValorFormulario): boolean {
  return valor === undefined || valor === "" || (Array.isArray(valor) && valor.length === 0);
}

function numero(valor: ValorFormulario): number | null {
  if (typeof valor !== "string" || valor.trim() === "") return null;
  const n = Number(valor.replace(",", "."));
  return Number.isNaN(n) ? null : n;
}

const formatear = (n: number) => n.toLocaleString("es");

/** El problema de un valor, o null si está bien. */
export function errorDeCampo(campo: Campo, valor: ValorFormulario): string | null {
  if (vacio(valor)) {
    return campo.obligatorio && campo.tipo !== "booleano" ? "Es obligatorio." : null;
  }
  if (campo.tipo === "entero" || campo.tipo === "decimal") {
    const n = numero(valor);
    if (n === null) return "Debe ser un número.";
    if (campo.tipo === "entero" && !Number.isInteger(n)) return "Debe ser un número entero.";
    const regla = campo.validacion;
    if (regla?.min !== undefined) {
      if (regla.min_exclusivo ? n <= regla.min : n < regla.min) {
        return regla.min_exclusivo ? `Debe ser mayor que ${formatear(regla.min)}.` : `Debe ser al menos ${formatear(regla.min)}.`;
      }
    }
    if (regla?.max !== undefined) {
      if (regla.max_exclusivo ? n >= regla.max : n > regla.max) {
        return regla.max_exclusivo ? `Debe ser menor que ${formatear(regla.max)}.` : `Debe ser como máximo ${formatear(regla.max)}.`;
      }
    }
  }
  if (campo.validacion?.no_vacio && typeof valor === "string" && !valor.trim()) return "No puede quedar vacío.";
  const { longitud_minima: minima, longitud_maxima: maxima } = campo.validacion ?? {};
  if (typeof valor === "string" && (minima !== undefined || maxima !== undefined)) {
    const n = valor.length;
    if (minima !== undefined && minima === maxima && n !== minima) return `Debe tener exactamente ${minima} caracteres (tiene ${n}).`;
    if (minima !== undefined && n < minima) return `Debe tener al menos ${minima} caracteres (tiene ${n}).`;
    if (maxima !== undefined && n > maxima) return `Debe tener como máximo ${maxima} caracteres (tiene ${n}).`;
  }
  return null;
}

/** Errores por campo; los de una línea se nombran `lineas.2.quantity`. */
export function erroresDelFormulario(op: Operacion, valores: Valores): Record<string, string> {
  const errores: Record<string, string> = {};
  for (const campo of op.entrada) {
    const valor = valores[campo.nombre];
    const propio = errorDeCampo(campo, valor);
    if (propio) {
      errores[campo.nombre] = campo.tipo === "lista" && propio === "Es obligatorio." ? "Agrega al menos una línea." : propio;
    }
    if (campo.tipo === "lista" && Array.isArray(valor)) {
      (valor as FilaLista[]).forEach((fila, indice) => {
        for (const elemento of campo.elementos ?? []) {
          const error = errorDeCampo(elemento, fila[elemento.nombre]);
          if (error) errores[`${campo.nombre}.${indice}.${elemento.nombre}`] = error;
        }
      });
    }
  }
  return errores;
}

/** Resumen de una línea para el aviso general: «Cantidad (línea 2): debe ser mayor que 0». */
export function resumenDeErrores(op: Operacion, errores: Record<string, string>): string {
  const nombres = new Map<string, string>();
  for (const campo of op.entrada) {
    nombres.set(campo.nombre, nombreCampo(campo));
    for (const e of campo.elementos ?? []) nombres.set(e.nombre, nombreCampo(e));
  }
  return Object.entries(errores)
    .map(([clave, error]) => {
      const partes = clave.split(".");
      if (partes.length === 3) return `${nombres.get(partes[2]) ?? partes[2]} (línea ${Number(partes[1]) + 1}): ${error.toLowerCase()}`;
      return `${nombres.get(clave) ?? clave}: ${error.toLowerCase()}`;
    })
    .join(" · ");
}
