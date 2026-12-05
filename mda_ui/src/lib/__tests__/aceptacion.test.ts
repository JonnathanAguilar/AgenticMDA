import { describe, expect, it } from "vitest";

import { type CriterioAceptacion, type EstadoCriterio, ordenarAceptacion } from "../artefactos";

const criterio = (historia: string, n: number, estado: EstadoCriterio): CriterioAceptacion => ({
  historia, criterio: n, texto: `${historia}.${n}`, estado, dado: null, cuando: null, entonces: null, motivo: null, pasos: [],
});

describe("ordenarAceptacion", () => {
  const criterios = [
    criterio("HU-02", 1, "cumple"),
    criterio("HU-01", 2, "no_ejecutado"),
    criterio("HU-01", 1, "no_cumple"),
    criterio("HU-02", 2, "no_verificable"),
    criterio("HU-03", 1, "no_cumple"),
  ];

  it("pone primero lo que no cumple y después lo no ejecutado, en el orden de las historias", () => {
    expect(ordenarAceptacion(criterios).fallan.map((c) => c.texto)).toEqual(["HU-01.1", "HU-03.1", "HU-01.2"]);
  });

  it("separa lo que se cumple y lo no verificable", () => {
    const { cumplen, noVerificables } = ordenarAceptacion(criterios);
    expect(cumplen.map((c) => c.texto)).toEqual(["HU-02.1"]);
    expect(noVerificables.map((c) => c.texto)).toEqual(["HU-02.2"]);
  });

  it("resume cada historia", () => {
    expect(ordenarAceptacion(criterios).porHistoria).toEqual([
      ["HU-01", { cumple: 0, no_cumple: 1, no_verificable: 0, no_ejecutado: 1 }],
      ["HU-02", { cumple: 1, no_cumple: 0, no_verificable: 1, no_ejecutado: 0 }],
      ["HU-03", { cumple: 0, no_cumple: 1, no_verificable: 0, no_ejecutado: 0 }],
    ]);
  });
});
