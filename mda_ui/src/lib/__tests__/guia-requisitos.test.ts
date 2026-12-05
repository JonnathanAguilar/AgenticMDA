import { describe, expect, it } from "vitest";

import { APARTADOS, EJEMPLO, apartadosVacios, esqueleto, limpiarGuia, usaLaGuia } from "../guia-requisitos";

describe("guía de requisitos", () => {
  it("el esqueleto trae un encabezado y una pista por apartado", () => {
    const texto = esqueleto();
    for (const a of APARTADOS) {
      expect(texto).toContain(`## ${a.titulo}`);
      expect(texto).toContain(`(${a.pista})`);
    }
    expect(usaLaGuia(texto)).toBe(true);
  });

  it("un texto libre no se toca", () => {
    const libre = "Tengo una tienda y quiero registrar ventas.\n(entre paréntesis)";
    expect(usaLaGuia(libre)).toBe(false);
    expect(limpiarGuia(libre)).toBe(libre);
    expect(apartadosVacios(libre)).toEqual([]);
  });

  it("quita las pistas sin tocar y los apartados vacíos", () => {
    const texto = esqueleto().replace(
      "(¿A qué se dedica? ¿Qué vende y a quién?)",
      "Una ferretería de barrio.",
    );
    const limpio = limpiarGuia(texto);
    expect(limpio).toBe("## Mi negocio\nUna ferretería de barrio.");
  });

  it("conserva lo que el usuario escribió aunque deje la pista", () => {
    const texto = esqueleto().replace("## Ventas\n", "## Ventas\nVendo al contado.\n");
    const limpio = limpiarGuia(texto);
    expect(limpio).toContain("## Ventas\nVendo al contado.");
    expect(limpio).not.toContain("¿Emite factura?");
  });

  it("avisa de los apartados esenciales vacíos", () => {
    const texto = esqueleto().replace("## Ventas\n", "## Ventas\nVendo al contado.\n");
    const vacios = apartadosVacios(texto);
    expect(vacios).toContain("Mi negocio");
    expect(vacios).toContain("Reglas del negocio");
    expect(vacios).not.toContain("Ventas");
    expect(vacios).not.toContain("Informes"); // no es esencial
  });

  it("el ejemplo está completo", () => {
    expect(usaLaGuia(EJEMPLO)).toBe(true);
    expect(apartadosVacios(EJEMPLO)).toEqual([]);
    expect(limpiarGuia(EJEMPLO)).toBe(EJEMPLO.trim());
  });
});
