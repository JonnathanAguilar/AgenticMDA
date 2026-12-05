import { describe, expect, it } from "vitest";

import {
  actualizarClaveForanea,
  actualizarEntidad,
  actualizarRelacion,
  agregarRelacion,
  ajustarColumna,
  eliminarRelacion,
  nuevoAtributo,
  partirIdClave,
  renombresPorPosicion,
  retirarTactica,
  tiposDeMarca,
} from "../modelo-edicion";
import type { Columna, Pim, Psm } from "../modelo-visual";

function pim(): Pim {
  return {
    resumen: "",
    entidades: [
      {
        identificador: "product",
        descripcion: "Producto",
        identificador_natural: ["code"],
        atributos: [
          { nombre: "code", tipo_logico: "texto", obligatorio: true, descripcion: "c", valores_admitidos: [] },
          { nombre: "price", tipo_logico: "decimal", obligatorio: true, descripcion: "p", valores_admitidos: [] },
        ],
      },
      { identificador: "sale", descripcion: "Venta", identificador_natural: [], atributos: [] },
    ],
    relaciones: [
      {
        identificador: "REL-01",
        origen: "sale",
        destino: "product",
        cardinalidad: "muchos_a_muchos",
        obligatoria: true,
        descripcion: "x",
      },
    ],
    operaciones: [],
  };
}

function col(nombre: string, extra: Partial<Columna> = {}): Columna {
  return {
    nombre,
    tipo_sql: "INTEGER",
    longitud: null,
    precision: null,
    nulable: false,
    clave_primaria: false,
    valor_por_defecto: null,
    descripcion: "columna",
    ...extra,
  };
}

function psm(): Psm {
  return {
    pila: "fastapi_postgresql",
    estilo_arquitectonico: "por_capas",
    justificacion_pila: "",
    rutas: [],
    tablas: [
      {
        nombre: "products",
        origen_pim: "product",
        columnas: [
          col("id", { clave_primaria: true }),
          col("name", { tipo_sql: "VARCHAR", longitud: 255 }),
          col("status", { tipo_sql: "VARCHAR", longitud: 30 }),
          col("price", { tipo_sql: "NUMERIC", precision: "12,2" }),
          col("active", { tipo_sql: "BOOLEAN" }),
        ],
        claves_foraneas: [],
        restricciones: [
          { nombre: "ck_products_status_valores", tipo: "verificacion", expresion: "status IN ('a')", origen_cim: null },
        ],
      },
      {
        nombre: "sale_lines",
        origen_pim: "sale_line",
        columnas: [col("id", { clave_primaria: true }), col("product_id")],
        claves_foraneas: [
          { columna: "product_id", tabla_referenciada: "products", columna_referenciada: "id", al_borrar: "RESTRICT" },
        ],
        restricciones: [],
      },
    ],
  };
}

describe("renombresPorPosicion", () => {
  it("empareja el nombre que cambió en su misma posición", () => {
    expect([...renombresPorPosicion(["a", "b"], ["a", "c"])]).toEqual([["b", "c"]]);
  });
  it("sin la misma longitud no adivina", () => {
    expect(renombresPorPosicion(["a", "b"], ["c"]).size).toBe(0);
  });
  it("un intercambio de orden no es un renombre", () => {
    expect(renombresPorPosicion(["a", "b"], ["b", "a"]).size).toBe(0);
  });
});

describe("PIM", () => {
  it("renombrar un atributo actualiza el identificador natural", () => {
    const original = pim();
    const entidad = original.entidades[0];
    const nueva = { ...entidad, atributos: [{ ...entidad.atributos[0], nombre: "sku" }, entidad.atributos[1]] };
    const editado = actualizarEntidad(original, "product", nueva);
    expect(editado.entidades[0].identificador_natural).toEqual(["sku"]);
    expect(original.entidades[0].atributos[0].nombre).toBe("code");
  });

  it("borrar un atributo lo saca del identificador natural", () => {
    const entidad = pim().entidades[0];
    const editado = actualizarEntidad(pim(), "product", { ...entidad, atributos: [entidad.atributos[1]] });
    expect(editado.entidades[0].identificador_natural).toEqual([]);
  });

  it("nuevoAtributo no repite nombres", () => {
    const a = nuevoAtributo([]);
    expect(nuevoAtributo([a]).nombre).not.toBe(a.nombre);
  });

  it("agregar, actualizar y eliminar relaciones", () => {
    let datos = agregarRelacion(pim(), { origen: "product", destino: "sale" });
    expect(datos.relaciones.at(-1)).toMatchObject({ identificador: "REL-02", cardinalidad: "muchos_a_uno" });
    datos = actualizarRelacion(datos, "REL-02", { cardinalidad: "uno_a_uno", identificador: "X" });
    expect(datos.relaciones.at(-1)).toMatchObject({ identificador: "REL-02", cardinalidad: "uno_a_uno" });
    expect(eliminarRelacion(datos, "REL-01").relaciones.map((r) => r.identificador)).toEqual(["REL-02"]);
  });
});

describe("PSM (marcas, ADR-029)", () => {
  const productos = () => psm().tablas[0];
  const columna = (nombre: string) => productos().columnas.find((c) => c.nombre === nombre)!;

  it("cada columna ofrece solo los tipos que su tipo lógico admite", () => {
    expect(tiposDeMarca(productos(), columna("name"))).toEqual(["VARCHAR", "TEXT"]);
    // Una enumeración (tiene su CHECK de valores) solo ajusta la longitud.
    expect(tiposDeMarca(productos(), columna("status"))).toEqual(["VARCHAR"]);
    expect(tiposDeMarca(productos(), columna("price"))).toEqual(["NUMERIC"]);
    expect(tiposDeMarca(productos(), columna("active"))).toEqual([]);
  });

  it("las claves primarias y foráneas no admiten marcas", () => {
    expect(tiposDeMarca(productos(), columna("id"))).toEqual([]);
    const lineas = psm().tablas[1];
    expect(tiposDeMarca(lineas, lineas.columnas[1])).toEqual([]);
  });

  it("ajustar una columna limpia lo que el tipo nuevo no usa", () => {
    const editado = ajustarColumna(psm(), "products", "name", { tipo_sql: "TEXT", longitud: 80, precision: "1,1" });
    const nombre = editado.tablas[0].columnas.find((c) => c.nombre === "name")!;
    expect(nombre).toMatchObject({ tipo_sql: "TEXT", longitud: null, precision: null });
    const precio = ajustarColumna(psm(), "products", "price", { tipo_sql: "NUMERIC", longitud: null, precision: "14,4" });
    expect(precio.tablas[0].columnas.find((c) => c.nombre === "price")!.precision).toBe("14,4");
  });

  it("al_borrar de una clave y partirIdClave", () => {
    const editado = actualizarClaveForanea(psm(), "sale_lines", "product_id", { al_borrar: "CASCADE" });
    expect(editado.tablas[1].claves_foraneas[0].al_borrar).toBe("CASCADE");
    expect(partirIdClave("sale_lines.product_id")).toEqual({ tabla: "sale_lines", columna: "product_id" });
  });
});

describe("tácticas de los RNF (M6d)", () => {
  const conTacticas = (): Psm => {
    const base = psm();
    base.tablas[0].indices = [
      { nombre: "ix_products_status", columnas: ["status"], origen_rnf: "RNF-01" },
      { nombre: "ix_products_name", columnas: ["name"], origen_rnf: "RNF-02" },
    ];
    const tactica = (rnf: string, nombre: string, realizacion: "derivada" | "plataforma") => ({
      rnf, categoria: "eficiencia_de_desempeno", tactica: nombre, realizacion, descripcion: "x", elementos: [],
    });
    base.tacticas = [
      tactica("RNF-01", "indices_de_consulta", "derivada"),
      tactica("RNF-02", "indices_de_consulta", "derivada"),
      tactica("RNF-03", "bitacora_de_auditoria", "derivada"),
    ];
    return base;
  };

  it("retirar los índices de un RNF quita solo sus índices", () => {
    const nuevo = retirarTactica(conTacticas(), "RNF-01", "indices_de_consulta");
    expect(nuevo.tacticas!.map((t) => `${t.rnf}:${t.tactica}`)).toEqual([
      "RNF-02:indices_de_consulta",
      "RNF-03:bitacora_de_auditoria",
    ]);
    expect(nuevo.tablas[0].indices!.map((i) => i.nombre)).toEqual(["ix_products_name"]);
  });

  it("retirar otra táctica no toca las tablas", () => {
    const antes = conTacticas();
    const nuevo = retirarTactica(antes, "RNF-03", "bitacora_de_auditoria");
    expect(nuevo.tablas).toBe(antes.tablas);
    expect(nuevo.tacticas).toHaveLength(2);
  });
});
