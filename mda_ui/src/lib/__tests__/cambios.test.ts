import { describe, expect, it } from "vitest";

import { contarCambios, notaDePublicacion, notaDeVersion, resumirCambios } from "../cambios";

describe("contar cambios entre dos textos", () => {
  it("cuenta líneas añadidas y eliminadas alineando las comunes", () => {
    const antes = "uno\ndos\ntres\ncuatro";
    const despues = "uno\ntres\ntres bis\ncuatro\ncinco";
    expect(contarCambios(antes, despues)).toEqual({ anadidas: 2, eliminadas: 1 });
  });

  it("una línea modificada cuenta como una eliminada y una añadida", () => {
    expect(contarCambios("a\nb\nc", "a\nB\nc")).toEqual({ anadidas: 1, eliminadas: 1 });
  });

  it("ignora saltos de línea de Windows y blancos al final, como el hash del backend", () => {
    expect(contarCambios("a\r\nb  \n", "a\nb")).toEqual({ anadidas: 0, eliminadas: 0 });
  });

  it("desde un texto vacío, todo es añadido", () => {
    expect(contarCambios("", "a\nb")).toEqual({ anadidas: 2, eliminadas: 0 });
  });
});

describe("resumen y notas", () => {
  it("resume en castellano, con singular y plural", () => {
    expect(resumirCambios({ anadidas: 3, eliminadas: 1 })).toBe("3 líneas añadidas y 1 eliminada");
    expect(resumirCambios({ anadidas: 1, eliminadas: 0 })).toBe("1 línea añadida");
    expect(resumirCambios({ anadidas: 0, eliminadas: 2 })).toBe("2 líneas eliminadas");
    expect(resumirCambios({ anadidas: 0, eliminadas: 0 })).toBe("Sin cambios en el texto");
  });

  it("la nota del autor manda; sin ella, el resumen automático", () => {
    expect(notaDeVersion("Aclara el IVA", { anadidas: 1, eliminadas: 0 })).toBe("Aclara el IVA");
    expect(notaDeVersion("  ", { anadidas: 1, eliminadas: 0 })).toBe("1 línea añadida (resumen automático)");
  });

  it("antepone las piezas cambiadas al porqué, sin repetirlas", () => {
    expect(notaDePublicacion(["Rol", "Petición"], "endurece el formato")).toBe("Rol, Petición: endurece el formato");
    expect(notaDePublicacion(["Rol"], "Rol: ya escrito")).toBe("Rol: ya escrito");
    expect(notaDePublicacion([], "sin piezas")).toBe("sin piezas");
  });
});
