import { describe, expect, it } from "vitest";

import {
  agregar,
  aIdentificador,
  avisos,
  eliminar,
  esCim,
  lineas,
  reemplazar,
  siguienteId,
  type Cim,
} from "../cim";

function cim(): Cim {
  return {
    dominio: "tienda",
    resumen: "ventas",
    glosario: [
      { termino: "Factura", identificador: "invoice", definicion: "comprobante", sinonimos: [] },
    ],
    actores: [
      { identificador: "clerk", nombre: "Cajero", descripcion: "cobra", responsabilidades: [] },
    ],
    historias_usuario: [
      {
        identificador: "HU-01",
        actor: "clerk",
        necesidad: "registrar venta",
        beneficio: "no usar cuaderno",
        criterios_aceptacion: ["total con IVA"],
      },
    ],
    reglas_negocio: [
      {
        identificador: "RN-01",
        enunciado: "IVA 15%",
        tipo: "calculo",
        terminos_glosario: ["invoice"],
      },
    ],
    requisitos_no_funcionales: [],
  };
}

describe("edición inmutable", () => {
  it("reemplazar no muta el original y conserva los campos desconocidos", () => {
    const original = cim();
    const editado = reemplazar(original, "actores", 0, { ...original.actores[0], nombre: "Caja" });
    expect(editado.actores[0].nombre).toBe("Caja");
    expect(original.actores[0].nombre).toBe("Cajero");
    expect(editado.requisitos_no_funcionales).toEqual([]);
  });

  it("agregar y eliminar", () => {
    const con = agregar(cim(), "glosario", {
      termino: "Producto",
      identificador: "product",
      definicion: "artículo",
      sinonimos: [],
    });
    expect(con.glosario.map((t) => t.identificador)).toEqual(["invoice", "product"]);
    expect(eliminar(con, "glosario", 0).glosario.map((t) => t.identificador)).toEqual(["product"]);
  });
});

describe("siguienteId", () => {
  it("continúa la serie con dos cifras", () => {
    expect(siguienteId("HU", ["HU-01", "HU-09"])).toBe("HU-10");
    expect(siguienteId("RN", [])).toBe("RN-01");
  });

  it("no rellena huecos ni se confunde con otras series", () => {
    expect(siguienteId("HU", ["HU-01", "HU-03", "RN-07"])).toBe("HU-04");
  });
});

describe("utilidades de texto", () => {
  it("aIdentificador quita tildes y espacios", () => {
    expect(aIdentificador("Dueño de la tienda")).toBe("dueno_de_la_tienda");
    expect(aIdentificador("  IVA (15 %) ")).toBe("iva_15");
  });

  it("lineas descarta las vacías", () => {
    expect(lineas("a\n\n  b  \n")).toEqual(["a", "b"]);
  });

  it("esCim reconoce la forma del artefacto", () => {
    expect(esCim(cim())).toBe(true);
    expect(esCim({ entidades: [] })).toBe(false);
    expect(esCim(null)).toBe(false);
  });
});

describe("avisos", () => {
  it("un CIM coherente no tiene avisos", () => {
    expect(avisos(cim())).toEqual([]);
  });

  it("borrar un actor deja la historia sin actor", () => {
    const sinActor = { ...cim(), actores: [] };
    expect(avisos(sinActor)).toEqual([
      {
        lista: "historias_usuario",
        identificador: "HU-01",
        mensaje: "usa el actor «clerk», que no existe",
      },
    ]);
  });

  it("una regla que cita un término inexistente y un actor sin historias", () => {
    const datos = cim();
    datos.reglas_negocio[0].terminos_glosario = ["tax"];
    datos.actores.push({ identificador: "owner", nombre: "Dueño", descripcion: "x", responsabilidades: [] });
    expect(avisos(datos).map((a) => `${a.identificador}: ${a.mensaje}`)).toEqual([
      "RN-01: cita el término «tax», que no está en el glosario",
      "owner: ninguna historia de usuario lo usa",
    ]);
  });
});

describe("requisitos funcionales y no funcionales (ADR-025)", () => {
  function conRequisitos(): Cim {
    return {
      ...cim(),
      requisitos_funcionales: [
        { identificador: "RF-01", enunciado: "El sistema debe registrar ventas", historias: ["HU-01"] },
      ],
      requisitos_no_funcionales: [
        { identificador: "RNF-01", categoria: "seguridad", enunciado: "solo el dueño anula", criterio_medible: null },
      ],
    };
  }

  it("una historia sin requisito y un requisito con una historia inexistente se avisan", () => {
    const editado = reemplazar(conRequisitos(), "requisitos_funcionales", 0, {
      identificador: "RF-01",
      enunciado: "El sistema debe registrar ventas",
      historias: ["HU-09"],
    });
    const mensajes = avisos(editado).map((a) => `${a.identificador} ${a.mensaje}`);
    expect(mensajes).toContain("RF-01 cita la historia «HU-09», que no existe");
    expect(mensajes).toContain("HU-01 ningún requisito funcional la cubre");
  });

  it("un CIM anterior a la fase sin requisitos no genera avisos de cobertura", () => {
    const anterior = cim();
    delete anterior.requisitos_funcionales;
    expect(avisos(anterior).some((a) => a.mensaje.includes("requisito"))).toBe(false);
  });

  it("agregar un requisito a un CIM que no tenía la lista la crea", () => {
    const anterior = cim();
    delete anterior.requisitos_funcionales;
    const editado = agregar(anterior, "requisitos_funcionales", {
      identificador: siguienteId("RF", []),
      enunciado: "",
      historias: [],
    });
    expect(editado.requisitos_funcionales?.map((r) => r.identificador)).toEqual(["RF-01"]);
  });

  it("un requisito que ninguna historia realiza se avisa (ADR-027)", () => {
    const editado = reemplazar(conRequisitos(), "requisitos_funcionales", 0, {
      identificador: "RF-01",
      enunciado: "El sistema debe registrar ventas",
      criterios_aceptacion: ["La venta queda registrada"],
      historias: [],
    });
    const mensajes = avisos(editado).map((a) => `${a.identificador} ${a.mensaje}`);
    expect(mensajes).toContain("RF-01 ninguna historia lo realiza");
  });
});

describe("permisos por actor (C5)", () => {
  it("cada actor tiene sus historias y en las que figura como otro actor", async () => {
    const { permisosPorActor, avisos } = await import("../cim");
    const cim = {
      glosario: [],
      actores: [
        { identificador: "owner", nombre: "Dueño", descripcion: "", responsabilidades: [] },
        { identificador: "cashier", nombre: "Cajero", descripcion: "", responsabilidades: [] },
      ],
      historias_usuario: [
        { identificador: "HU-01", actor: "cashier", otros_actores: ["owner"], necesidad: "", beneficio: "", criterios_aceptacion: [] },
        { identificador: "HU-02", actor: "owner", necesidad: "", beneficio: "", criterios_aceptacion: [] },
      ],
      reglas_negocio: [],
    } as unknown as Parameters<typeof permisosPorActor>[0];
    expect(permisosPorActor(cim).map((p) => [p.actor.identificador, p.propias, p.tambien])).toEqual([
      ["owner", ["HU-02"], ["HU-01"]],
      ["cashier", ["HU-01"], []],
    ]);
    cim.historias_usuario[1].otros_actores = ["ghost"];
    expect(avisos(cim).some((a) => a.mensaje.includes("ghost"))).toBe(true);
  });
});
