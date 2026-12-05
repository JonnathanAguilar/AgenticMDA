import { describe, expect, it } from "vitest";

import { type CriterioAceptacion, criteriosPorHistoria, resumenPostcondiciones } from "../artefactos";

const criterio = (historia: string, numero: number): CriterioAceptacion => ({
  historia,
  criterio: numero,
  texto: `criterio ${numero}`,
  estado: "cumple",
  dado: null,
  cuando: null,
  entonces: null,
  motivo: null,
  pasos: [],
});

describe("validación semántica (R2-F3b)", () => {
  it("agrupa los criterios por historia y los ordena", () => {
    const grupos = criteriosPorHistoria([criterio("HU-02", 1), criterio("HU-01", 2), criterio("HU-01", 1)]);
    expect(grupos.map(([h, cs]) => [h, cs.map((c) => c.criterio)])).toEqual([
      ["HU-01", [1, 2]],
      ["HU-02", [1]],
    ]);
  });

  it("resume las postcondiciones evaluadas de una sonda", () => {
    const post = (cumple: boolean | null) => ({ indice: 0, texto: "x", ocl: null, cumple, detalle: null });
    expect(resumenPostcondiciones([post(true), post(false), post(null)])).toEqual({
      cumplidas: 1,
      evaluadas: 2,
      incumple: true,
    });
    expect(resumenPostcondiciones(undefined)).toEqual({ cumplidas: 0, evaluadas: 0, incumple: false });
  });
});
