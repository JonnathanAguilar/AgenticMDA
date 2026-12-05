import { describe, expect, it } from "vitest";

import { type ArchivoGenerado, type DecisionCuerpo, archivoDeOperacion, resumirCuerpos } from "../artefactos";

const decision = (operacion: string, origen: DecisionCuerpo["origen"]): DecisionCuerpo => ({
  operacion,
  nombre: operacion.toLowerCase(),
  origen,
  motivo: origen === "llm" ? "sin OCL" : null,
});

describe("origen de los cuerpos (R2-F3)", () => {
  it("cuenta las operaciones derivadas del PIM y las del modelo", () => {
    const cuerpos = [decision("OP-01", "plantilla"), decision("OP-02", "ocl"), decision("OP-03", "ocl"), decision("OP-04", "llm")];
    expect(resumirCuerpos(cuerpos)).toEqual({ plantilla: 1, ocl: 2, llm: 1, derivadas: 3, total: 4 });
  });

  it("un artefacto anterior a R2-F3 no tiene cuerpos", () => {
    expect(resumirCuerpos(undefined)).toEqual({ plantilla: 0, ocl: 0, llm: 0, derivadas: 0, total: 0 });
  });

  it("encuentra el archivo de la operación en los dos estilos", () => {
    const archivo = (ruta: string): ArchivoGenerado => ({ ruta, contenido: "", origen: "plantilla" });
    const capas = [archivo("app/routers/product.py"), archivo("app/services/register_product.py")];
    const hexagonal = [archivo("app/application/use_cases/register_product.py")];
    expect(archivoDeOperacion(capas, "register_product")).toBe("app/services/register_product.py");
    expect(archivoDeOperacion(hexagonal, "register_product")).toBe("app/application/use_cases/register_product.py");
    expect(archivoDeOperacion(capas, "product")).toBeUndefined();
  });
});
