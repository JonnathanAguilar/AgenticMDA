/** Prueba del frontend contra un sistema generado en Docker; solo corre con `URL_WEB`. */

import { beforeAll, describe, expect, it } from "vitest";

// Sin depender de los tipos de Node (la app no los declara): `pnpm build` compila
// tambien las pruebas.
const URL_WEB = (globalThis as unknown as { process?: { env: Record<string, string | undefined> } }).process?.env
  .URL_WEB;

// En Node no hay localStorage: la sesión vive en memoria durante la prueba.
const memoria = new Map<string, string>();
(globalThis as unknown as { localStorage: unknown }).localStorage = {
  getItem: (k: string) => memoria.get(k) ?? null,
  setItem: (k: string, v: string) => void memoria.set(k, v),
  removeItem: (k: string) => void memoria.delete(k),
};
(globalThis as unknown as { window: unknown }).window ??= { dispatchEvent: () => true };

describe.skipIf(!URL_WEB)("sistema generado en Docker", () => {
  let modelo: import("./lib/modelo").Modelo;

  beforeAll(async () => {
    const respuesta = await fetch(`${URL_WEB}/modelo.json`);
    modelo = await respuesta.json();
    modelo.api_base = `${URL_WEB}/api`;
  });

  const ejemplo = (campo: import("./lib/modelo").Campo, n: number): string => {
    if (campo.opciones.length) return campo.opciones[0];
    if (campo.tipo === "entero") return String(Math.max(10, (campo.validacion?.min ?? 0) + 10));
    if (campo.tipo === "decimal") return "2.50";
    if (campo.tipo === "fecha") return "2026-10-11";
    if (campo.tipo === "fecha_hora") return "2026-10-11T10:00";
    return `Prueba ${n} ${Date.now() % 100000}`;
  };

  async function como(rol: string): Promise<void> {
    const { iniciarSesion } = await import("./lib/api");
    const sesion = await iniciarSesion(modelo, rol, rol);
    expect(sesion.ok, `login de ${rol}`).toBe(true);
  }

  async function ejecutarComo(op: import("./lib/modelo").Operacion, valores: import("./lib/peticion").Valores) {
    const { ejecutar } = await import("./lib/api");
    const { erroresDelFormulario } = await import("./lib/validacion");
    expect(erroresDelFormulario(op, valores), `formulario de ${op.nombre}`).toEqual({});
    const rol = modelo.acceso?.permisos[op.identificador]?.[0];
    if (rol) await como(rol);
    return ejecutar(modelo, op, valores);
  }

  it("cada operación del PIM tiene su entrada de menú y el menú cambia con el rol", async () => {
    const { entidadesDelRol } = await import("./lib/sesion");
    const operaciones = modelo.entidades.flatMap((e) => e.operaciones);
    expect(operaciones.length).toBeGreaterThan(0);
    const roles = modelo.acceso?.roles ?? [];
    if (roles.length > 1) {
      const menus = roles.map((r) => entidadesDelRol(modelo.entidades, modelo.acceso, r.identificador).flatMap((e) => e.operaciones).length);
      expect(new Set(menus).size, `operaciones por rol: ${menus}`).toBeGreaterThan(1);
    }
  });

  it("registra una venta con 2 líneas desde el formulario", async () => {
    const operaciones = modelo.entidades.flatMap((e) => e.operaciones);
    const venta = operaciones.find((o) => o.entrada.some((c) => c.tipo === "lista" && (c.elementos?.length ?? 0) > 0) && o.naturaleza === "creacion");
    expect(venta, "una operación de alta con líneas").toBeDefined();
    const lineas = venta!.entrada.find((c) => c.tipo === "lista")!;
    const foranea = lineas.elementos!.find((e) => e.referencia)!;
    const entidad = foranea.referencia!.entidad;
    const alta = operaciones.find((o) => o.naturaleza === "creacion" && modelo.entidades.find((e) => e.id === entidad)?.operaciones.includes(o));
    expect(alta, `un alta de ${entidad}`).toBeDefined();

    const ids: string[] = [];
    for (const n of [1, 2]) {
      const valores = Object.fromEntries(alta!.entrada.filter((c) => c.obligatorio).map((c) => [c.nombre, ejemplo(c, n)]));
      const creado = await ejecutarComo(alta!, valores);
      expect(creado.ok, JSON.stringify(creado)).toBe(true);
      ids.push(String((creado as { datos: { id: number } }).datos.id));
    }

    const filas = ids.map((id) => {
      const fila: Record<string, string> = { [foranea.nombre]: id };
      for (const e of lineas.elementos!) if (e.obligatorio && !(e.nombre in fila)) fila[e.nombre] = e.tipo === "entero" ? "2" : ejemplo(e, 1);
      return fila;
    });
    const otros = Object.fromEntries(
      venta!.entrada.filter((c) => c.obligatorio && c.tipo !== "lista").map((c) => [c.nombre, ejemplo(c, 1)]),
    );
    const resultado = await ejecutarComo(venta!, { [lineas.nombre]: filas, ...otros });
    expect(resultado.ok, JSON.stringify(resultado)).toBe(true);
    expect((resultado as { datos: { id?: number } }).datos.id).toBeDefined();
  });
});
