import { describe, expect, it } from "vitest";

import {
  accionPendiente,
  estaAplicada,
  mensajeDeRespuestas,
  preguntasDeSeguimiento,
  puedeLanzarDesdeCim,
  preguntasPendientes,
  puedeLanzarDesdePim,
  tieneChat,
  tipoDeMensaje,
  tramosPorCapa,
  ultimaPropuestaValida,
  type MensajeChat,
} from "../chat";

const usuario: MensajeChat = { rol: "usuario", texto: "Agrega X" };
const respuesta: MensajeChat = { rol: "agente", texto: "¿Qué es X?", propuesta: null };
const valida = (n: number): MensajeChat => ({ rol: "agente", texto: "Listo", propuesta: { n }, valida: true });
const invalida: MensajeChat = { rol: "agente", texto: "No pude", propuesta: { n: 9 }, valida: false, errores: "duplicados" };
const sistema: MensajeChat = { rol: "sistema", texto: "Aprobaste CIM.", capa: "CIM", decision: "aprobar" };

describe("chat único", () => {
  it("existe en todas las capas que se revisan, no en la Macro-QA", () => {
    for (const capa of ["REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "PSM", "CODE"] as const) {
      expect(tieneChat(capa)).toBe(true);
    }
    expect(tieneChat("DOCKER")).toBe(false);
  });

  it("la propuesta vigente es la última válida, aunque después haya una inválida", () => {
    expect(ultimaPropuestaValida([usuario, valida(1), usuario, valida(2), usuario, invalida])).toEqual({ n: 2 });
    expect(ultimaPropuestaValida([usuario, respuesta, invalida])).toBeNull();
  });

  it("distingue respuestas, propuestas, propuestas que no pasan el Micro-QA y avisos del sistema", () => {
    expect(tipoDeMensaje(usuario)).toBe("usuario");
    expect(tipoDeMensaje(respuesta)).toBe("respuesta");
    expect(tipoDeMensaje(valida(1))).toBe("propuesta");
    expect(tipoDeMensaje(invalida)).toBe("propuesta_invalida");
    expect(tipoDeMensaje(sistema)).toBe("sistema");
  });

  it("una propuesta está aplicada si coincide con el borrador", () => {
    expect(estaAplicada({ a: 1 }, { a: 1 })).toBe(true);
    expect(estaAplicada({ a: 1 }, { a: 2 })).toBe(false);
    expect(estaAplicada({ a: 1 }, null)).toBe(false);
  });

  it("agrupa el hilo en tramos por capa, conservando el índice de cada mensaje", () => {
    const tramos = tramosPorCapa([
      { ...usuario, capa: "REQUISITOS" },
      { ...respuesta, capa: "REQUISITOS" },
      { ...sistema, capa: "REQUISITOS" },
      { ...usuario, capa: "CIM" },
    ]);
    expect(tramos.map((t) => [t.capa, t.mensajes.map((m) => m.indice)])).toEqual([
      ["REQUISITOS", [0, 1, 2]],
      ["CIM", [3]],
    ]);
  });

  it("una acción queda pendiente hasta que una decisión de su capa la resuelve", () => {
    const aprobar: MensajeChat = { rol: "agente", texto: "¿La apruebo?", capa: "PIM", accion: { tipo: "aprobar" } };
    expect(accionPendiente([aprobar], 0, "PIM")).toBe(true);
    // Otra capa en revisión: ya no se puede confirmar.
    expect(accionPendiente([aprobar], 0, "PSM")).toBe(false);
    // Ya se decidió.
    expect(accionPendiente([aprobar, { rol: "sistema", texto: "Aprobaste PIM.", capa: "PIM" }], 0, "PIM")).toBe(false);
    // Una acción más nueva la reemplaza.
    expect(accionPendiente([aprobar, { ...aprobar }], 0, "PIM")).toBe(false);
    expect(accionPendiente([respuesta], 0, "PIM")).toBe(false);
  });

  it("se lanza desde el CIM solo si ya está aprobado", () => {
    expect(puedeLanzarDesdeCim(["REQUISITOS", "CIM", "PIM"], null)).toBe(true);
    expect(puedeLanzarDesdeCim(["REQUISITOS", "CIM"], "PIM")).toBe(true);
    expect(puedeLanzarDesdeCim(["REQUISITOS", "CIM"], "CIM")).toBe(false);
    expect(puedeLanzarDesdeCim(["REQUISITOS"], null)).toBe(false);
    expect(puedeLanzarDesdeCim(undefined, null)).toBe(false);
  });

  it("se lanza desde el PIM solo si ya está aprobado", () => {
    expect(puedeLanzarDesdePim(["REQUISITOS", "CIM", "PIM"], null)).toBe(true);
    expect(puedeLanzarDesdePim(["REQUISITOS", "CIM", "PIM"], "PSM")).toBe(true);
    expect(puedeLanzarDesdePim(["REQUISITOS", "CIM", "PIM"], "PIM")).toBe(false);
    expect(puedeLanzarDesdePim(["REQUISITOS", "CIM"], null)).toBe(false);
  });
});

describe("dudas del agente en el chat", () => {
  it("solo las que siguen sin respuesta", () => {
    const lista = {
      preguntas: [
        { identificador: "PA-01", pregunta: "¿Quién anula?", respuesta: "El dueño" },
        { identificador: "PA-02", pregunta: "¿Hay descuentos?", respuesta: null },
        { identificador: "PA-03", pregunta: "¿Cuántas cajas?", respuesta: "  " },
      ],
    };
    expect(preguntasPendientes(lista).map((p) => p.identificador)).toEqual(["PA-02", "PA-03"]);
    expect(preguntasPendientes(null)).toEqual([]);
  });

  it("trae las opciones que sugirió el agente, sin las vacías", () => {
    const [duda] = preguntasPendientes({
      preguntas: [
        {
          identificador: "PA-01",
          tema: "reglas",
          pregunta: "¿Se permite saldo negativo?",
          motivo: "Cambia la salida",
          opciones_sugeridas: ["Sí", " ", "No"],
          afecta: ["RF-03"],
          respuesta: null,
        },
      ],
    });
    expect(duda).toEqual({
      identificador: "PA-01",
      pregunta: "¿Se permite saldo negativo?",
      motivo: "Cambia la salida",
      tema: "reglas",
      opciones: ["Sí", "No"],
      afecta: ["RF-03"],
    });
  });

  it("las preguntas de seguimiento no repiten las dudas del cuestionario", () => {
    const pendientes = preguntasPendientes({ preguntas: [{ identificador: "PA-03", pregunta: "¿Cajas?", respuesta: null }] });
    expect(
      preguntasDeSeguimiento(["PA-03: ¿cuántas cajas?", "¿El descuento es por cliente?", " PA-01: ¿ya resuelta?"], pendientes),
    ).toEqual(["¿El descuento es por cliente?", " PA-01: ¿ya resuelta?"]);
    expect(preguntasDeSeguimiento(undefined, pendientes)).toEqual([]);
  });

  it("las respuestas del cuestionario van en un solo mensaje, en el orden de las dudas", () => {
    const dudas = preguntasPendientes({
      preguntas: [
        { identificador: "PA-01", pregunta: "¿Saldo negativo?", respuesta: null },
        { identificador: "PA-02", pregunta: "¿Descuentos?", respuesta: null },
        { identificador: "PA-03", pregunta: "¿Cajas?", respuesta: null },
      ],
    });
    expect(mensajeDeRespuestas(dudas, {})).toBe("");
    expect(mensajeDeRespuestas(dudas, { "PA-02": " No " })).toBe("Respuesta a PA-02 («¿Descuentos?»): No");
    expect(mensajeDeRespuestas(dudas, { "PA-03": "Una", "PA-01": "No", "PA-02": "  " })).toBe(
      "Respuestas a las dudas:\n- PA-01 («¿Saldo negativo?»): No\n- PA-03 («¿Cajas?»): Una",
    );
  });
});
