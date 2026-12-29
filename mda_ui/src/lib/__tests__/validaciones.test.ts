import { describe, expect, it } from "vitest";

import {
  MIN_CARACTERES_REQUISITOS,
  MIN_PALABRAS_REQUISITOS,
  validarRequisitos,
} from "../validaciones";

describe("validarRequisitos", () => {
  it("rechaza texto vacío o solo espacios", () => {
    const resVacio = validarRequisitos("");
    expect(resVacio.valido).toBe(false);
    expect(resVacio.caracteres).toBe(0);
    expect(resVacio.palabras).toBe(0);
    expect(resVacio.motivo).toBe("Los requisitos no pueden estar vacíos.");

    const resEspacios = validarRequisitos("    \n\t  ");
    expect(resEspacios.valido).toBe(false);
    expect(resEspacios.caracteres).toBe(0);
    expect(resEspacios.palabras).toBe(0);
  });

  it("rechaza texto con solo dos palabras", () => {
    const res = validarRequisitos("tienda zapatos");
    expect(res.valido).toBe(false);
    expect(res.palabras).toBe(2);
    expect(res.caracteres).toBe(14);
    expect(res.faltaPalabras).toBe(2);
    expect(res.motivo).toContain("palabras");
  });

  it("rechaza texto con 3 palabras que no alcanza los caracteres mínimos", () => {
    const res = validarRequisitos("sistema de ventas");
    expect(res.valido).toBe(false);
    expect(res.palabras).toBe(3);
    expect(res.caracteres).toBe(17);
    expect(res.faltaPalabras).toBe(1);
    expect(res.faltaCaracteres).toBe(MIN_CARACTERES_REQUISITOS - 17);
  });

  it("rechaza palabras suficientes pero menos de caracteres mínimos", () => {
    // 4 palabras pero solo 16 caracteres
    const res = validarRequisitos("un dos tres cuat");
    expect(res.palabras).toBe(4);
    expect(res.caracteres).toBe(16);
    expect(res.valido).toBe(false);
    expect(res.faltaPalabras).toBe(0);
    expect(res.faltaCaracteres).toBe(MIN_CARACTERES_REQUISITOS - 16);
    expect(res.motivo).toContain("caracteres");
  });

  it("rechaza caracteres suficientes si tiene menos de palabras mínimas", () => {
    // 3 palabras muy largas sumando más de 30 caracteres
    const res = validarRequisitos("supercalifragilistico desoxirribonucleico otorrinolaringologia");
    expect(res.caracteres).toBeGreaterThanOrEqual(MIN_CARACTERES_REQUISITOS);
    expect(res.palabras).toBe(3);
    expect(res.valido).toBe(false);
    expect(res.faltaPalabras).toBe(1);
    expect(res.motivo).toContain("palabras");
  });

  it("acepta descripción completa que cumple caracteres y palabras mínimas", () => {
    const res = validarRequisitos(
      "Sistema de gestión de inventario y compras para una ferretería",
    );
    expect(res.valido).toBe(true);
    expect(res.caracteres).toBeGreaterThanOrEqual(MIN_CARACTERES_REQUISITOS);
    expect(res.palabras).toBeGreaterThanOrEqual(MIN_PALABRAS_REQUISITOS);
    expect(res.faltaCaracteres).toBe(0);
    expect(res.faltaPalabras).toBe(0);
    expect(res.motivo).toBeNull();
  });
});

