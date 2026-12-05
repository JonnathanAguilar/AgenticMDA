import { describe, expect, it } from "vitest";

import { estaEditado, PATRON_NOMBRE, sugerirNombre } from "../corpus";

describe("estaEditado", () => {
  it("no marca como editado el mismo texto con otros saltos de línea o blancos", () => {
    expect(estaEditado("uno\ndos", "  uno\r\ndos\n")).toBe(false);
  });

  it("marca como editado un cambio real", () => {
    expect(estaEditado("uno\ndos", "uno\ndos y tres")).toBe(true);
  });

  it("sin texto cargado del corpus nunca hay edición", () => {
    expect(estaEditado(null, "texto libre")).toBe(false);
  });
});

describe("sugerirNombre", () => {
  it("produce una clave válida sin tildes ni espacios", () => {
    const nombre = sugerirNombre("Reservas de un consultorio odontológico");
    expect(nombre).toBe("reservas_de_un_consultorio_odontologico");
    expect(PATRON_NOMBRE.test(nombre)).toBe(true);
  });

  it("recorta a 64 caracteres y limpia los extremos", () => {
    expect(sugerirNombre("  ¡Hola!  ")).toBe("hola");
    expect(sugerirNombre("a".repeat(80))).toHaveLength(64);
  });
});
