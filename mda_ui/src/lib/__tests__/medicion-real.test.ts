import { describe, expect, it } from "vitest";

import { type MetricasInforme, desgloseMedicion } from "../artefactos";

const base: MetricasInforme = {
  rutas_totales: 24,
  conformes: 5,
  codigo_inesperado: 0,
  rechazos_4xx: 0,
  errores_5xx: 3,
  sin_respuesta: 0,
  tasa_conformidad: 0.2083,
  errores_5xx_del_modelo: 1,
};

describe("medición real (C1)", () => {
  it("usa la tasa real y separa los defectos de las reglas verificadas", () => {
    const d = desgloseMedicion({
      ...base,
      rechazos_regla: 2,
      rechazos_contrato: 1,
      rechazos_no_trazables: 4,
      sin_dependencia: 9,
      errores_5xx_derivados: 1,
      errores_5xx_de_plantilla: 0,
      tasa_real: 0.2083,
      defectos_4xx: 5,
    });
    expect(d.tasaReal).toBe(0.2083);
    expect(d.reglasVerificadas).toBe(2);
    expect(d.defectos4xx).toBe(5);
    expect(d.origen5xx).toEqual({ modelo: 1, derivado: 1, plantilla: 0, indeterminado: 1 });
  });

  it("lee un informe anterior a C1 sin los campos nuevos", () => {
    const d = desgloseMedicion({ ...base, rechazos_contrato: 2 });
    expect(d.tasaReal).toBe(0.2083);
    expect(d.defectos4xx).toBe(2);
    expect(d.sinDependencia).toBe(0);
    expect(d.origen5xx.indeterminado).toBe(2);
  });
});

describe("tasa semántica (M5)", () => {
  it("usa la del informe si la trae", () => {
    expect(desgloseMedicion({ ...base, tasa_semantica: 0.125 }).tasaSemantica).toBe(0.125);
  });

  it("la calcula en un informe anterior: conformes que no incumplen, sobre todas las rutas", () => {
    // 5 conformes, una con postcondiciones incumplidas (la venta con totales en 0).
    const d = desgloseMedicion({ ...base, conformes_que_incumplen: 1 });
    expect(d.tasaSemantica).toBeCloseTo(4 / 24);
    expect(desgloseMedicion({ ...base, rutas_totales: 0, conformes: 0 }).tasaSemantica).toBe(0);
  });
});
