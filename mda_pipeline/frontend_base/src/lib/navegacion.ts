/**
 * Navegación de la app (C6): un menú por entidad con sus operaciones agrupadas por lo
 * que hacen, y una dirección `#/entidad/OP-xx` por operación.
 */

import type { Entidad, Modelo, Naturaleza, Operacion } from "./modelo";

/** El orden del menú: primero ver, después registrar y cambiar. */
export const GRUPOS: { naturaleza: Naturaleza; titulo: string }[] = [
  { naturaleza: "listado", titulo: "Listar" },
  { naturaleza: "consulta", titulo: "Consultar" },
  { naturaleza: "creacion", titulo: "Registrar" },
  { naturaleza: "actualizacion", titulo: "Modificar" },
  { naturaleza: "eliminacion", titulo: "Eliminar" },
  { naturaleza: "accion", titulo: "Acciones" },
];

/** La naturaleza declarada o, en un modelo anterior a C6, la que sugiere el método. */
export function naturalezaDe(op: Operacion): Naturaleza {
  if (op.naturaleza) return op.naturaleza;
  if (op.metodo === "GET") return op.coleccion ? "listado" : "consulta";
  if (op.metodo === "DELETE") return "eliminacion";
  if (op.metodo === "PUT" || op.metodo === "PATCH") return "actualizacion";
  return op.parametros_ruta.length ? "accion" : "creacion";
}

/** Lo que dicen las operaciones de catálogo que agrega el refinamiento, según lo que hacen. */
const GENERICAS: Partial<Record<Naturaleza, string>> = {
  listado: "Ver todos los registros",
  consulta: "Buscar un registro por su código",
  creacion: "Registrar",
  actualizacion: "Modificar un registro",
  eliminacion: "Eliminar un registro",
};

const sinTildes = (texto: string) =>
  texto
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase();

/** La primera frase de la descripción, entera (el modelo recorta la etiqueta con «…»). */
function primeraFrase(descripcion: string): string {
  return descripcion.split(/[.;:(]/, 1)[0].trim();
}

/** Etiqueta del menú: la del modelo completa, o la frase de la descripción. */
export function etiquetaDe(op: Operacion): string {
  const etiqueta = (op.etiqueta ?? "").trim();
  if (sinTildes(etiqueta).startsWith("gestion basica")) return GENERICAS[naturalezaDe(op)] ?? "Gestión básica";
  if (etiqueta.endsWith("…")) {
    const frase = primeraFrase(op.descripcion ?? "");
    if (frase && sinTildes(frase).startsWith(sinTildes(etiqueta.slice(0, -1).trim()))) return frase;
  }
  return etiqueta || primeraFrase(op.descripcion ?? "") || op.descripcion || op.nombre;
}

/** La descripción, solo si dice algo más que la etiqueta. */
export function descripcionExtra(op: Operacion): string | null {
  const descripcion = (op.descripcion ?? "").trim();
  if (!descripcion || sinTildes(descripcion).startsWith("gestion basica")) return null;
  const etiqueta = sinTildes(etiquetaDe(op)).replace(/[.\s]+$/, "");
  const resto = sinTildes(descripcion).replace(/[.\s]+$/, "");
  return resto === etiqueta ? null : descripcion;
}

export function nombreDe(entidad: Entidad): string {
  if (entidad.nombre) return entidad.nombre;
  const texto = entidad.id.replace(/_/g, " ");
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

export interface Grupo {
  titulo: string;
  operaciones: Operacion[];
}

export function agrupar(entidad: Entidad): Grupo[] {
  return GRUPOS.map(({ naturaleza, titulo }) => ({
    titulo,
    operaciones: entidad.operaciones.filter((op) => naturalezaDe(op) === naturaleza),
  })).filter((g) => g.operaciones.length > 0);
}

/** La operación con que abre una entidad: su primer listado o, si no hay, la primera del menú. */
export function operacionInicial(entidad: Entidad): Operacion | undefined {
  return agrupar(entidad)[0]?.operaciones[0];
}

export interface Ubicacion {
  entidad: Entidad | undefined;
  operacion: Operacion | undefined;
}

/** `#/sale/OP-03` -> la entidad y la operación; si no existen, las primeras. */
export function ubicar(modelo: Modelo, hash: string): Ubicacion {
  const [idEntidad = "", idOperacion = ""] = decodeURIComponent(hash.replace(/^#\/?/, "")).split("/");
  const entidad = modelo.entidades.find((e) => e.id === idEntidad) ?? modelo.entidades[0];
  if (!entidad) return { entidad: undefined, operacion: undefined };
  const operacion = entidad.operaciones.find((o) => o.identificador === idOperacion) ?? operacionInicial(entidad);
  return { entidad, operacion };
}

export function direccion(entidad: Entidad, op: Operacion): string {
  return `#/${encodeURIComponent(entidad.id)}/${encodeURIComponent(op.identificador)}`;
}
