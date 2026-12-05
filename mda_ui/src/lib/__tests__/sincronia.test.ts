import { describe, expect, it } from "vitest";

import { estaSincronizada, type Sincronia } from "../sincronia";

const base: Sincronia = {
  estadoResumen: "completado",
  resumenTerminal: true,
  terminalRecibido: false,
  eventosRecibidos: 0,
  conexion: "abierta",
};

describe("sincronía de la vista de una ejecución", () => {
  it("sin resumen no afirma nada, aunque lleguen eventos", () => {
    expect(estaSincronizada({ ...base, estadoResumen: undefined, eventosRecibidos: 5 })).toBe(false);
  });

  it("una terminada espera a que la bitácora llegue a su evento final", () => {
    expect(estaSincronizada({ ...base, eventosRecibidos: 12 })).toBe(false);
    expect(estaSincronizada({ ...base, eventosRecibidos: 30, terminalRecibido: true })).toBe(true);
  });

  it("si el servidor cierra el stream, no se espera más", () => {
    expect(estaSincronizada({ ...base, conexion: "cerrada" })).toBe(true);
  });

  it("una en vivo se muestra en cuanto llega el primer evento", () => {
    const enVivo = { ...base, estadoResumen: "corriendo", resumenTerminal: false };
    expect(estaSincronizada(enVivo)).toBe(false);
    expect(estaSincronizada({ ...enVivo, eventosRecibidos: 1 })).toBe(true);
  });
});
