import { describe, expect, it } from "vitest";

import { CATEGORIAS_EXCLUSION, exclusionesDe, quitarExclusion, type ExclusionAlcance } from "../alcance";

const exclusion = (identificador: string): ExclusionAlcance => ({
  identificador,
  cita: "envíe la factura al SRI",
  categoria: "integracion_externa",
  motivo: "Conectarse con el SRI es una integración con otro sistema.",
  alternativa: "La factura queda completa en el sistema.",
});

describe("frontera de alcance", () => {
  it("una ejecución anterior sin frontera no tiene exclusiones", () => {
    expect(exclusionesDe({})).toEqual([]);
    expect(exclusionesDe(null)).toEqual([]);
  });

  it("quitar una exclusión no toca el artefacto original", () => {
    const lista = { fuera_de_alcance: [exclusion("FA-01"), exclusion("FA-02")] };
    const sin = quitarExclusion(lista, 0);
    expect(sin.fuera_de_alcance?.map((e) => e.identificador)).toEqual(["FA-02"]);
    expect(lista.fuera_de_alcance).toHaveLength(2);
  });

  it("cada categoría del esquema tiene etiqueta", () => {
    expect(Object.keys(CATEGORIAS_EXCLUSION)).toHaveLength(7);
  });
});
