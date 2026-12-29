/** Funciones puras que convierten un formulario en la petición que espera la API. */

import type { Campo, Operacion } from "./modelo";

/** Valores tal como los guarda el formulario: texto, booleano, o filas de una lista. */
export type ValorFormulario = string | boolean | FilaLista[] | undefined;
export type FilaLista = Record<string, string | boolean>;
export type Valores = Record<string, ValorFormulario>;

export interface Peticion {
  url: string;
  metodo: string;
  cuerpo?: string;
}

export class ErrorDeFormulario extends Error {}

function vacio(valor: ValorFormulario): boolean {
  return valor === undefined || valor === "" || (Array.isArray(valor) && valor.length === 0);
}

/** Convierte un valor del formulario al tipo JSON del campo. */
export function convertir(campo: Campo, valor: ValorFormulario): unknown {
  if (vacio(valor)) {
    if (campo.tipo === "booleano") return false;
    return undefined;
  }
  switch (campo.tipo) {
    case "entero": {
      const n = Number(valor);
      if (!Number.isInteger(n)) throw new ErrorDeFormulario(`«${campo.nombre}» debe ser un número entero.`);
      return n;
    }
    case "decimal": {
      // Como texto: el backend lo recibe como Decimal, sin errores de coma flotante.
      const texto = String(valor).replace(",", ".");
      if (Number.isNaN(Number(texto))) throw new ErrorDeFormulario(`«${campo.nombre}» debe ser un número.`);
      return texto;
    }
    case "booleano":
      return valor === true || valor === "true";
    case "json":
      try {
        return JSON.parse(String(valor));
      } catch {
        throw new ErrorDeFormulario(`«${campo.nombre}» no es un JSON válido.`);
      }
    case "lista":
      return (valor as FilaLista[]).map((fila) => convertirFila(campo.elementos ?? [], fila));
    default:
      return String(valor);
  }
}

function convertirFila(elementos: Campo[], fila: FilaLista): Record<string, unknown> {
  const objeto: Record<string, unknown> = {};
  for (const elemento of elementos) {
    if (elemento.solo_lectura) continue;
    const convertido = convertir(elemento, fila[elemento.nombre]);
    if (convertido !== undefined) objeto[elemento.nombre] = convertido;
  }
  return objeto;
}

/** Comprueba los obligatorios antes de molestar al servidor. */
export function faltantes(op: Operacion, valores: Valores): string[] {
  return op.entrada
    .filter((c) => c.obligatorio && c.tipo !== "booleano" && vacio(valores[c.nombre]))
    .map((c) => c.nombre);
}

/**
 * Arma la petición: sustituye los parámetros de la ruta y envía las entradas por
 * query (consultas) o en el cuerpo JSON, según lo que el router generado espera.
 */
export function construirPeticion(apiBase: string, op: Operacion, valores: Valores): Peticion {
  const datos: Record<string, unknown> = {};
  for (const campo of op.entrada) {
    const convertido = convertir(campo, valores[campo.nombre]);
    if (convertido !== undefined) datos[campo.nombre] = convertido;
  }

  const ruta = op.ruta.replace(/{(\w+)}/g, (_, nombre: string) => {
    const valor = valores[nombre];
    if (vacio(valor)) throw new ErrorDeFormulario(`Falta «${nombre}», que forma parte de la dirección.`);
    return encodeURIComponent(String(valor));
  });

  const base = apiBase.replace(/\/$/, "");
  if (op.envio === "query") {
    const query = new URLSearchParams();
    for (const [clave, valor] of Object.entries(datos)) query.set(clave, String(valor));
    const texto = query.toString();
    return { url: `${base}${ruta}${texto ? `?${texto}` : ""}`, metodo: op.metodo };
  }
  if (op.entrada.length === 0) return { url: `${base}${ruta}`, metodo: op.metodo };
  return { url: `${base}${ruta}`, metodo: op.metodo, cuerpo: JSON.stringify(datos) };
}

/** Mensaje legible de un error de la API: el texto del 422 o la lista de Pydantic. */
export function mensajeDeError(estado: number, cuerpo: unknown): string {
  const detalle = (cuerpo as { detail?: unknown } | null)?.detail;
  // C5: el rol de la sesión no puede ejecutar la operación.
  if (estado === 403) return "Tu rol no tiene permiso para esta operación.";
  if (estado === 401) return "Tu sesión terminó: vuelve a iniciar sesión.";
  if (typeof detalle === "string") return detalle;
  if (detalle && typeof detalle === "object" && !Array.isArray(detalle)) {
    const anidado = (detalle as { detail?: unknown }).detail;
    if (typeof anidado === "string") return anidado;
  }
  if (Array.isArray(detalle)) {
    return detalle
      .map((d: { loc?: unknown[]; msg?: string }) => {
        const campo = (d.loc ?? []).filter((p) => p !== "body" && p !== "query").join(".");
        return campo ? `${campo}: ${d.msg}` : String(d.msg);
      })
      .join(" · ");
  }
  if (estado >= 500) return "El servidor tuvo un error al procesar la operación.";
  return `La operación no se completó (código ${estado}).`;
}
