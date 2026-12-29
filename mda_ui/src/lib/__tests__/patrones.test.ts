import { describe, expect, it } from "vitest";

import { alternarEstrategia, esDecisionPatrones, estrategiasActivas, type DecisionPatrones } from "../patrones";

function decision(): DecisionPatrones {
  return {
    resumen: "Conviene aislar el IVA.",
    estrategias: [
      { regla: "RN-01", operaciones: ["OP-1"], justificacion: "tasa cambiante", aplicar: true, enunciado: "IVA" },
      { regla: "RN-04", operaciones: ["OP-2"], justificacion: "recargo", aplicar: true, enunciado: null },
    ],
    descartadas: [{ regla: "RN-05", motivo: "aritmética fija" }],
    patrones_del_estilo: ["Repository"],
  };
}

describe("patrones", () => {
  it("reconoce el artefacto", () => {
    expect(esDecisionPatrones(decision())).toBe(true);
    expect(esDecisionPatrones({ estilo_recomendado: "x" })).toBe(false);
  });

  it("desactivar una estrategia no toca las demás ni muta el original", () => {
    const original = decision();
    const editada = alternarEstrategia(original, "RN-01", false);
    expect(editada.estrategias.map((e) => e.aplicar)).toEqual([false, true]);
    expect(original.estrategias[0].aplicar).toBe(true);
    expect(estrategiasActivas(editada)).toBe(1);
  });
});
