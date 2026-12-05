import { describe, expect, it } from "vitest";

import {
  analizar,
  analizarImportacionSinonimos,
  anotarHistoria,
  historiasSinClave,
  normalizarAlias,
} from "../referencias";

describe("analizar", () => {
  it("acepta un objeto JSON", () => {
    expect(analizar('{"a": 1}')).toEqual({ valido: true, artefacto: { a: 1 } });
  });

  it("rechaza un JSON roto y explica por qué", () => {
    const resultado = analizar("{no es json}");
    expect(resultado.valido).toBe(false);
    expect(resultado).toHaveProperty("error");
  });

  it("rechaza lo que no es un objeto", () => {
    expect(analizar("[1, 2]").valido).toBe(false);
    expect(analizar("null").valido).toBe(false);
  });
});

describe("anotarHistoria", () => {
  const cim = {
    resumen: "x",
    historias_usuario: [
      { identificador: "HU-01", actor: "a", necesidad: "n" },
      { identificador: "HU-02", actor: "a", necesidad: "n", _clave_objeto: "product" },
    ],
  };

  it("escribe la clave solo en la historia indicada y conserva el resto", () => {
    const anotado = anotarHistoria(cim, "HU-01", "invoice");

    expect(anotado.historias_usuario).toEqual([
      { identificador: "HU-01", actor: "a", necesidad: "n", _clave_objeto: "invoice" },
      { identificador: "HU-02", actor: "a", necesidad: "n", _clave_objeto: "product" },
    ]);
    expect(anotado.resumen).toBe("x");
    // El original no se muta.
    expect(cim.historias_usuario[0]).not.toHaveProperty("_clave_objeto");
  });

  it("lista las historias que aún no tienen clave", () => {
    expect(historiasSinClave(cim)).toEqual(["HU-01"]);
    expect(historiasSinClave(anotarHistoria(cim, "HU-01", "invoice"))).toEqual([]);
    expect(historiasSinClave(null)).toEqual([]);
  });
});

describe("analizarImportacionSinonimos", () => {
  const canonicos = ["invoice", "customer", "product"];
  const existentes = { comprobante: "invoice", usuario: "product" };
  const leer = (texto: string, opciones = {}) =>
    analizarImportacionSinonimos(texto, { existentes, canonicos, ...opciones });

  it("normaliza el alias como lo hace el emparejamiento", () => {
    expect(normalizarAlias("  Número de Factura ")).toBe("numero_de_factura");
  });

  it("clasifica cada alias frente a lo que ya hay", () => {
    const lectura = leer('{"invoice": ["Comprobante", "boleta"], "customer": "cliente_final"}');

    expect(lectura.valido).toBe(true);
    if (!lectura.valido) return;
    expect(lectura.entradas.map((e) => [e.alias, e.estado])).toEqual([
      ["comprobante", "igual"],
      ["boleta", "nuevo"],
      ["cliente_final", "nuevo"],
    ]);
    expect(lectura.resultado).toEqual({
      comprobante: "invoice",
      usuario: "product",
      boleta: "invoice",
      cliente_final: "customer",
    });
    expect(lectura.bajas).toEqual([]);
  });

  it("marca el alias que cambia de canónico y dice cuál era", () => {
    const lectura = leer('{"customer": ["usuario"]}');

    if (!lectura.valido) throw new Error("debería ser válido");
    expect(lectura.entradas[0]).toMatchObject({
      alias: "usuario",
      canonico: "customer",
      estado: "cambia",
      anterior: "product",
    });
  });

  it("descarta lo que rompería el emparejamiento en vez de guardarlo", () => {
    const lectura = leer(
      '{"inventado": ["x"], "invoice": ["", "customer", "dup"], "product": ["dup"]}',
    );

    if (!lectura.valido) throw new Error("debería ser válido");
    expect(lectura.cuenta.invalido).toBe(4);
    expect(lectura.entradas.filter((e) => e.estado === "invalido").map((e) => e.motivo)).toEqual([
      "El canónico no existe en la referencia.",
      "Alias vacío.",
      "El alias ya es un nombre de la referencia; declararlo la desplazaría.",
      "El mismo alias ya se asignó a 'invoice' en este JSON.",
    ]);
    expect(lectura.resultado).toEqual({ ...existentes, dup: "invoice" });
  });

  it("en modo reemplazar informa de los alias que se perderían", () => {
    const lectura = leer('{"invoice": ["boleta"]}', { modo: "reemplazar" });

    if (!lectura.valido) throw new Error("debería ser válido");
    expect(lectura.resultado).toEqual({ boleta: "invoice" });
    expect(lectura.bajas).toEqual(["comprobante", "usuario"]);
  });

  it("rechaza lo que no es un objeto de alias", () => {
    expect(leer("[1]").valido).toBe(false);
    expect(leer("{roto").valido).toBe(false);
  });
});
