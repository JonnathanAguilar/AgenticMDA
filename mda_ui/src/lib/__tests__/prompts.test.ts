import { describe, expect, it } from "vitest";

import {
  etiquetasDeMetadata,
  peticionDePrompts,
  piezasCambiadas,
  resumenPrompts,
  revisarVariables,
  variablesUsadas,
} from "../prompts";

describe("variablesUsadas", () => {
  it("encuentra las variables con o sin espacios y con filtros", () => {
    expect(variablesUsadas("{{cim}} y {{ pila }} y {{ pim | trim }}")).toEqual(
      new Set(["cim", "pila", "pim"]),
    );
  });

  it("ignora llaves simples como las rutas de ejemplo", () => {
    expect(variablesUsadas("'/invoices/{invoice_id}'")).toEqual(new Set());
  });
});

describe("revisarVariables", () => {
  const user = { nombre: "user", obligatorias: ["pila", "estilo", "pim"], opcionales: [] };

  it("reporta las obligatorias que faltan y las desconocidas", () => {
    expect(revisarVariables("{{ pila }} {{ pmi }}", user)).toEqual({
      faltan: ["estilo", "pim"],
      sobran: ["pmi"],
    });
  });

  it("acepta las opcionales", () => {
    const reparacion = {
      nombre: "reparacion",
      obligatorias: ["peticion", "retroalimentacion"],
      opcionales: ["intento"],
    };
    expect(revisarVariables("{{ peticion }} {{ intento }} {{ retroalimentacion }}", reparacion)).toEqual({
      faltan: [],
      sobran: [],
    });
  });
});

describe("piezasCambiadas", () => {
  it("compara normalizando saltos de línea y blancos extremos", () => {
    const a = { system: "Rol\n", user: "Pide {{ cim }}" };
    const b = { system: "Rol\r\n", user: "Pide  {{ cim }}" };
    expect(piezasCambiadas(a, b)).toEqual(["user"]);
  });
});

describe("peticionDePrompts", () => {
  it("omite los agentes que usan la activa", () => {
    expect(peticionDePrompts({ CIM: "", PIM: "" })).toBeNull();
    expect(peticionDePrompts({ CIM: "2", PATRONES: "borrador" })).toEqual({ CIM: 2, PATRONES: "borrador" });
  });
});

describe("resumenPrompts", () => {
  it("colapsa cuando los cuatro agentes usan la misma etiqueta", () => {
    expect(resumenPrompts({ CIM: "v1", PIM: "v1", PATRONES: "v1", CODE: "v1" })).toBe("v1");
  });

  it("detalla cuando difieren y no dice nada sin datos", () => {
    expect(resumenPrompts({ CIM: "v2", PIM: "borrador", PATRONES: "v1", CODE: "v1" })).toBe(
      "CIM v2 · PIM borrador · PATRONES v1 · CODE v1",
    );
    expect(resumenPrompts({})).toBeNull();
  });
});

describe("etiquetasDeMetadata", () => {
  it("traduce la referencia registrada a una etiqueta", () => {
    expect(
      etiquetasDeMetadata({
        prompts: { CIM: { version: 2, estado: "publicada" }, PIM: { version: 3, estado: "borrador" } },
      }),
    ).toEqual({ CIM: "v2", PIM: "borrador" });
    expect(etiquetasDeMetadata(undefined)).toEqual({});
  });
});
