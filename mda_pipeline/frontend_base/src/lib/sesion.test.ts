import { describe, expect, it } from "vitest";

import type { Acceso, Entidad, Operacion } from "./modelo";
import { entidadesDelRol, puede } from "./sesion";

const op = (identificador: string): Operacion => ({
  identificador,
  nombre: identificador,
  origen_cim: null,
  descripcion: "",
  metodo: "GET",
  ruta: "/x",
  parametros_ruta: [],
  envio: "query",
  coleccion: false,
  codigo_exito: 200,
  entrada: [],
  salida: [],
});

const acceso: Acceso = {
  roles: [
    { identificador: "owner", nombre: "Dueño" },
    { identificador: "cashier", nombre: "Cajero" },
  ],
  permisos: { "OP-01": ["owner"], "OP-02": ["owner", "cashier"] },
};

describe("sesión y permisos del frontend generado", () => {
  it("sin acceso configurado todo está permitido", () => {
    expect(puede(null, null, op("OP-01"))).toBe(true);
  });

  it("cada rol puede solo sus operaciones; sin rol, nada", () => {
    expect(puede(acceso, "owner", op("OP-01"))).toBe(true);
    expect(puede(acceso, "cashier", op("OP-01"))).toBe(false);
    expect(puede(acceso, "cashier", op("OP-02"))).toBe(true);
    expect(puede(acceso, null, op("OP-02"))).toBe(false);
  });

  it("el menú del rol oculta las entidades sin operaciones suyas", () => {
    const entidades: Entidad[] = [
      { id: "product", descripcion: "", operaciones: [op("OP-01")] },
      { id: "sale", descripcion: "", operaciones: [op("OP-01"), op("OP-02")] },
    ];
    const delCajero = entidadesDelRol(entidades, acceso, "cashier");
    expect(delCajero.map((e) => e.id)).toEqual(["sale"]);
    expect(delCajero[0].operaciones.map((o) => o.identificador)).toEqual(["OP-02"]);
  });
});
