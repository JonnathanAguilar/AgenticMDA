import { describe, expect, it } from "vitest";

import { formatearValor, humanizar } from "./formato";
import type { Campo, Operacion } from "./modelo";
import { construirPeticion, convertir, ErrorDeFormulario, faltantes, mensajeDeError } from "./peticion";

function campo(parcial: Partial<Campo> & { nombre: string }): Campo {
  return { tipo: "texto", obligatorio: true, opciones: [], descripcion: "", referencia: null, ...parcial };
}

function operacion(parcial: Partial<Operacion>): Operacion {
  return {
    identificador: "OP-1",
    nombre: "op",
    origen_cim: "HU-01",
    descripcion: "",
    metodo: "POST",
    ruta: "/sales",
    parametros_ruta: [],
    envio: "cuerpo",
    coleccion: false,
    codigo_exito: 201,
    entrada: [],
    salida: [],
    ...parcial,
  };
}

describe("convertir", () => {
  it("tipa enteros, decimales y booleanos como los espera el esquema", () => {
    expect(convertir(campo({ nombre: "n", tipo: "entero" }), "3")).toBe(3);
    expect(convertir(campo({ nombre: "p", tipo: "decimal" }), "10,50")).toBe("10.50");
    expect(convertir(campo({ nombre: "b", tipo: "booleano" }), undefined)).toBe(false);
    expect(convertir(campo({ nombre: "t" }), "")).toBeUndefined();
  });

  it("rechaza un entero con decimales", () => {
    expect(() => convertir(campo({ nombre: "n", tipo: "entero" }), "2.5")).toThrow(ErrorDeFormulario);
  });

  it("convierte cada fila de una lista con los campos del elemento", () => {
    const lineas = campo({
      nombre: "lines",
      tipo: "lista",
      elementos: [campo({ nombre: "product_id", tipo: "entero" }), campo({ nombre: "quantity", tipo: "entero" })],
    });
    expect(convertir(lineas, [{ product_id: "7", quantity: "2" }])).toEqual([{ product_id: 7, quantity: 2 }]);
  });
});

describe("construirPeticion", () => {
  it("un alta envía su cuerpo JSON y omite los opcionales vacíos", () => {
    const op = operacion({
      entrada: [campo({ nombre: "total", tipo: "decimal" }), campo({ nombre: "customer_id", tipo: "entero", obligatorio: false })],
    });
    const peticion = construirPeticion("/api", op, { total: "15.00", customer_id: "" });
    expect(peticion).toEqual({ url: "/api/sales", metodo: "POST", cuerpo: '{"total":"15.00"}' });
  });

  it("una consulta envía sus entradas por query", () => {
    const op = operacion({ metodo: "GET", ruta: "/reports/daily", envio: "query", entrada: [campo({ nombre: "report_date", tipo: "fecha" })] });
    expect(construirPeticion("/api/", op, { report_date: "2026-10-03" })).toEqual({
      url: "/api/reports/daily?report_date=2026-10-03",
      metodo: "GET",
    });
  });

  it("sustituye los parámetros de la ruta", () => {
    const op = operacion({ metodo: "DELETE", ruta: "/invoices/{invoice_number}", entrada: [campo({ nombre: "invoice_number" })] });
    expect(construirPeticion("/api", op, { invoice_number: "F-1/2" }).url).toBe("/api/invoices/F-1%2F2");
    expect(() => construirPeticion("/api", op, {})).toThrow(/dirección/);
  });

  it("detecta los obligatorios que faltan", () => {
    const op = operacion({ entrada: [campo({ nombre: "a" }), campo({ nombre: "b", obligatorio: false })] });
    expect(faltantes(op, {})).toEqual(["a"]);
  });
});

describe("mensajes y formato", () => {
  it("resume los errores de validación de Pydantic", () => {
    const cuerpo = { detail: [{ loc: ["body", "quantity"], msg: "Input should be a valid integer" }] };
    expect(mensajeDeError(422, cuerpo)).toBe("quantity: Input should be a valid integer");
    expect(mensajeDeError(422, { detail: "El producto no existe." })).toBe("El producto no existe.");
  });

  it("humaniza identificadores y formatea valores", () => {
    expect(humanizar("unit_price")).toBe("Unit price");
    expect(formatearValor(true)).toBe("Sí");
    expect(formatearValor(null)).toBe("—");
  });
});
