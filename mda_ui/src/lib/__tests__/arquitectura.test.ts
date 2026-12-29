import { describe, expect, it } from "vitest";

import {
  elegir,
  esDecisionArquitectonica,
  estiloVigente,
  evaluacionesOrdenadas,
  seApartaDeLaRecomendacion,
  type DecisionArquitectonica,
} from "../arquitectura";

function decision(): DecisionArquitectonica {
  return {
    estilo_recomendado: "por_capas",
    justificacion: "Sistema pequeño.",
    factores: [{ referencia: "HU-01", observacion: "alta directa", favorece: "por_capas" }],
    evaluaciones: [
      { estilo: "hexagonal", adecuacion: "media", ventajas: ["a"], desventajas: ["b"] },
      { estilo: "por_capas", adecuacion: "alta", ventajas: ["c"], desventajas: ["d"] },
    ],
    estilo_elegido: "por_capas",
  };
}

describe("arquitectura", () => {
  it("reconoce el artefacto", () => {
    expect(esDecisionArquitectonica(decision())).toBe(true);
    expect(esDecisionArquitectonica({ entidades: [] })).toBe(false);
  });

  it("la recomendada va primero", () => {
    expect(evaluacionesOrdenadas(decision()).map((e) => e.estilo)).toEqual(["por_capas", "hexagonal"]);
  });

  it("elegir otro estilo conserva la recomendación y marca el apartamiento", () => {
    const elegida = elegir(decision(), "hexagonal");
    expect(elegida.estilo_recomendado).toBe("por_capas");
    expect(estiloVigente(elegida)).toBe("hexagonal");
    expect(seApartaDeLaRecomendacion(elegida)).toBe(true);
    expect(seApartaDeLaRecomendacion(decision())).toBe(false);
  });

  it("sin elección vale la recomendación", () => {
    expect(estiloVigente({ ...decision(), estilo_elegido: null })).toBe("por_capas");
  });
});
