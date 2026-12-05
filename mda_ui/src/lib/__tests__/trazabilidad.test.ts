import { describe, expect, it } from "vitest";

import type { CriterioAceptacion, InformeDocker, SondaInforme } from "../artefactos";
import type { Cim } from "../cim";
import type { Pim, Psm } from "../modelo-visual";
import {
  claveDeCriterio,
  condicion,
  conteoPorEstado,
  estadoDeSonda,
  indexar,
  operacionesComprobadas,
  peorEstado,
} from "../trazabilidad";

const historia = (identificador: string) => ({
  identificador,
  actor: "owner",
  necesidad: `necesidad ${identificador}`,
  beneficio: "",
  criterios_aceptacion: [],
});

const cim = {
  historias_usuario: [historia("HU-01"), historia("HU-02"), historia("HU-03")],
  requisitos_funcionales: [
    { identificador: "RF-01", enunciado: "Registrar productos", historias: ["HU-01"] },
    { identificador: "RF-02", enunciado: "Vender", historias: ["HU-02"] },
    { identificador: "RF-03", enunciado: "Reportar", historias: ["HU-03"] },
    { identificador: "RF-04", enunciado: "Huérfano", historias: ["HU-99"] },
  ],
} as unknown as Cim;

const operacion = (identificador: string, origen: string, otras: string[] = []) => ({
  identificador,
  nombre: identificador.toLowerCase(),
  origen_cim: origen,
  otras_historias: otras,
  entidad_propietaria: "product",
  descripcion: "",
  entradas: [],
  salida: "product",
  salida_es_coleccion: false,
  precondiciones: [],
  postcondiciones: [],
});

const pim = {
  resumen: "",
  entidades: [
    {
      identificador: "product",
      descripcion: "",
      atributos: [],
      identificador_natural: [],
      invariantes: [{ origen_cim: "RN-01", texto: "Código único", ocl: "product.allInstances()->isUnique(p | p.code)" }],
    },
  ],
  relaciones: [],
  // OP-02 formaliza HU-02 y además HU-01 (otras_historias); HU-03 no tiene operación.
  operaciones: [operacion("OP-01", "HU-01"), operacion("OP-02", "HU-02", ["HU-01"])],
} as unknown as Pim;

const psm = {
  rutas: [
    { metodo: "POST", ruta: "/products", origen_pim: "OP-01", descripcion: "", esquema_entrada: [], esquema_salida: [], codigo_exito: 201 },
    { metodo: "POST", ruta: "/sales", origen_pim: "OP-02", descripcion: "", esquema_entrada: [], esquema_salida: [], codigo_exito: 201 },
  ],
} as unknown as Psm;

const sonda = (origen: string, clasificacion: SondaInforme["clasificacion"], traza: string | null = null) =>
  ({ origen_pim: origen, clasificacion, traza_regla: traza, metodo: "POST", ruta: "/x" }) as unknown as SondaInforme;

const criterio = (historia: string, operaciones: string[], estado: CriterioAceptacion["estado"] = "cumple") =>
  ({
    historia,
    criterio: 1,
    texto: `criterio ${historia}`,
    estado,
    pasos: operaciones.map((o) => ({ operacion: o, metodo: "POST", ruta: "/x", codigo: 201, correcto: true, detalle: null })),
  }) as unknown as CriterioAceptacion;

const docker = (sondas: SondaInforme[], criterios: CriterioAceptacion[] = []) =>
  ({ sondas, aceptacion: { criterios } }) as unknown as InformeDocker;

describe("trazabilidad de una ejecución", () => {
  it("sigue cada requisito hasta sus operaciones, rutas, cuerpo y sondas", () => {
    const indice = indexar({
      cim,
      pim,
      psm,
      code: { pila: "", estilo_arquitectonico: "", archivos: [], cuerpos: [{ operacion: "OP-01", nombre: "", origen: "ocl", motivo: null }] },
      docker: docker([sonda("OP-01", "conforme"), sonda("OP-02", "error_5xx")]),
    });
    const [rf1, rf2, rf3, rf4] = indice.requisitos;
    // HU-01 la formalizan OP-01 y OP-02 (por otras_historias).
    expect(rf1.operaciones.map((o) => o.operacion.identificador)).toEqual(["OP-01", "OP-02"]);
    expect(rf1.estado).toBe("falla");
    expect(rf2.estado).toBe("falla");
    expect(rf3.estado).toBe("incompleta"); // HU-03 sin operación
    expect(rf4.estado).toBe("incompleta");
    expect(rf4.historiasPerdidas).toEqual(["HU-99"]);
    const op1 = indice.operaciones.get("OP-01")!;
    expect(op1.rutas.map((r) => r.ruta)).toEqual(["/products"]);
    expect(op1.cuerpo).toBe("ocl");
    expect(op1.invariantes[0].origen_cim).toBe("RN-01");
    expect(indice.operaciones.get("OP-02")!.cuerpo).toBeNull();
    expect(conteoPorEstado(indice.requisitos)).toEqual({ conforme: 0, parcial: 0, falla: 2, sin_probar: 0, incompleta: 2 });
  });

  it("sin Macro-QA la cadena llega hasta el código y queda sin probar", () => {
    const indice = indexar({ cim, pim, psm, code: null, docker: null });
    expect(indice.requisitos[1].estado).toBe("sin_probar");
    expect(indice.hasta).toEqual({ pim: true, psm: true, code: false, docker: false });
  });

  it("un rechazo de regla verificado o una sonda sin dependencia dejan la cadena parcial, no rota", () => {
    expect(estadoDeSonda(sonda("OP-01", "rechazo_regla", "RN-01"))).toBe("parcial");
    expect(estadoDeSonda(sonda("OP-01", "rechazo_regla"))).toBe("falla");
    expect(estadoDeSonda(sonda("OP-01", "sin_dependencia"))).toBe("parcial");
    const indice = indexar({ cim, pim, psm, code: null, docker: docker([sonda("OP-02", "sin_dependencia")]) });
    expect(indice.requisitos[1].estado).toBe("parcial");
    // OP-01 no tiene sonda: sin probar.
    expect(indice.requisitos[0].estado).toBe("sin_probar");
  });

  it("un criterio congelado comprueba lo que recorre después de preparar, y vuelve a sus requisitos", () => {
    // CA-04: da de alta (OP-01, preparación) y luego vende (OP-02).
    const indice = indexar({
      cim,
      pim,
      psm,
      code: null,
      docker: docker([sonda("OP-01", "conforme"), sonda("OP-02", "conforme")], [criterio("CA-04", ["OP-01", "OP-02"], "no_cumple")]),
    });
    const [ca] = indice.criterios;
    expect(ca.clave).toBe("CA-04");
    expect(ca.operaciones.map((o) => o.operacion.identificador)).toEqual(["OP-01", "OP-02"]);
    // OP-02 la piden RF-02 y RF-01 (por otras_historias); el alta de preparación no cuenta.
    expect(ca.requisitos).toEqual(["RF-01", "RF-02"]);
    expect(indice.requisitos[1].comprobaciones).toHaveLength(1);
    expect(indice.criteriosDelDueno).toBe(true);
    expect(operacionesComprobadas(criterio("CA-01", ["OP-01"]))).toEqual(["OP-01"]);
    expect(operacionesComprobadas(criterio("CA-01", ["OP-01", "OP-02", "OP-01"]))).toEqual(["OP-02", "OP-01"]);
  });

  it("un criterio de una historia comprueba los requisitos que la citan, sin mirar sus pasos", () => {
    const indice = indexar({
      cim,
      pim,
      psm,
      code: null,
      docker: docker([], [criterio("HU-03", ["OP-01", "OP-02"])]),
    });
    expect(indice.criterios[0].requisitos).toEqual(["RF-03"]);
    expect(indice.requisitos[0].comprobaciones).toHaveLength(0);
    expect(indice.criteriosDelDueno).toBe(false);
  });

  it("utilidades", () => {
    expect(peorEstado(["conforme", "parcial", "sin_probar"])).toBe("sin_probar");
    expect(peorEstado([])).toBe("conforme");
    expect(condicion("texto suelto")).toEqual({ texto: "texto suelto", ocl: null });
    expect(claveDeCriterio(criterio("HU-02", []))).toBe("HU-02 · 1");
  });
});
