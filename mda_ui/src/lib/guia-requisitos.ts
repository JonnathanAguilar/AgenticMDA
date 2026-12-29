/** Guía para describir el negocio: esqueleto mínimo y ejemplo (funciones puras). */

export interface ApartadoGuia {
  titulo: string;
  pista: string;
  /** Si falta, el sistema queda incompleto (se avisa antes de lanzar). */
  esencial: boolean;
}

export const APARTADOS: ApartadoGuia[] = [
  { titulo: "Mi negocio", pista: "¿A qué se dedica? ¿Qué vende y a quién?", esencial: true },
  {
    titulo: "Quiénes usarán el sistema",
    pista: "Por ejemplo: dueño, cajero, bodeguero. ¿Qué puede hacer cada uno y qué no?",
    esencial: true,
  },
  {
    titulo: "Lo que necesito registrar",
    pista: "Productos, clientes, proveedores, categorías… y qué datos lleva cada uno (por ejemplo, el cliente con nombre y RUC o cédula).",
    esencial: true,
  },
  { titulo: "Ventas", pista: "¿Cómo vende? ¿Emite factura? ¿Hay descuentos? ¿Cobra IVA?", esencial: true },
  {
    titulo: "Compras e inventario",
    pista: "¿Cómo entra la mercadería? ¿Controla existencias? ¿Qué pasa si no hay suficiente?",
    esencial: false,
  },
  {
    titulo: "Reglas del negocio",
    pista: "Límites, cálculos y prohibiciones: «no se vende sin existencia», «el descuento máximo es 10 %».",
    esencial: true,
  },
  { titulo: "Informes", pista: "¿Qué quiere ver? Ventas del día, productos por agotarse…", esencial: false },
  {
    titulo: "Lo que no necesito",
    pista: "Lo que el sistema no debe hacer o que ya hace otro programa (por ejemplo, el envío al SRI).",
    esencial: false,
  },
];

const encabezado = (titulo: string) => `## ${titulo}`;
const pistaComoLinea = (pista: string) => `(${pista})`;

/** El esqueleto vacío: un encabezado y su pista por apartado. */
export function esqueleto(): string {
  return APARTADOS.map((a) => `${encabezado(a.titulo)}\n${pistaComoLinea(a.pista)}\n`).join("\n");
}

export const EJEMPLO = `## Mi negocio
Tengo una ferretería pequeña en el barrio. Vendo herramientas, pintura, tornillería y material eléctrico a clientes del sector y a maestros de obra.

## Quiénes usarán el sistema
Yo, como dueño, y dos vendedores. Los vendedores registran ventas y consultan productos; solo yo cambio precios, registro compras y veo los informes.

## Lo que necesito registrar
Productos con código, nombre, categoría, precio de venta y existencia. Clientes con nombre, cédula o RUC y teléfono. Proveedores con nombre, RUC y teléfono.

## Ventas
Cada venta lleva el cliente (o consumidor final), los productos y sus cantidades. El sistema calcula el subtotal, el IVA del 15 % y el total, y emite la factura con su número.

## Compras e inventario
Cuando llega mercadería registro la compra al proveedor con sus productos y cantidades, y la existencia sube. Con cada venta la existencia baja.

## Reglas del negocio
No se puede vender más de lo que hay en existencia. El RUC tiene exactamente 13 dígitos. Solo el dueño puede anular una factura.

## Informes
Ventas del día y del mes, y la lista de productos con existencia por debajo de 5 unidades.

## Lo que no necesito
La factura electrónica la envía al SRI el programa de mi contador.
`;

/** Si el texto se armó con la guía (tiene al menos tres de sus encabezados). */
export function usaLaGuia(texto: string): boolean {
  return APARTADOS.filter((a) => texto.includes(encabezado(a.titulo))).length >= 3;
}

/** El texto sin las pistas que el usuario no tocó ni los apartados que dejó vacíos. */
export function limpiarGuia(texto: string): string {
  if (!usaLaGuia(texto)) return texto;
  const pistas = new Set(APARTADOS.map((a) => pistaComoLinea(a.pista)));
  const sinPistas = texto
    .split("\n")
    .filter((linea) => !pistas.has(linea.trim()))
    .join("\n");
  // Un encabezado seguido solo de espacios hasta el siguiente encabezado (o el final) sobra.
  return sinPistas
    .replace(/^## [^\n]*\n\s*(?=^## |(?![\s\S]))/gm, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/** Los apartados esenciales de la guía que siguen vacíos (solo si se usó la guía). */
export function apartadosVacios(texto: string): string[] {
  if (!usaLaGuia(texto)) return [];
  const limpio = limpiarGuia(texto);
  return APARTADOS.filter((a) => a.esencial && !limpio.includes(encabezado(a.titulo))).map((a) => a.titulo);
}
