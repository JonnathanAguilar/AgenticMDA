import { describe, expect, it } from "vitest";

import { ErrorApi } from "../api";
import { analizarEdicion, erroresDeRevision } from "../revision";

const inicial = JSON.stringify({ dominio: "tienda", actores: [{ id: "a" }] }, null, 2);

describe("analizarEdicion", () => {
  it("sin tocar el texto no hay cambios", () => {
    expect(analizarEdicion(inicial, inicial)).toEqual({
      cambiado: false,
      objeto: { dominio: "tienda", actores: [{ id: "a" }] },
      error: null,
    });
  });

  it("reformatear el JSON no cuenta como cambio", () => {
    const compacto = JSON.stringify(JSON.parse(inicial));
    expect(analizarEdicion(inicial, compacto).cambiado).toBe(false);
  });

  it("un valor distinto es un cambio", () => {
    const editado = inicial.replace('"tienda"', '"farmacia"');
    const edicion = analizarEdicion(inicial, editado);
    expect(edicion.cambiado).toBe(true);
    expect(edicion.objeto?.dominio).toBe("farmacia");
  });

  it("un JSON roto se señala y no produce objeto", () => {
    const edicion = analizarEdicion(inicial, inicial.slice(0, -1));
    expect(edicion.objeto).toBeNull();
    expect(edicion.error).toMatch(/JSON inválido/);
    expect(edicion.cambiado).toBe(true);
  });

  it("un JSON que no es objeto se rechaza", () => {
    expect(analizarEdicion(inicial, "[1, 2]").error).toMatch(/objeto/);
  });
});

describe("erroresDeRevision", () => {
  it("recupera los errores del Micro-QA de un 422", () => {
    const error = new ErrorApi(
      422,
      JSON.stringify({ mensaje: "La edicion no supera el Micro-QA.", errores: "actor inexistente" }),
    );
    expect(erroresDeRevision(error)).toEqual({
      titulo: "La edicion no supera el Micro-QA.",
      detalle: "actor inexistente",
    });
  });

  it("un 422 con texto plano se muestra tal cual", () => {
    const error = new ErrorApi(422, "Regenerar exige un comentario.");
    expect(erroresDeRevision(error).detalle).toBe("Regenerar exige un comentario.");
  });

  it("otros errores conservan su mensaje", () => {
    expect(erroresDeRevision(new ErrorApi(409, "no espera")).detalle).toBe("no espera");
  });
});
