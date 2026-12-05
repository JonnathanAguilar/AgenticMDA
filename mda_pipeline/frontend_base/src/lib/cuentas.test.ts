import { describe, expect, it } from "vitest";

import { CLAVE_MINIMA, pidePrimerIngreso, problemaDeClave, type EstadoAcceso } from "./cuentas";

const estado = (extra: Partial<EstadoAcceso> = {}): EstadoAcceso => ({
  demostracion: false,
  hay_cuentas: false,
  administrador: "owner",
  nombre_administrador: "Dueño",
  ...extra,
});

describe("problemaDeClave", () => {
  it("pide el largo mínimo", () => {
    expect(problemaDeClave("a".repeat(CLAVE_MINIMA - 1))).toMatch(/al menos 6/);
    expect(problemaDeClave("a".repeat(CLAVE_MINIMA))).toBeNull();
  });

  it("compara la confirmación solo si se da", () => {
    expect(problemaDeClave("secreta1", "secreta2")).toMatch(/no coinciden/);
    expect(problemaDeClave("secreta1", "secreta1")).toBeNull();
  });
});

describe("pidePrimerIngreso", () => {
  it("solo sin usuarios de prueba y sin ninguna cuenta", () => {
    expect(pidePrimerIngreso(estado())).toBe(true);
    expect(pidePrimerIngreso(estado({ hay_cuentas: true }))).toBe(false);
    expect(pidePrimerIngreso(estado({ demostracion: true }))).toBe(false);
  });

  it("sin respuesta del servidor muestra el ingreso normal", () => {
    expect(pidePrimerIngreso(null)).toBe(false);
  });
});
