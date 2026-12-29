import { describe, expect, it } from "vitest";

import {
  acomodarPipeline,
  GRUPO,
  MEDIDAS_COMPACTAS,
  interpretarGrafo,
  nodoDeCapa,
  ordenarBloques,
  pasosExplicacion,
} from "../grafo-pipeline";
// Respuesta real de `GET /graph`: si la topología cambia, se regenera desde la API.
import grafoBackend from "./grafo-backend.json";

const modelo = interpretarGrafo(grafoBackend);

describe("interpretar el grafo del backend", () => {
  it("reconoce los nodos de capa y los especiales", () => {
    expect(nodoDeCapa("pim_qa")).toEqual({ capa: "PIM", rol: "qa" });
    expect(nodoDeCapa("patrones_agente")).toEqual({ capa: "PATRONES", rol: "agente" });
    expect(nodoDeCapa("abortar")).toBeNull();
    expect(nodoDeCapa("foo_qa")).toBeNull();
  });

  it("agrupa agente y QA de cada capa en un bloque, y separa los carriles", () => {
    const capas = modelo.bloques.filter((b) => b.tipo === "capa");
    expect(capas).toHaveLength(8);
    expect(capas.every((b) => b.nodos.length === 2)).toBe(true);
    const decisiones = modelo.bloques.filter((b) => b.carril === "decision").map((b) => b.id);
    expect(decisiones.sort()).toEqual(["ARQ", "PATRONES"]);
    expect(modelo.bloques.find((b) => b.id === "abortar")?.carril).toBe("aborto");
  });

  it("clasifica las aristas", () => {
    const tipo = (o: string, d: string) =>
      modelo.aristas.find((a) => a.origen === o && a.destino === d)?.tipo;
    expect(tipo("pim_agente", "pim_qa")).toBe("interna");
    expect(tipo("pim_qa", "pim_agente")).toBe("reparar");
    expect(tipo("pim_qa", "arq_agente")).toBe("avanzar");
    expect(tipo("pim_qa", "abortar")).toBe("abortar");
    expect(tipo("abortar", "__end__")).toBe("abortar");
  });

  it("solo la Macro-QA de Docker no tiene bucle de reparación", () => {
    expect(modelo.conReparacion.has("PIM")).toBe(true);
    expect(modelo.conReparacion.has("DOCKER")).toBe(false);
  });
});

describe("acomodo", () => {
  it("ordena los bloques a lo largo del flujo", () => {
    const orden = ordenarBloques(modelo);
    // `abortar` queda fuera del flujo principal: tiene su propio carril.
    const secuencia = [...orden.entries()]
      .filter(([id]) => id !== "abortar")
      .sort((a, b) => a[1] - b[1])
      .map(([id]) => id);
    expect(secuencia).toEqual([
      "__start__",
      "REQUISITOS",
      "CIM",
      "PIM",
      "ARQ",
      "PSM",
      "PATRONES",
      "CODE",
      "DOCKER",
      "finalizar",
      "__end__",
    ]);
  });

  it("el carril principal crece hacia la derecha y las decisiones quedan arriba, entre sus vecinas", () => {
    const cajas = acomodarPipeline(modelo);
    const x = (id: string) => cajas.get(id)!.x;
    expect(x("REQUISITOS")).toBeLessThan(x("CIM"));
    expect(x("PIM")).toBeLessThan(x("PSM"));
    expect(cajas.get("ARQ")!.y).toBeLessThan(cajas.get("PIM")!.y);

    const centro = (id: string) => x(id) + cajas.get(id)!.ancho / 2;
    expect(centro("ARQ")).toBeCloseTo((centro("PIM") + centro("PSM")) / 2);
    expect(centro("PATRONES")).toBeCloseTo((centro("PSM") + centro("CODE")) / 2);
    // Las dos decisiones no se tocan.
    expect(x("ARQ") + GRUPO.ancho).toBeLessThan(x("PATRONES"));
    expect(cajas.get("abortar")!.y).toBeGreaterThan(cajas.get("PIM")!.y);
  });

  it("no se cuelga con un ciclo inesperado", () => {
    const ciclico = interpretarGrafo({
      nodos: ["pim_agente", "pim_qa", "psm_agente", "psm_qa"],
      aristas: [
        { origen: "pim_qa", destino: "psm_agente", etiqueta: "avanzar" },
        { origen: "psm_qa", destino: "pim_agente", etiqueta: "avanzar" },
      ],
    });
    expect(acomodarPipeline(ciclico).size).toBe(2);
  });

  it("el acomodo compacto conserva el orden y ocupa menos ancho", () => {
    const normal = acomodarPipeline(modelo);
    const compacto = acomodarPipeline(modelo, MEDIDAS_COMPACTAS);
    const ancho = (cajas: typeof normal) => Math.max(...[...cajas.values()].map((c) => c.x + c.ancho));
    expect(ancho(compacto)).toBeLessThan(ancho(normal) * 0.75);
    // Solo las capas: el inicio, el fin y el aborto quedan para la vista ampliada.
    expect([...compacto.keys()].every((id) => modelo.bloques.find((b) => b.id === id)?.tipo === "capa")).toBe(true);
    const x = (id: string) => compacto.get(id)!.x;
    expect(x("REQUISITOS")).toBeLessThan(x("CIM"));
    expect(x("ARQ") + MEDIDAS_COMPACTAS.grupo.ancho).toBeLessThan(x("PATRONES"));
  });
});

describe("recorrido explicado", () => {
  it("cuenta el flujo en orden y termina en abortar", () => {
    const pasos = pasosExplicacion(modelo, false);
    expect(pasos.map((p) => p.bloque)).toEqual([
      "__start__",
      "REQUISITOS",
      "CIM",
      "PIM",
      "ARQ",
      "PSM",
      "PATRONES",
      "CODE",
      "DOCKER",
      "finalizar",
      "abortar",
    ]);
    expect(pasos.find((p) => p.bloque === "ARQ")?.texto).toContain("No transforma el modelo");
    expect(pasos.find((p) => p.bloque === "DOCKER")?.texto).toContain("no hay reparación");
  });

  it("menciona la revisión humana solo si la ejecución la tiene", () => {
    expect(pasosExplicacion(modelo, true).find((p) => p.bloque === "PIM")?.texto).toContain("revisión humana");
    expect(pasosExplicacion(modelo, false).find((p) => p.bloque === "PIM")?.texto).not.toContain("revisión humana");
  });
});
