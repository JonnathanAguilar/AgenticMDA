/** Presentación de nombres y valores para el usuario del negocio. */

import type { Campo, Modelo, Operacion } from "./modelo";

/** Etiquetas en español por nombre de campo, reunidas de todo el modelo. */
const etiquetasPorNombre = new Map<string, string>();
const entidadesPorId = new Map<string, string>();

/** Palabras técnicas frecuentes, para cuando ningún campo del modelo trae etiqueta. */
const TRADUCCIONES: Record<string, string> = {
  id: "Código",
  name: "Nombre",
  description: "Descripción",
  date: "Fecha",
  total: "Total",
  subtotal: "Subtotal",
  quantity: "Cantidad",
  price: "Precio",
  unit_price: "Precio unitario",
  sale_price: "Precio de venta",
  purchase_price: "Precio de compra",
  cost: "Costo",
  stock: "Existencia",
  status: "Estado",
  active: "Activo",
  is_active: "Activo",
  created_at: "Fecha de registro",
  updated_at: "Fecha de modificación",
  email: "Correo electrónico",
  phone: "Teléfono",
  address: "Dirección",
  tax_id: "Identificación",
  notes: "Observaciones",
  reason: "Motivo",
  amount: "Monto",
  discount: "Descuento",
  discount_percentage: "Porcentaje de descuento",
  tax: "Impuesto",
  unit: "Unidad",
  category: "Categoría",
  customer: "Cliente",
  supplier: "Proveedor",
  product: "Producto",
  sale: "Venta",
  purchase: "Compra",
  month: "Mes",
  year: "Año",
};

/** ¿La etiqueta es solo el identificador sin guiones (lo que el modelo pone si no sabe)? */
function esIdentificador(etiqueta: string | undefined, nombre: string): boolean {
  return !etiqueta || etiqueta.trim().toLowerCase() === nombre.replace(/_/g, " ").trim().toLowerCase();
}

/** Reúne las etiquetas en español del modelo; se llama una vez al cargarlo. */
export function registrarEtiquetas(modelo: Modelo): void {
  etiquetasPorNombre.clear();
  entidadesPorId.clear();
  const visitar = (campo: Campo) => {
    if (!esIdentificador(campo.etiqueta, campo.nombre) && !etiquetasPorNombre.has(campo.nombre))
      etiquetasPorNombre.set(campo.nombre, campo.etiqueta!);
    campo.elementos?.forEach(visitar);
  };
  for (const entidad of modelo.entidades) {
    if (entidad.nombre) entidadesPorId.set(entidad.id, entidad.nombre);
    // Primero las entradas: los formularios llevan la descripción de cada dato.
    for (const op of entidad.operaciones) op.entrada.forEach(visitar);
    for (const op of entidad.operaciones) op.salida.forEach(visitar);
  }
}

/** El nombre de un campo a partir de su identificador, en español si hay cómo. */
export function etiquetaDeNombre(nombre: string): string {
  return etiquetasPorNombre.get(nombre) ?? TRADUCCIONES[nombre] ?? entidadesPorId.get(nombre) ?? humanizar(nombre);
}

/** El nombre de una entidad (`sale` -> «Venta»). */
export function nombreDeEntidad(id: string): string {
  return entidadesPorId.get(id) ?? TRADUCCIONES[id] ?? humanizar(id);
}

/** El nombre de un campo para el usuario: su etiqueta del modelo o, si no la tiene en español, la de otro uso del mismo campo. */
export function nombreCampo(
  campo: { nombre: string; etiqueta?: string; descripcion?: string } | undefined,
  nombre?: string,
): string {
  const identificador = campo?.nombre ?? nombre ?? "";
  // «Indica si el cliente pide nota de venta» -> «El cliente pide nota de venta»: el modelo
  // deja como etiqueta solo la primera palabra («Indica»).
  const indica = /^indica si\s+(.+?)[.\s]*$/i.exec(campo?.descripcion?.trim() ?? "");
  if (indica && (!campo?.etiqueta || campo.etiqueta.trim().toLowerCase().startsWith("indica"))) return capital(indica[1]);
  if (campo && !esIdentificador(campo.etiqueta, identificador)) return campo.etiqueta!;
  return etiquetaDeNombre(identificador);
}

function capital(texto: string): string {
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

/** `unit_price` -> «Unit price»; `daily_summary` -> «Daily summary». */
export function humanizar(identificador: string): string {
  const texto = identificador.replace(/_/g, " ").trim();
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

const ACCIONES: Record<string, string> = {
  GET: "Consultar",
  POST: "Registrar",
  PUT: "Guardar cambios",
  PATCH: "Aplicar",
  DELETE: "Eliminar",
};

const POR_NATURALEZA: Record<string, string> = {
  listado: "Actualizar",
  consulta: "Consultar",
  creacion: "Registrar",
  actualizacion: "Guardar cambios",
  eliminacion: "Eliminar",
  accion: "Ejecutar",
};

export function textoDelBoton(op: Operacion): string {
  return (op.naturaleza && POR_NATURALEZA[op.naturaleza]) || ACCIONES[op.metodo] || "Enviar";
}

export function formatearValor(valor: unknown, campo?: Campo): string {
  if (valor === null || valor === undefined || valor === "") return "—";
  if (typeof valor === "boolean") return valor ? "Sí" : "No";
  if (campo?.tipo === "decimal" && !Number.isNaN(Number(valor))) {
    return Number(valor).toLocaleString("es", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  // Fechas como se escriben aquí: 15/12/2026.
  if (campo?.tipo === "fecha" && typeof valor === "string" && /^\d{4}-\d{2}-\d{2}$/.test(valor)) {
    const [anio, mes, dia] = valor.split("-");
    return `${dia}/${mes}/${anio}`;
  }
  if (campo?.tipo === "fecha_hora" && typeof valor === "string") {
    const fecha = new Date(valor);
    if (!Number.isNaN(fecha.getTime())) return fecha.toLocaleString("es", { dateStyle: "short", timeStyle: "short" });
  }
  if (typeof valor === "object") return JSON.stringify(valor);
  return String(valor);
}
