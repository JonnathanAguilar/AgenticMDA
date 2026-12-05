import { describe, expect, it } from "vitest";

import {
  describir,
  estadoInicial,
  MAXIMO_LINEAS_LOG,
  reducir,
  type EstadoEjecucion,
  type EventoPipeline,
} from "../eventos";

let contador = 0;

function evento(type: string, parcial: Partial<EventoPipeline> = {}): EventoPipeline {
  contador += 1;
  return {
    id: contador.toString(16).padStart(24, "0"),
    type,
    layer: null,
    attempt: null,
    timestamp: "2026-09-22T02:20:21+00:00",
    detail: {},
    ...parcial,
  };
}

function aplicar(...eventos: EventoPipeline[]): EstadoEjecucion {
  return eventos.reduce(reducir, estadoInicial());
}

describe("reducir", () => {
  it("sigue el ciclo de una capa: generando, validando, aprobada", () => {
    let estado = aplicar(evento("capa_iniciada", { layer: "CIM", attempt: 1 }));
    expect(estado.capas.CIM.estado).toBe("generando");
    expect(estado.nodoActivo).toBe("cim_agente");

    estado = reducir(
      estado,
      evento("generacion_terminada", {
        layer: "CIM",
        attempt: 1,
        detail: { tokens: { total: 150 }, segundos: 12.5 },
      }),
    );
    expect(estado.capas.CIM.estado).toBe("validando");
    expect(estado.capas.CIM.tokens).toBe(150);
    expect(estado.nodoActivo).toBe("cim_qa");

    estado = reducir(estado, evento("capa_completada", { layer: "CIM", attempt: 1 }));
    expect(estado.capas.CIM.estado).toBe("aprobada");
    expect(estado.nodoActivo).toBeNull();
  });

  it("acumula tokens y cuenta intentos a través de una reparación", () => {
    const estado = aplicar(
      evento("capa_iniciada", { layer: "PIM", attempt: 1 }),
      evento("generacion_terminada", { layer: "PIM", attempt: 1, detail: { tokens: { total: 100 } } }),
      evento("validacion_fallida", { layer: "PIM", attempt: 1, detail: { errores: "entidad inventada" } }),
      evento("intento_reparacion", { layer: "PIM", attempt: 2 }),
      evento("generacion_terminada", { layer: "PIM", attempt: 2, detail: { tokens: { total: 120 } } }),
      evento("capa_completada", { layer: "PIM", attempt: 2 }),
    );

    expect(estado.capas.PIM).toMatchObject({ estado: "aprobada", intentos: 2, tokens: 220 });
    expect(estado.capas.PIM.ultimoError).toBe("entidad inventada");
  });

  it("marca la capa rechazada hasta que llegue la reparación", () => {
    const estado = aplicar(
      evento("capa_iniciada", { layer: "PSM", attempt: 1 }),
      evento("validacion_fallida", { layer: "PSM", attempt: 1, detail: { errores: "x" } }),
    );
    expect(estado.capas.PSM.estado).toBe("rechazada");
  });

  it("ignora eventos ya aplicados, como tras una reconexión", () => {
    const inicio = evento("capa_iniciada", { layer: "CIM", attempt: 1 });
    const estado = aplicar(inicio, inicio);

    expect(estado.bitacora).toHaveLength(1);
  });

  it("separa los logs de Docker de la bitácora y los limita", () => {
    const lote = evento("log_macro_qa", {
      layer: "DOCKER",
      detail: { etapa: "construccion", lineas: Array.from({ length: 10 }, (_, i) => `l${i}`) },
    });
    const estado = aplicar(lote);

    expect(estado.bitacora).toHaveLength(0);
    expect(estado.logs).toHaveLength(10);
    expect(estado.logs[0]).toEqual({ etapa: "construccion", linea: "l0", intento: 1 });

    const enorme = evento("log_macro_qa", {
      detail: { etapa: "construccion", lineas: Array.from({ length: MAXIMO_LINEAS_LOG + 5 }, () => "x") },
    });
    expect(reducir(estado, enorme).logs).toHaveLength(MAXIMO_LINEAS_LOG);
  });

  it("registra las etapas de la Macro-QA", () => {
    const estado = aplicar(
      evento("capa_iniciada", { layer: "DOCKER", attempt: 1 }),
      evento("etapa_macro_qa", { layer: "DOCKER", detail: { nombre: "construccion", exito: true, segundos: 7.7 } }),
    );
    expect(estado.etapasDocker).toEqual([{ nombre: "construccion", exito: true, segundos: 7.7, intento: 1 }]);
    expect(estado.nodoActivo).toBe("docker_agente");
  });

  it("separa por intento las etapas y los logs de una nueva pasada de la Macro-QA", () => {
    const estado = aplicar(
      evento("etapa_macro_qa", { layer: "DOCKER", attempt: 1, detail: { nombre: "arranque", exito: true, segundos: 7 } }),
      evento("log_macro_qa", { layer: "DOCKER", attempt: 2, detail: { etapa: "arranque", lineas: ["ok"] } }),
      evento("etapa_macro_qa", { layer: "DOCKER", attempt: 2, detail: { nombre: "arranque", exito: true, segundos: 6 } }),
    );
    expect(estado.etapasDocker.map((e) => e.intento)).toEqual([1, 2]);
    expect(estado.logs).toEqual([{ etapa: "arranque", linea: "ok", intento: 2 }]);
  });

  it("cierra con el evento terminal y marca la capa abortada", () => {
    const estado = aplicar(
      evento("capa_iniciada", { layer: "PIM", attempt: 3 }),
      evento("ejecucion_fallida", { layer: "PIM", detail: { clasificacion: "agotado" } }),
    );
    expect(estado.terminal?.type).toBe("ejecucion_fallida");
    expect(estado.capas.PIM.estado).toBe("abortada");
    expect(estado.nodoActivo).toBe("abortar");
  });

  it("una cancelación no desmarca una capa ya aprobada", () => {
    const estado = aplicar(
      evento("capa_completada", { layer: "PIM", attempt: 1 }),
      evento("ejecucion_cancelada", { layer: "PIM" }),
    );
    expect(estado.capas.PIM.estado).toBe("aprobada");
    expect(estado.terminal?.type).toBe("ejecucion_cancelada");
  });
});

describe("describir", () => {
  it("resume el costo de una generación", () => {
    const texto = describir(
      evento("generacion_terminada", { layer: "CODE", detail: { tokens: { total: 9230 }, segundos: 14.3, archivos: 53 } }),
    );
    expect(texto).toBe("CODE: generación terminada en 14.3 s, 9230 tokens, 53 archivos");
  });

  it("incluye el veredicto de la Macro-QA al completar", () => {
    const texto = describir(
      evento("ejecucion_completada", { detail: { macro_qa: { veredicto: "evaluado", nivel: 3 } } }),
    );
    expect(texto).toContain("evaluado, nivel 3");
  });
});

describe("revisión humana", () => {
  it("una capa aprobada por el Micro-QA queda en revisión hasta la decisión", () => {
    let estado = aplicar(
      evento("capa_completada", { layer: "CIM", attempt: 1 }),
      evento("revision_solicitada", { layer: "CIM", attempt: 1, detail: { capa: "CIM", intento: 1 } }),
    );
    expect(estado.capas.CIM.estado).toBe("en_revision");
    expect(estado.revision).toEqual({ capa: "CIM", intento: 1, regeneraciones: 0, errores: null, reparacion: null });
    expect(estado.nodoActivo).toBe("cim_revision");

    estado = reducir(estado, evento("revision_resuelta", { layer: "CIM", detail: { decision: "aprobar" } }));
    expect(estado.capas.CIM.estado).toBe("aprobada");
    expect(estado.revision).toBeNull();
  });

  it("el CODE devuelto por la Macro-QA vuelve a revisión con la ronda (M4)", () => {
    const estado = aplicar(
      evento("revision_solicitada", {
        layer: "CODE",
        detail: {
          capa: "CODE",
          intento: 2,
          reparacion: { ronda: 1, rutas: 13, conformes: 10, operaciones: ["OP-04 register_purchase"] },
        },
      }),
    );
    expect(estado.revision?.reparacion).toEqual({
      ronda: 1,
      rutas: 13,
      conformes: 10,
      operaciones: ["OP-04 register_purchase"],
    });
  });

  it("una edición rechazada conserva la revisión con sus errores", () => {
    const estado = aplicar(
      evento("revision_solicitada", { layer: "PIM", detail: { capa: "PIM", intento: 2, errores: "entidad x" } }),
    );
    expect(estado.revision?.errores).toBe("entidad x");
    expect(describir(estado.bitacora[0])).toContain("no superó el Micro-QA");
  });

  it("aprobar o regenerar no cambia la versión del artefacto; editar sí", () => {
    const base = aplicar(evento("capa_completada", { layer: "PSM", attempt: 1 }));
    expect(base.versionArtefacto.PSM).toBe(1);

    const editada = reducir(base, evento("revision_resuelta", { layer: "PSM", detail: { decision: "editar" } }));
    expect(editada.versionArtefacto.PSM).toBe(2);

    const regenerada = reducir(
      base,
      evento("revision_resuelta", { layer: "PSM", detail: { decision: "regenerar" } }),
    );
    expect(regenerada.versionArtefacto.PSM).toBe(1);
    expect(regenerada.capas.PSM.estado).toBe("aprobada");
  });

  it("la bitácora distingue una regeneración de una reparación", () => {
    const regeneracion = evento("intento_reparacion", {
      layer: "CIM",
      attempt: 2,
      detail: { origen: "revision_humana" },
    });
    expect(describir(regeneracion)).toBe("CIM: regenerando a pedido del revisor, intento 2");
    expect(describir(evento("intento_reparacion", { layer: "CIM", attempt: 2 }))).toBe(
      "CIM: reparación, intento 2",
    );
    expect(
      describir(
        evento("intento_reparacion", {
          layer: "CIM",
          attempt: 3,
          detail: { con_comentario_revisor: true },
        }),
      ),
    ).toBe("CIM: reparación que conserva los pedidos del revisor, intento 3");
  });

  it("describe la decisión con su comentario", () => {
    const texto = describir(
      evento("revision_resuelta", {
        layer: "CIM",
        detail: { decision: "editar", total_cambios: 3, comentario: "faltaba un actor" },
      }),
    );
    expect(texto).toBe("CIM: editada por el revisor (3 cambios): «faltaba un actor»");
  });

  it("cancelar durante la revisión la cierra", () => {
    const estado = aplicar(
      evento("revision_solicitada", { layer: "CIM", detail: { capa: "CIM", intento: 1 } }),
      evento("ejecucion_cancelada", { layer: "CIM" }),
    );
    expect(estado.revision).toBeNull();
    expect(estado.capas.CIM.estado).toBe("cancelada");
  });
});
