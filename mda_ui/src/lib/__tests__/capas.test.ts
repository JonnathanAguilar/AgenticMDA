import { describe, expect, it } from "vitest";

import { capasDelGrupo, esDecision, GRUPOS, PRESENTACION_CAPAS } from "../capas";
import { CAPAS } from "../eventos";

describe("presentación de las capas", () => {
  it("los grupos cubren todas las capas una sola vez, en el orden del pipeline", () => {
    const agrupadas = GRUPOS.flatMap(({ grupo }) => capasDelGrupo(grupo));
    expect([...agrupadas].sort()).toEqual([...CAPAS].sort());
    expect(capasDelGrupo("modelos")).toEqual(["REQUISITOS", "CIM", "PIM", "PSM"]);
  });

  it("solo arquitectura y patrones son decisiones", () => {
    expect(CAPAS.filter(esDecision)).toEqual(["ARQ", "PATRONES"]);
  });

  it("los pasos del eje MDA son consecutivos y las decisiones no tienen paso", () => {
    const pasos = CAPAS.filter((c) => !esDecision(c)).map((c) => PRESENTACION_CAPAS[c].paso);
    expect(pasos).toEqual([1, 2, 3, 4, 5, 6]);
    expect(PRESENTACION_CAPAS.ARQ.paso).toBeUndefined();
  });

  it("cada decisión alimenta a una capa MDA posterior", () => {
    for (const capa of CAPAS.filter(esDecision)) {
      const destino = PRESENTACION_CAPAS[capa].alimenta;
      expect(destino).toBeDefined();
      expect(esDecision(destino!)).toBe(false);
      expect(CAPAS.indexOf(destino!)).toBeGreaterThan(CAPAS.indexOf(capa));
    }
  });

  it("arquitectura y patrones son marcas sobre el PIM: las dos las usa el PSM (M1)", () => {
    expect(PRESENTACION_CAPAS.ARQ.alimenta).toBe("PSM");
    expect(PRESENTACION_CAPAS.PATRONES.alimenta).toBe("PSM");
    expect(CAPAS.indexOf("PATRONES")).toBeLessThan(CAPAS.indexOf("PSM"));
  });
});
