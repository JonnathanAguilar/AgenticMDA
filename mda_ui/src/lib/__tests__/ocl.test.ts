import { describe, expect, it } from "vitest";

import { normalizarCondicion, tokensOcl } from "../ocl";

describe("OCL en la interfaz", () => {
  it("una condición de texto suelto se normaliza sin OCL", () => {
    expect(normalizarCondicion("La factura existe")).toEqual({ texto: "La factura existe", ocl: null });
    const conOcl = { texto: "No anulada", ocl: "self.status = 'emitida'" };
    expect(normalizarCondicion(conOcl)).toBe(conOcl);
  });

  it("los tokens reproducen la expresión y clasifican cada parte", () => {
    const expresion = "lines->forAll(l | l.qty > 0) and self.status@pre = 'emitida'";
    const tokens = tokensOcl(expresion);
    expect(tokens.map((t) => t.texto).join("")).toBe(expresion);
    const clase = (texto: string) => tokens.find((t) => t.texto === texto)?.clase;
    expect(clase("->forAll")).toBe("operacion");
    expect(clase("and")).toBe("palabra");
    expect(clase("self")).toBe("palabra");
    expect(clase("@pre")).toBe("operacion");
    expect(clase("'emitida'")).toBe("cadena");
    expect(clase("0")).toBe("numero");
    expect(clase("lines")).toBe("variable");
  });
});
