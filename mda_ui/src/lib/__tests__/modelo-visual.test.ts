import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { acomodar, altoDeCaja, ALTO_FILA, ANCHO_CAJA } from "../layout";
import {
  composiciones,
  esPim,
  esPsm,
  firmaOperacion,
  grafoPim,
  grafoPsm,
  multiplicidades,
  rutasPorRecurso,
  tipoSql,
  type Columna,
  type Operacion,
  type Pim,
  type Psm,
  type Relacion,
} from "../modelo-visual";

/** Los mismos casos que prueba `mda_pipeline/tests/test_mda_diagramas.py`. */
const CASOS_MULTIPLICIDAD: {
  nombre: string;
  relacion: Pick<Relacion, "origen" | "destino" | "cardinalidad" | "obligatoria">;
  composiciones: [string, string][];
  esperado: [string, string, boolean];
}[] = JSON.parse(
  readFileSync(resolve(__dirname, "../../../../mda_pipeline/tests/fixtures/multiplicidades.json"), "utf-8"),
);

function registrarVenta(): Operacion {
  return {
    identificador: "OP-01",
    nombre: "register_sale",
    origen_cim: "HU-01",
    entidad_propietaria: "sale",
    descripcion: "Registra una venta",
    entradas: [
      { nombre: "code", tipo_logico: "texto", tipo_elemento: null, obligatorio: true, descripcion: "código" },
      { nombre: "lines", tipo_logico: "lista", tipo_elemento: "sale_line", obligatorio: true, descripcion: "líneas" },
    ],
    salida: "la venta",
    salida_es_coleccion: false,
    naturaleza: "creacion",
    precondiciones: [],
    postcondiciones: [],
  };
}

function pim(): Pim {
  return {
    resumen: "ventas",
    entidades: [
      {
        identificador: "sale",
        descripcion: "Una venta",
        identificador_natural: ["code"],
        atributos: [
          { nombre: "code", tipo_logico: "texto", obligatorio: true, descripcion: "código", valores_admitidos: [] },
          {
            nombre: "status",
            tipo_logico: "enumeracion",
            obligatorio: true,
            descripcion: "estado",
            valores_admitidos: ["open", "void"],
          },
          { nombre: "paid", tipo_logico: "booleano", obligatorio: false, descripcion: "pagada", valores_admitidos: [] },
          { nombre: "period", tipo_logico: "mes", obligatorio: false, descripcion: "periodo", valores_admitidos: [] },
        ],
        invariantes: [{ origen_cim: "RN-01", texto: "código no vacío", ocl: "self.code <> ''" }],
      },
      { identificador: "sale_line", descripcion: "Línea", identificador_natural: [], atributos: [] },
    ],
    relaciones: [
      {
        identificador: "REL-01",
        origen: "sale",
        destino: "sale_line",
        cardinalidad: "uno_a_muchos",
        obligatoria: true,
        descripcion: "Una venta tiene líneas",
      },
      {
        identificador: "REL-02",
        origen: "sale",
        destino: "fantasma",
        cardinalidad: "uno_a_uno",
        obligatoria: false,
        descripcion: "rota",
      },
    ],
    operaciones: [],
  };
}

function columna(parcial: Partial<Columna>): Columna {
  return {
    nombre: "id",
    tipo_sql: "SERIAL",
    longitud: null,
    precision: null,
    nulable: false,
    clave_primaria: false,
    valor_por_defecto: null,
    descripcion: "columna",
    ...parcial,
  };
}

function psm(): Psm {
  return {
    pila: "fastapi_postgresql",
    estilo_arquitectonico: "por_capas",
    justificacion_pila: "fija",
    tablas: [
      {
        nombre: "sales",
        origen_pim: "sale",
        columnas: [columna({ clave_primaria: true })],
        claves_foraneas: [],
        restricciones: [],
      },
      {
        nombre: "sale_lines",
        origen_pim: "sale_line",
        columnas: [
          columna({ clave_primaria: true }),
          columna({ nombre: "sale_id", tipo_sql: "INTEGER" }),
          columna({ nombre: "note", tipo_sql: "VARCHAR", longitud: 120, nulable: true }),
        ],
        claves_foraneas: [
          { columna: "sale_id", tabla_referenciada: "sales", columna_referenciada: "id", al_borrar: "CASCADE" },
        ],
        restricciones: [
          { nombre: "uq_sale_lines_note", tipo: "unica", expresion: "note", origen_cim: null },
          { nombre: "ck_sale_lines_rn_01", tipo: "verificacion", expresion: "note <> ''", origen_cim: "RN-01" },
        ],
      },
    ],
    rutas: [
      { metodo: "POST", ruta: "/sales", origen_pim: "OP-01", descripcion: "", esquema_entrada: [], esquema_salida: [], codigo_exito: 201 },
      { metodo: "GET", ruta: "/reports/daily", origen_pim: "OP-02", descripcion: "", esquema_entrada: [], esquema_salida: [], codigo_exito: 200 },
      { metodo: "DELETE", ruta: "/sales/{sale_id}", origen_pim: "OP-03", descripcion: "", esquema_entrada: [], esquema_salida: [], codigo_exito: 204 },
    ],
  };
}

describe("multiplicidades (los mismos casos que Python)", () => {
  it.each(CASOS_MULTIPLICIDAD.map((c) => [c.nombre, c] as const))("%s", (_, caso) => {
    const compuestas = new Set(caso.composiciones.map(([o, d]) => o + "|" + d));
    expect(multiplicidades(caso.relacion, compuestas)).toEqual(caso.esperado);
  });

  it("la cabecera–detalle sale de una entrada lista del origen", () => {
    expect(composiciones({ ...pim(), operaciones: [registrarVenta()] })).toEqual(new Set(["sale|sale_line"]));
  });
});

describe("grafoPim", () => {
  it("una clase por entidad, con sus atributos tipados y su multiplicidad", () => {
    const { cajas } = grafoPim(pim());
    expect(cajas.map((c) => [c.id, c.estereotipo])).toEqual([
      ["sale", "entity"],
      ["sale_line", "entity"],
    ]);
    expect(cajas[0].filas.map((f) => [f.nombre, f.tipo, f.multiplicidad, f.claves])).toEqual([
      ["code", "texto", "1", ["ID"]],
      ["status", "open | void", "1", []],
      ["paid", "sí / no", "0..1", []],
      ["period", "mes", "0..1", []],
    ]);
  });

  it("las operaciones van en su clase propietaria y las invariantes como notas", () => {
    const { cajas } = grafoPim({ ...pim(), operaciones: [registrarVenta()] });
    expect(cajas[0].operaciones).toEqual([
      { nombre: "register_sale", firma: "(code: texto, lines: sale_line[*]): sale", descripcion: "Registra una venta" },
    ]);
    expect(cajas[1].operaciones).toEqual([]);
    expect(cajas[0].notas).toEqual(["{inv RN-01: self.code <> ''}"]);
  });

  it("las relaciones llevan la multiplicidad de cada extremo y omiten entidades inexistentes", () => {
    const { lineas } = grafoPim(pim());
    expect(lineas).toHaveLength(1);
    expect(lineas[0]).toMatchObject({
      origen: "sale",
      destino: "sale_line",
      etiqueta: "REL-01",
      multOrigen: "0..1",
      multDestino: "1..*",
      composicion: null,
    });
  });

  it("la cabecera–detalle es una composición con el rombo en la cabecera", () => {
    const { lineas } = grafoPim({ ...pim(), operaciones: [registrarVenta()] });
    expect(lineas[0]).toMatchObject({ multOrigen: "1", multDestino: "1..*", composicion: "origen" });
  });

  it("una política Strategy suma su estereotipo a la clase propietaria", () => {
    const { cajas } = grafoPim({ ...pim(), operaciones: [registrarVenta()] }, [
      { regla: "RN-02", operaciones: ["OP-01"] },
    ]);
    expect(cajas[0].estereotipo).toBe("entity, strategy");
    expect(cajas[1].estereotipo).toBe("entity");
  });

  it("la firma marca las colecciones y los resultados propios", () => {
    const listado: Operacion = {
      ...registrarVenta(),
      entradas: [],
      salida_es_coleccion: true,
      resultado: [{ nombre: "total", tipo_logico: "decimal", descripcion: "total" }],
    };
    expect(firmaOperacion(listado)).toBe("(): resultado[*]");
  });
});

describe("grafoPsm", () => {
  it("tablas «table» que marcan PK y FK, con longitudes y multiplicidad", () => {
    const { cajas } = grafoPsm(psm());
    expect(cajas[1].estereotipo).toBe("table");
    expect(cajas[1].filas.map((f) => [f.nombre, f.tipo, f.claves, f.multiplicidad])).toEqual([
      ["id", "SERIAL", ["PK"], "1"],
      ["sale_id", "INTEGER", ["FK"], "1"],
      ["note", "VARCHAR(120)", [], "0..1"],
    ]);
    // Solo los CHECK van como notas; las claves únicas no.
    expect(cajas[1].notas).toEqual(["{check: note <> ''}"]);
  });

  it("cada clave foránea une la columna con la que referencia; la cascada es composición", () => {
    expect(grafoPsm(psm()).lineas).toEqual([
      expect.objectContaining({
        origen: "sale_lines",
        destino: "sales",
        filaOrigen: "sale_id",
        filaDestino: "id",
        etiqueta: "cascada",
        multOrigen: "*",
        multDestino: "1",
        composicion: "destino",
      }),
    ]);
  });

  it("una clave foránea única es 0..1 del lado que referencia", () => {
    const base = psm();
    const unica = {
      ...base,
      tablas: base.tablas.map((t) =>
        t.nombre === "sale_lines"
          ? { ...t, restricciones: [{ nombre: "uq", tipo: "unica" as const, expresion: "sale_id", origen_cim: null }] }
          : t,
      ),
    };
    expect(grafoPsm(unica).lineas[0]).toMatchObject({ multOrigen: "0..1", multDestino: "1" });
  });

  it("tipoSql usa la precisión de los decimales", () => {
    expect(tipoSql(columna({ tipo_sql: "NUMERIC", precision: "12,2" }))).toBe("NUMERIC(12,2)");
  });
});

describe("rutasPorRecurso", () => {
  it("agrupa por el primer segmento conservando el orden", () => {
    expect(rutasPorRecurso(psm().rutas).map(([r, lista]) => [r, lista.length])).toEqual([
      ["sales", 2],
      ["reports", 1],
    ]);
  });
});

describe("reconocimiento", () => {
  it("distingue un PIM de un PSM", () => {
    expect(esPim(pim())).toBe(true);
    expect(esPsm(pim())).toBe(false);
    expect(esPsm(psm())).toBe(true);
  });
});

describe("acomodar", () => {
  it("coloca cada caja sin superponerlas y relacionadas de izquierda a derecha", async () => {
    const grafo = grafoPim(pim());
    const posiciones = await acomodar(grafo);
    const venta = posiciones.get("sale")!;
    const linea = posiciones.get("sale_line")!;
    expect(linea.x).toBeGreaterThanOrEqual(venta.x + ANCHO_CAJA);
  });

  it("el alto de la clase suma sus compartimentos de operaciones y notas", () => {
    expect(altoDeCaja({ filas: [], operaciones: [], notas: [] })).toBeGreaterThan(0);
    const [conTodo] = grafoPim({ ...pim(), operaciones: [registrarVenta()] }).cajas;
    expect(altoDeCaja(conTodo) - altoDeCaja({ ...conTodo, operaciones: [], notas: [] })).toBe(2 * (ALTO_FILA + 9));
  });
});
