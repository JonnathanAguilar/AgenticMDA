import { describe, expect, it } from "vitest";

import {
  columnasDeCasos,
  escalera,
  fasesConTraza,
  filasRegresion,
  formatoTasa,
  intensidad,
  trazaDeFase,
  type CorridaRegresion,
  type FaseRegresion,
  type Resultados,
  type TrazaCorrida,
} from "../resultados";

const traza = (conformes: number, llm: number, cumplidos: number | null = null): TrazaCorrida => ({
  requisitos: 10,
  con_historia: 10,
  con_operacion: 10,
  con_ruta: 9,
  conformes,
  con_docker: true,
  cuerpos: { plantilla: 2, ocl: 5, llm },
  criterios: cumplidos === null ? null : { cumplidos, total: 12 },
});

const corrida = (parcial: Partial<CorridaRegresion>): CorridaRegresion => ({
  corrida: "c1",
  estado: "completed",
  nivel_docker: 4,
  rutas: 10,
  conformes: 9,
  tasa_real: 0.9,
  tasa_semantica: 0.8,
  aceptacion: 0.75,
  criterios: "9/12",
  criterios_congelados: true,
  costo_usd: 0.05,
  segundos: 200,
  inicio: "2026-10-18T10:00:00Z",
  trazabilidad: null,
  ...parcial,
});

const fase = (nombre: string, etapa: string, casos: [string, CorridaRegresion[]][]): FaseRegresion => ({
  fase: nombre,
  titulo: nombre,
  etapa,
  fecha: null,
  casos: casos.map(([caso, corridas]) => ({
    caso,
    nombre: caso.toUpperCase(),
    corridas,
    completas: corridas.length,
    tasa_real: corridas[0].tasa_real,
    tasa_semantica: corridas[0].tasa_semantica,
    aceptacion: corridas[0].aceptacion,
    nivel_docker: 4,
    costo_usd: 0.05,
  })),
});

const regresion = (fases: FaseRegresion[]): Resultados["regresion"] => ({
  etapas: { v1: "Casos v1", v2: "Casos v2" },
  linea_base: { fase: "C1", titulo: "Línea base", etapa: "v1", tasa_real: { simple: 1 } },
  fases,
});

describe("regresión por fase", () => {
  it("las columnas siguen el orden de la tesis, con los casos desconocidos al final", () => {
    const fases = [
      fase("M5", "v2", [["farmacia", [corrida({})]], ["zeta", [corrida({})]], ["simple", [corrida({})]]]),
      fase("C2", "v1", [["medio", [corrida({})]]]),
    ];
    expect(columnasDeCasos(fases).map((c) => c.caso)).toEqual(["simple", "medio", "farmacia", "zeta"]);
  });

  it("corta las filas cada vez que cambia la etapa del instrumento", () => {
    const filas = filasRegresion(
      regresion([
        fase("C2", "v1", [["simple", [corrida({})]]]),
        fase("C3", "v1", [["simple", [corrida({})]]]),
        fase("M5", "v2", [["simple", [corrida({})]]]),
      ]),
      "tasa_real",
    );
    expect(filas.map((f) => (f.tipo === "etapa" ? `[${f.etapa}]` : f.fase.fase))).toEqual(["[v1]", "C2", "C3", "[v2]", "M5"]);
  });

  it("la aceptación sin criterios congelados no se compara con la de los congelados", () => {
    const filas = filasRegresion(
      regresion([
        fase("C2", "v1", [["simple", [corrida({ criterios_congelados: false })]]]),
        fase("M5", "v2", [["simple", [corrida({}), corrida({ corrida: "c2", aceptacion: null })]]]),
      ]),
      "aceptacion",
    );
    const celdas = filas.flatMap((f) => (f.tipo === "fase" ? [f.celdas.simple] : []));
    expect(celdas.map((c) => c?.comparable)).toEqual([false, true]);
    // Las corridas sin medida no cuentan.
    expect(celdas[1]?.corridas).toEqual([0.75]);
    // Las tasas sí se comparan aunque no haya criterios congelados.
    const tasas = filasRegresion(regresion([fase("C2", "v1", [["simple", [corrida({ criterios_congelados: false })]]])]), "tasa_real");
    expect(tasas[1].tipo === "fase" && tasas[1].celdas.simple?.comparable).toBe(true);
  });

  it("formatea con coma y acota la intensidad del color", () => {
    expect(formatoTasa(0.8571)).toBe("0,86");
    expect(formatoTasa(null)).toBe("—");
    expect([intensidad(0), intensidad(1), intensidad(2)]).toEqual([8, 88, 88]);
  });
});

describe("escalera del OE3", () => {
  const oe3 = (escalado: Resultados["oe3"]["escalado"] = null): Resultados["oe3"] => ({
    umbrales: {
      version: 2,
      estado: "propuesto",
      fecha_propuesta: null,
      fecha_registro: null,
      modelos: ["gpt-6-luna", "gpt-6.1-sol", "claude-haiku-5-5", "deepseek-flash"],
      regla: null,
      casos: [],
      repeticiones: 3,
      repeticiones_reducidas: null,
      agentes: {},
      justificacion: {},
    },
    piloto: {
      caso: "facturacion_tienda",
      proposito: "",
      costo_medio_ensayo_usd: { PIM: { "gpt-6-luna": 0.03, "claude-haiku-5-5": 0.1, "deepseek-flash": 0.06 } },
    },
    escalado,
    celdas: null,
  });

  it("sin escalado ordena por el costo del piloto y deja al final los no piloteados, todos pendientes", () => {
    const peldanos = escalera("PIM", oe3());
    expect(peldanos.map((p) => p.modelo)).toEqual(["gpt-6-luna", "deepseek-flash", "claude-haiku-5-5", "gpt-6.1-sol"]);
    expect(peldanos.every((p) => p.estado === "pendiente")).toBe(true);
    expect(peldanos[3].costo).toBeNull();
  });

  it("con escalado sigue su orden y marca elegido, no cumple y sin evaluar", () => {
    const paso = (modelo: string, cumple: boolean) => ({
      modelo,
      cumple,
      motivo: cumple ? "cumple los umbrales" : "derivacion_sin_llm 0.5 < 0.6",
      no_aplican: [],
      exito_final: 1,
      metricas_v2: null,
      costo_total_usd: 1,
      costo_medio_ensayo_usd: 0.07,
    });
    const peldanos = escalera(
      "PIM",
      oe3({
        ordenes: { PIM: ["gpt-6-luna", "deepseek-flash", "claude-haiku-5-5", "gpt-6.1-sol"] },
        agentes: { PIM: { elegido: "deepseek-flash", conforme: true, ruta: [paso("gpt-6-luna", false), paso("deepseek-flash", true)] } },
      }),
    );
    expect(peldanos.map((p) => p.estado)).toEqual(["no_cumple", "elegido", "sin_evaluar", "sin_evaluar"]);
    // El costo medido en el escalado reemplaza al del piloto.
    expect(peldanos[1].costo).toBe(0.07);
  });

  it("si ninguno cumple, el propuesto queda marcado como no conforme", () => {
    const peldanos = escalera(
      "PIM",
      oe3({
        agentes: {
          PIM: {
            elegido: "gpt-6-luna",
            conforme: false,
            ruta: [{ modelo: "gpt-6-luna", cumple: false, motivo: "x", no_aplican: [], exito_final: 0.8, metricas_v2: null, costo_total_usd: null, costo_medio_ensayo_usd: null }],
          },
        },
      }),
    );
    expect(peldanos[0].estado).toBe("mejor_no_conforme");
  });
});

describe("trazabilidad agregada", () => {
  it("suma las corridas de cada caso y da el total de la fase", () => {
    const f = fase("M5", "v2", [
      ["farmacia", [corrida({ trazabilidad: traza(8, 4, 1) })]],
      ["simple", [corrida({ trazabilidad: traza(10, 1, 12) }), corrida({ corrida: "c2", trazabilidad: traza(9, 2) })]],
      ["medio", [corrida({ trazabilidad: null })]],
    ]);
    const { casos, total } = trazaDeFase(f);
    expect(casos.map((c) => [c.caso, c.corridas])).toEqual([["simple", 2], ["farmacia", 1]]);
    expect(casos[0].traza.conformes).toBe(19);
    expect(casos[0].traza.cuerpos.llm).toBe(3);
    expect(casos[0].traza.criterios).toEqual({ cumplidos: 12, total: 12 });
    expect(total?.requisitos).toBe(30);
    expect(total?.criterios).toEqual({ cumplidos: 13, total: 24 });
  });

  it("ofrece solo las fases con trazabilidad, de la más reciente a la más antigua", () => {
    const fases = [
      fase("C2", "v1", [["simple", [corrida({ trazabilidad: traza(1, 1) })]]]),
      fase("C3", "v1", [["simple", [corrida({})]]]),
      fase("M5", "v2", [["simple", [corrida({ trazabilidad: traza(1, 1) })]]]),
    ];
    expect(fasesConTraza(fases).map((f) => f.fase)).toEqual(["M5", "C2"]);
  });
});
