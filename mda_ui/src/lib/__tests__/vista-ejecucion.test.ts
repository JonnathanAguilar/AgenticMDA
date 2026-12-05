import { describe, expect, it } from "vitest";

import { estadoInicial, type EstadoEjecucion, type EventoPipeline } from "../eventos";
import { cifras, conHeredadas, esVista, formatearDuracion, vistaQueSigue } from "../vista-ejecucion";

function con(cambios: (e: EstadoEjecucion) => void): EstadoEjecucion {
  const estado = estadoInicial();
  cambios(estado);
  return estado;
}

function evento(timestamp: string): EventoPipeline {
  return { id: timestamp, type: "capa_iniciada", layer: null, attempt: null, timestamp, detail: {} };
}

describe("vista que sigue a la ejecución", () => {
  it("sin nada empezado, muestra la bitácora", () => {
    expect(vistaQueSigue(estadoInicial())).toBe("bitacora");
  });

  it("muestra la capa que trabaja, también mientras repara", () => {
    const e = con((e) => {
      e.capas.REQUISITOS.estado = "aprobada";
      e.capas.CIM.estado = "rechazada";
    });
    expect(vistaQueSigue(e)).toBe("CIM");
  });

  it("la revisión pendiente manda sobre todo lo demás", () => {
    const e = con((e) => {
      e.capas.PIM.estado = "en_revision";
      e.capas.ARQ.estado = "generando";
      e.revision = { capa: "PIM", intento: 1, regeneraciones: 0, errores: null };
    });
    expect(vistaQueSigue(e)).toBe("PIM");
  });

  it("terminada, muestra la última capa aprobada", () => {
    const e = con((e) => {
      for (const c of ["REQUISITOS", "CIM", "PIM", "ARQ", "PSM", "PATRONES", "CODE", "DOCKER"] as const)
        e.capas[c].estado = "aprobada";
    });
    expect(vistaQueSigue(e)).toBe("DOCKER");
  });

  it("valida lo que llega en la URL", () => {
    expect(esVista("PIM")).toBe(true);
    expect(esVista("trazabilidad")).toBe(true);
    // El grafo ya no es una vista: siempre está arriba; un enlace viejo sigue a la ejecución.
    expect(esVista("grafo")).toBe(false);
    expect(esVista("pim")).toBe(false);
    expect(esVista(null)).toBe(false);
  });
});

describe("cifras de la ejecución", () => {
  it("suma tokens y reparaciones, y mide la duración entre el primer y el último evento", () => {
    const e = con((e) => {
      e.capas.CIM = { estado: "aprobada", intentos: 3, tokens: 1000, segundos: 10 };
      e.capas.PIM = { estado: "aprobada", intentos: 1, tokens: 500, segundos: 5 };
    });
    const resultado = cifras(e.capas, [evento("2026-10-02T10:00:00Z"), evento("2026-10-02T10:03:12Z")]);
    expect(resultado).toEqual({ aprobadas: 2, total: 8, tokens: 1500, reparaciones: 2, segundos: 192 });
  });

  it("sin eventos no inventa una duración", () => {
    expect(cifras(estadoInicial().capas, []).segundos).toBeNull();
  });

  it("desde el PIM de otra, las capas copiadas se ven heredadas y cuentan como aprobadas", () => {
    const e = con((e) => {
      e.capas.PSM = { estado: "aprobada", intentos: 1, tokens: 0, segundos: 1 };
    });
    const conArtefacto = ["REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "PSM"];
    const vista = conHeredadas(e, conArtefacto, "PSM");
    expect(["REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES"].map((c) => vista.capas[c as "PIM"].estado)).toEqual(
      Array(5).fill("heredada"),
    );
    expect(vista.capas.PSM.estado).toBe("aprobada");
    expect(cifras(vista.capas, []).aprobadas).toBe(6);
    // Sin `desde`, o desde el principio, no cambia nada.
    expect(conHeredadas(e, conArtefacto, null)).toBe(e);
    expect(conHeredadas(e, conArtefacto, "REQUISITOS")).toBe(e);
  });

  it("formatea duraciones legibles", () => {
    expect(formatearDuracion(45)).toBe("45 s");
    expect(formatearDuracion(192)).toBe("3 min 12 s");
    expect(formatearDuracion(3840)).toBe("1 h 04 min");
    expect(formatearDuracion(null)).toBe("—");
  });
});
