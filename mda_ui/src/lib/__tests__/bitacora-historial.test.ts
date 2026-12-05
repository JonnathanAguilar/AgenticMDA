import { describe, expect, it } from "vitest";

import type { EjecucionResumen } from "../api";
import { agruparBitacora, esProblema, filtrarBitacora } from "../bitacora";
import type { Capa, EventoPipeline } from "../eventos";
import { filtrarEjecuciones, hayEnCurso } from "../historial";

let n = 0;
function ev(type: string, layer: Capa | null, detail: Record<string, unknown> = {}): EventoPipeline {
  n += 1;
  return { id: String(n), type, layer, attempt: 1, timestamp: "2026-10-02T10:00:00Z", detail };
}

describe("bitácora", () => {
  it("agrupa eventos consecutivos de la misma capa, respetando el orden", () => {
    const eventos = [
      ev("ejecucion_iniciada", null),
      ev("capa_iniciada", "CIM"),
      ev("capa_completada", "CIM"),
      ev("capa_iniciada", "PIM"),
      ev("intento_reparacion", "CIM", { origen: "revision_humana" }),
    ];
    expect(agruparBitacora(eventos).map((g) => [g.capa, g.eventos.length])).toEqual([
      [null, 1],
      ["CIM", 2],
      ["PIM", 1],
      ["CIM", 1],
    ]);
  });

  it("distingue lo que pide atención de lo rutinario", () => {
    expect(esProblema(ev("validacion_fallida", "PIM"))).toBe(true);
    expect(esProblema(ev("intento_reparacion", "PIM"))).toBe(true);
    // Regenerar a pedido del revisor no es un problema: es una decisión.
    expect(esProblema(ev("intento_reparacion", "PIM", { origen: "revision_humana" }))).toBe(false);
    expect(esProblema(ev("etapa_macro_qa", "DOCKER", { exito: true }))).toBe(false);
    expect(esProblema(ev("etapa_macro_qa", "DOCKER", { exito: false }))).toBe(true);
    expect(esProblema(ev("capa_completada", "PIM"))).toBe(false);
  });

  it("filtra por capa y por problemas", () => {
    const eventos = [ev("capa_iniciada", "CIM"), ev("validacion_fallida", "CIM"), ev("validacion_fallida", "PIM")];
    expect(filtrarBitacora(eventos, { capa: "CIM", soloProblemas: false })).toHaveLength(2);
    expect(filtrarBitacora(eventos, { capa: null, soloProblemas: true })).toHaveLength(2);
    expect(filtrarBitacora(eventos, { capa: "CIM", soloProblemas: true })).toHaveLength(1);
  });
});

function ejecucion(parcial: Partial<EjecucionResumen>): EjecucionResumen {
  return {
    run_id: "run",
    status: "completado",
    editado: false,
    modo_revision: "humana",
    tokens_totales: 0,
    ...parcial,
  } as EjecucionResumen;
}

describe("historial", () => {
  const lista = [
    ejecucion({ run_id: "a", status: "completado", caso: "tienda" }),
    ejecucion({ run_id: "b", status: "esperando_revision", caso: "tienda" }),
    ejecucion({ run_id: "c", status: "fallido", caso_base: "consultorio", editado: true }),
  ];

  it("filtra por caso (también el base de un texto editado) y por grupo de estados", () => {
    expect(filtrarEjecuciones(lista, { caso: "tienda", estado: "todos" }).map((e) => e.run_id)).toEqual(["a", "b"]);
    expect(filtrarEjecuciones(lista, { caso: "consultorio", estado: "todos" }).map((e) => e.run_id)).toEqual(["c"]);
    expect(filtrarEjecuciones(lista, { caso: null, estado: "en_curso" }).map((e) => e.run_id)).toEqual(["b"]);
    expect(filtrarEjecuciones(lista, { caso: null, estado: "con_problemas" }).map((e) => e.run_id)).toEqual(["c"]);
  });

  it("solo vale la pena refrescar si alguna sigue en marcha", () => {
    expect(hayEnCurso(lista)).toBe(true);
    expect(hayEnCurso([lista[0], lista[2]])).toBe(false);
    expect(hayEnCurso(undefined)).toBe(false);
  });
});
