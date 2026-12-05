import { describe, expect, it } from "vitest";

import type { ArtefactoCodigo, InformeDocker, SondaInforme } from "../artefactos";
import { diagnosticarFallos } from "../fallos";

function sonda(extra: Partial<SondaInforme>): SondaInforme {
  return {
    metodo: "POST",
    ruta: "/sales",
    ruta_invocada: "/sales",
    origen_pim: "OP-01",
    codigo_esperado: 201,
    codigo_obtenido: 201,
    clasificacion: "conforme",
    segundos: 0.1,
    extracto: "",
    atribucion: null,
    archivo_del_fallo: null,
    excepcion: null,
    ...extra,
  };
}

function informe(extra: Partial<InformeDocker>): InformeDocker {
  return {
    veredicto: "evaluado",
    nivel_alcanzado: 3,
    motivo: "",
    proyecto_compose: "p",
    etapas: [],
    sondas: [],
    metricas: {} as InformeDocker["metricas"],
    atribucion_arranque: null,
    archivo_del_fallo_arranque: null,
    excepcion_arranque: null,
    segundos_totales: 1,
    ...extra,
  };
}

const codigo: ArtefactoCodigo = {
  pila: "fastapi_postgresql",
  estilo_arquitectonico: "por_capas",
  archivos: [],
  cuerpos: [
    { operacion: "OP-01", nombre: "register_sale", origen: "llm", motivo: "calculo" },
    { operacion: "OP-02", nombre: "get_invoice", origen: "ocl", motivo: null },
    { operacion: "OP-03", nombre: "list_products", origen: "plantilla", motivo: null },
  ],
};

describe("diagnosticarFallos", () => {
  it("un informe sin fallos no tiene nada que corregir", () => {
    expect(diagnosticarFallos(informe({ sondas: [sonda({})] }), codigo)).toEqual([]);
  });

  it("un 500 en un cuerpo del modelo se corrige en CODE", () => {
    const [f] = diagnosticarFallos(
      informe({
        sondas: [sonda({ clasificacion: "error_5xx", codigo_obtenido: 500, atribucion: "modelo",
          archivo_del_fallo: "app/services/register_sale.py", excepcion: "NameError: invoice" })],
      }),
      codigo,
    );
    expect(f.origen).toBe("cuerpo_llm");
    expect(f.capa).toBe("CODE");
    expect(f.nombreOperacion).toBe("register_sale");
    expect(f.mensaje).toContain("NameError: invoice");
    expect(f.sugerencia).toContain("OP-01");
  });

  it("un cuerpo derivado que incumple su postcondición apunta al contrato del PIM", () => {
    const [f] = diagnosticarFallos(
      informe({
        sondas: [sonda({ origen_pim: "OP-02", postcondiciones: [
          { indice: 0, texto: "El total es la suma", ocl: "x", cumple: false, detalle: null },
        ] })],
      }),
      codigo,
    );
    expect(f.origen).toBe("contrato_pim");
    expect(f.capa).toBe("PIM");
    expect(f.mensaje).toContain("El total es la suma");
    expect(f.titulo).toBe("Respondió bien, pero no deja los datos como dice el PIM");
  });

  it("un rechazo que el PIM no declara pide agregar la regla", () => {
    const [f] = diagnosticarFallos(
      informe({ sondas: [sonda({ clasificacion: "rechazo_no_trazable", codigo_obtenido: 422, extracto: "ck_customers" })] }),
      codigo,
    );
    expect(f.origen).toBe("regla_sin_traza");
    expect(f.capa).toBe("PIM");
  });

  it("un fallo de plantilla no lo corrige el usuario y va al final", () => {
    const fallos = diagnosticarFallos(
      informe({
        sondas: [
          sonda({ origen_pim: "OP-03", clasificacion: "error_5xx", atribucion: "plantilla" }),
          sonda({ clasificacion: "error_5xx", atribucion: "modelo" }),
        ],
      }),
      codigo,
    );
    expect(fallos.map((f) => f.origen)).toEqual(["cuerpo_llm", "plantilla"]);
    expect(fallos[1].capa).toBeNull();
  });

  it("sin el código no inventa el origen", () => {
    const [f] = diagnosticarFallos(informe({ sondas: [sonda({ origen_pim: "OP-09", clasificacion: "sin_respuesta" })] }), null);
    expect(f.origen).toBe("desconocido");
    expect(f.capa).toBeNull();
  });

  it("un criterio que no se cumple se atribuye al paso que falló", () => {
    const [f] = diagnosticarFallos(
      informe({
        aceptacion: {
          criterios: [{
            historia: "HU-01", criterio: 2, texto: "Si no hay existencia, se rechaza", estado: "no_cumple",
            dado: null, cuando: null, entonces: null, motivo: "se aceptó la venta",
            pasos: [
              { operacion: "OP-03", metodo: "GET", ruta: "/products", codigo: 200, correcto: true, detalle: null },
              { operacion: "OP-01", metodo: "POST", ruta: "/sales", codigo: 201, correcto: false, detalle: null },
            ],
          }],
          cumplidos: 0, no_cumplidos: 1, no_verificables: 0, no_ejecutados: 0, tasa_cumplimiento: 0, error: null,
        },
      }),
      codigo,
    );
    expect(f.tipo).toBe("criterio");
    expect(f.operacion).toBe("OP-01");
    expect(f.origen).toBe("cuerpo_llm");
    expect(f.mensaje).toContain("se aceptó la venta");
  });

  it("un arranque fallido en una plantilla se informa sin capa", () => {
    const [f] = diagnosticarFallos(
      informe({ atribucion_arranque: "plantilla", archivo_del_fallo_arranque: "app/main.py", excepcion_arranque: "ImportError" }),
      codigo,
    );
    expect(f.tipo).toBe("arranque");
    expect(f.origen).toBe("plantilla");
    expect(f.mensaje).toBe("app/main.py: ImportError");
  });

  it("un criterio con la cuenta mal hecha apunta al oráculo y no al PIM (OE4, F11)", () => {
    const criterio = {
      historia: "HU-12", criterio: 3, texto: "Un solo total", estado: "no_cumple" as const,
      causa: "criterio_inconsistente" as const, dado: null, cuando: null, entonces: "5.60 (0.40 + 0.70 + 5.00)",
      motivo: "esperado 5.6, obtenido 6.10",
      pasos: [{ operacion: "OP-02", metodo: "GET", ruta: "/x", codigo: 200, correcto: false, detalle: null }],
    };
    const [f] = diagnosticarFallos(
      informe({ aceptacion: { criterios: [criterio], cumplidos: 0, no_cumplidos: 1, no_verificables: 0,
        no_ejecutados: 0, tasa_cumplimiento: 0, error: null } }),
      codigo,
    );
    expect(f.origen).toBe("oraculo");
    expect(f.capa).toBeNull();
  });

  it("una sonda negativa aceptada apunta a la regla que falta en el PIM (OE4)", () => {
    const [f] = diagnosticarFallos(
      informe({ negativas: [{ familia: "tope_acumulado", origen_pim: "OP-03", metodo: "POST", ruta: "/sale-returns",
        mutacion: "repetir", codigo_obtenido: 201, conforme: false, detalle: "se aceptaron 12" }] }),
      codigo,
    );
    expect(f.tipo).toBe("negativa");
    expect(f.origen).toBe("regla_sin_cumplir");
    expect(f.capa).toBe("PIM");
  });
});
