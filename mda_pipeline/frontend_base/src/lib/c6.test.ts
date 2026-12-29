import { describe, expect, it } from "vitest";

import { graficoDe } from "./informe";
import { calcularLinea, totalDe, valorSugerido, type Catalogo } from "./lineas";
import type { Calculado, Campo, Entidad, Modelo, Operacion } from "./modelo";
import { agrupar, direccion, naturalezaDe, operacionInicial, ubicar } from "./navegacion";
import { mensajeDeError } from "./peticion";
import { errorDeCampo, erroresDelFormulario, resumenDeErrores } from "./validacion";

const campo = (nombre: string, extra: Partial<Campo> = {}): Campo => ({
  nombre,
  tipo: "texto",
  obligatorio: true,
  opciones: [],
  descripcion: "",
  referencia: null,
  ...extra,
});

const op = (identificador: string, extra: Partial<Operacion> = {}): Operacion => ({
  identificador,
  nombre: identificador,
  origen_cim: null,
  descripcion: "",
  metodo: "GET",
  ruta: "/x",
  parametros_ruta: [],
  envio: "query",
  coleccion: false,
  codigo_exito: 200,
  entrada: [],
  salida: [],
  ...extra,
});

// --------------------------------------------------------------------------
// Navegación
// --------------------------------------------------------------------------

describe("menú por naturaleza", () => {
  const venta: Entidad = {
    id: "sale",
    nombre: "Venta",
    descripcion: "",
    operaciones: [
      op("OP-01", { naturaleza: "creacion", metodo: "POST" }),
      op("OP-02", { naturaleza: "listado", coleccion: true }),
      op("OP-03", { naturaleza: "accion", metodo: "POST" }),
    ],
  };
  const modelo = { entidades: [venta] } as unknown as Modelo;

  it("agrupa listar, registrar y acciones en ese orden", () => {
    expect(agrupar(venta).map((g) => [g.titulo, g.operaciones.map((o) => o.identificador)])).toEqual([
      ["Listar", ["OP-02"]],
      ["Registrar", ["OP-01"]],
      ["Acciones", ["OP-03"]],
    ]);
  });

  it("abre la entidad en su listado y ubica cada dirección", () => {
    expect(operacionInicial(venta)?.identificador).toBe("OP-02");
    expect(ubicar(modelo, "#/sale/OP-03").operacion?.identificador).toBe("OP-03");
    expect(ubicar(modelo, "#/nada").operacion?.identificador).toBe("OP-02");
    expect(direccion(venta, venta.operaciones[0])).toBe("#/sale/OP-01");
  });

  it("sin naturaleza declarada la deduce del método", () => {
    expect(naturalezaDe(op("A", { metodo: "GET", coleccion: true }))).toBe("listado");
    expect(naturalezaDe(op("B", { metodo: "DELETE" }))).toBe("eliminacion");
    expect(naturalezaDe(op("C", { metodo: "POST", parametros_ruta: ["id"] }))).toBe("accion");
  });
});

// --------------------------------------------------------------------------
// Validación
// --------------------------------------------------------------------------

describe("validación desde los CHECK", () => {
  const cantidad = campo("quantity", { tipo: "entero", validacion: { min: 0, min_exclusivo: true } });
  const descuento = campo("discount_percentage", { tipo: "decimal", obligatorio: false, validacion: { max: 10 } });

  it("aplica mínimos exclusivos y máximos inclusivos", () => {
    expect(errorDeCampo(cantidad, "0")).toBe("Debe ser mayor que 0.");
    expect(errorDeCampo(cantidad, "2")).toBeNull();
    expect(errorDeCampo(cantidad, "1.5")).toBe("Debe ser un número entero.");
    expect(errorDeCampo(descuento, "10")).toBeNull();
    expect(errorDeCampo(descuento, "12,5")).toBe("Debe ser como máximo 10.");
    expect(errorDeCampo(descuento, "")).toBeNull();
    expect(errorDeCampo(cantidad, "")).toBe("Es obligatorio.");
  });

  it("valida cada línea y lo resume con su número", () => {
    const lineas = campo("lines", { tipo: "lista", elementos: [campo("product_id", { tipo: "entero" }), cantidad] });
    const venta = op("OP-01", { entrada: [lineas, descuento] });
    expect(erroresDelFormulario(venta, { lines: [] })).toEqual({ lines: "Agrega al menos una línea." });
    const errores = erroresDelFormulario(venta, { lines: [{ product_id: "1", quantity: "0" }], discount_percentage: "20" });
    expect(errores).toEqual({ "lines.0.quantity": "Debe ser mayor que 0.", discount_percentage: "Debe ser como máximo 10." });
    expect(resumenDeErrores(venta, errores)).toBe(
      "Cantidad (línea 1): debe ser mayor que 0. · Porcentaje de descuento: debe ser como máximo 10.",
    );
  });
});

// --------------------------------------------------------------------------
// Líneas de una venta
// --------------------------------------------------------------------------

describe("importes de las líneas", () => {
  const elementos = [
    campo("product_id", { tipo: "entero", referencia: { entidad: "product", ruta: "/products" } }),
    campo("quantity", { tipo: "entero" }),
    campo("unit_price", { tipo: "decimal", obligatorio: false, copia_de: { foranea: "product_id", atributo: "price" } }),
  ];
  const calculados: Calculado[] = [{ campo: "line_amount", operador: "*", operandos: ["quantity", "unit_price"] }];
  const catalogo: Catalogo = { product: { "1": { id: 1, price: "0.50" }, "2": { id: 2, price: "1.25" } } };

  it("sugiere el precio del producto y lo usa si el campo queda vacío", () => {
    expect(valorSugerido(elementos[2], { product_id: "2" }, elementos, catalogo)).toBe("1.25");
    expect(calcularLinea({ product_id: "1", quantity: "6" }, elementos, calculados, catalogo)).toEqual({ line_amount: 3 });
    // Un precio escrito prevalece sobre el del producto.
    expect(calcularLinea({ product_id: "1", quantity: "2", unit_price: "0.25" }, elementos, calculados, catalogo)).toEqual({
      line_amount: 0.5,
    });
  });

  it("suma el total, o no lo muestra si una línea está incompleta", () => {
    const filas = [{ product_id: "1", quantity: "6" }, { product_id: "2", quantity: "2" }];
    expect(totalDe("line_amount", filas, elementos, calculados, catalogo)).toBe(5.5);
    expect(totalDe("line_amount", [...filas, { quantity: "1" }], elementos, calculados, catalogo)).toBeNull();
  });
});

// --------------------------------------------------------------------------
// Informes y mensajes
// --------------------------------------------------------------------------

describe("informes", () => {
  const informe = op("OP-09", { informe: true, coleccion: true, salida: [campo("supplier_name"), campo("total", { tipo: "decimal" })] });

  it("grafica una cifra por cada fila con nombre", () => {
    const g = graficoDe(informe, [
      { supplier_name: "Holcim", total: "120.50" },
      { supplier_name: "Adelca", total: "80" },
    ]);
    expect(g?.columnaEtiqueta).toBe("supplier_name");
    expect(g?.barras).toEqual([
      { etiqueta: "Holcim", valor: 120.5 },
      { etiqueta: "Adelca", valor: 80 },
    ]);
  });

  it("no grafica lo que no es un informe ni datos sin nombre", () => {
    expect(graficoDe({ ...informe, informe: false }, [{ supplier_name: "a", total: 1 }, { supplier_name: "b", total: 2 }])).toBeNull();
    expect(graficoDe(informe, [{ total: 1 }, { total: 2 }])).toBeNull();
  });
});

describe("mensajes de error legibles", () => {
  it("traduce permisos, sesión y reglas", () => {
    expect(mensajeDeError(403, { detail: { tipo: "permiso" } })).toBe("Tu rol no tiene permiso para esta operación.");
    expect(mensajeDeError(401, null)).toBe("Tu sesión terminó: vuelve a iniciar sesión.");
    expect(mensajeDeError(422, { detail: "No se vende más de lo que hay.", tipo: "regla_negocio" })).toBe(
      "No se vende más de lo que hay.",
    );
  });
});
