import { describe, expect, it } from "vitest";

import { contarRespondidas, responder, type ConPreguntas } from "../aclaraciones";

function preguntas(): ConPreguntas {
  return {
    requisitos_funcionales: [],
    preguntas: [
      {
        identificador: "PA-01",
        tema: "calidad",
        pregunta: "¿Cuántas cajas cobran a la vez?",
        motivo: "Define el rendimiento",
        opciones_sugeridas: ["Una", "Dos"],
        respuesta: null,
      },
      {
        identificador: "PA-02",
        tema: "actores",
        pregunta: "¿Quién anula facturas?",
        motivo: "El texto no lo dice",
        opciones_sugeridas: [],
        respuesta: null,
      },
    ],
  };
}

describe("dudas del agente de requisitos", () => {
  it("responder no muta el original y una respuesta en blanco cuenta como omitida", () => {
    const original = preguntas();
    const respondidas = responder(responder(original, 0, "Dos"), 1, "   ");
    expect(original.preguntas[0].respuesta).toBeNull();
    expect(respondidas.preguntas[0].respuesta).toBe("Dos");
    expect(contarRespondidas(respondidas)).toBe(1);
  });

  it("responder conserva el resto del artefacto", () => {
    expect(responder(preguntas(), 0, "Una").requisitos_funcionales).toEqual([]);
  });

  it("omitir deja la respuesta en null", () => {
    expect(responder(responder(preguntas(), 0, "Una"), 0, null).preguntas[0].respuesta).toBeNull();
  });
});
