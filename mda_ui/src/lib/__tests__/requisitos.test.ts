import { describe, expect, it } from "vitest";

import {
  agregarFuncional,
  agregarNoFuncional,
  avisosLista,
  eliminarDe,
  esListaRequisitos,
  negocioFueraDeAlcance,
  normalizar,
  reemplazarEn,
  type ListaRequisitos,
} from "../requisitos";

function lista(): ListaRequisitos {
  return {
    requisitos_funcionales: [
      {
        identificador: "RF-01",
        enunciado: "El sistema debe registrar las ventas",
        criterios_aceptacion: ["Al registrar una venta se emite su factura"],
      },
      {
        identificador: "RF-02",
        enunciado: "El sistema debe permitir anular facturas",
        criterios_aceptacion: ["Una factura anulada figura como anulada"],
      },
    ],
    requisitos_no_funcionales: [
      {
        identificador: "RNF-01",
        categoria: "seguridad",
        enunciado: "Solo el dueño puede anular facturas",
        criterio_medible: null,
      },
    ],
    preguntas: [],
  };
}

describe("lista de requisitos (ADR-027)", () => {
  it("se reconoce por sus dos listas de requisitos", () => {
    expect(esListaRequisitos(lista())).toBe(true);
    expect(esListaRequisitos({ glosario: [], actores: [] })).toBe(false);
  });

  it("una lista sin preguntas se normaliza con la lista vacía", () => {
    const sinPreguntas: Partial<ListaRequisitos> = lista();
    delete sinPreguntas.preguntas;
    expect(normalizar(sinPreguntas as ListaRequisitos).preguntas).toEqual([]);
  });

  it("agregar usa el siguiente identificador y no reutiliza los borrados", () => {
    const sinPrimero = eliminarDe(lista(), "requisitos_funcionales", 1);
    expect(agregarFuncional(sinPrimero).requisitos_funcionales.map((r) => r.identificador)).toEqual([
      "RF-01",
      "RF-02",
    ]);
    expect(agregarFuncional(lista()).requisitos_funcionales.at(-1)?.identificador).toBe("RF-03");
    expect(agregarNoFuncional(lista()).requisitos_no_funcionales.at(-1)?.identificador).toBe(
      "RNF-02",
    );
  });

  it("editar no muta el original", () => {
    const original = lista();
    const editada = reemplazarEn(original, "requisitos_funcionales", 0, {
      ...original.requisitos_funcionales[0],
      criterios_aceptacion: ["Otro criterio"],
    });
    expect(editada.requisitos_funcionales[0].criterios_aceptacion).toEqual(["Otro criterio"]);
    expect(original.requisitos_funcionales[0].criterios_aceptacion).toHaveLength(1);
  });

  it("una lista coherente no tiene avisos", () => {
    expect(avisosLista(lista())).toEqual([]);
  });

  it("avisa de un requisito nuevo sin criterios ni enunciado", () => {
    const mensajes = avisosLista(agregarFuncional(lista())).map(
      (a) => `${a.identificador} ${a.mensaje}`,
    );
    expect(mensajes).toEqual([
      "RF-03 el enunciado es demasiado corto",
      "RF-03 no tiene criterios de aceptación: no se podrá comprobar",
    ]);
  });

  it("avisa si se borran todos los no funcionales", () => {
    const sin = eliminarDe(lista(), "requisitos_no_funcionales", 0);
    expect(avisosLista(sin).map((a) => a.identificador)).toEqual(["RNF"]);
  });
});

describe("negocioFueraDeAlcance (M6a)", () => {
  const base = { requisitos_funcionales: [], requisitos_no_funcionales: [], preguntas: [] };

  it("devuelve el juicio solo si el negocio queda fuera", () => {
    const fuera = { en_alcance: false, actividad: "gimnasio", motivo: "No es gestion comercial." };
    expect(negocioFueraDeAlcance({ ...base, alcance_del_negocio: fuera })).toEqual(fuera);
    expect(negocioFueraDeAlcance({ ...base, alcance_del_negocio: { en_alcance: true, actividad: "ferreteria" } })).toBeNull();
  });

  it("una lista anterior a M6a o algo que no es una lista no avisa", () => {
    expect(negocioFueraDeAlcance(base)).toBeNull();
    expect(negocioFueraDeAlcance({ glosario: [] })).toBeNull();
  });
});
