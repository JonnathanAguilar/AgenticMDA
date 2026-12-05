/** Presentación de las referencias congeladas; el estado lo decide el backend. */

export const CAPAS_REFERENCIA = ["CIM", "PIM", "PSM", "CODE"] as const;
export type CapaReferencia = (typeof CAPAS_REFERENCIA)[number];

export type Tono = "neutro" | "activo" | "exito" | "aviso" | "error";

export const ESTADOS_REFERENCIA: Record<string, { etiqueta: string; tono: Tono; ayuda: string }> = {
  incompleta: {
    etiqueta: "Incompleta",
    tono: "error",
    ayuda: "Falta alguna capa o alguna no pasa su Micro-QA.",
  },
  borrador: {
    etiqueta: "Borrador",
    tono: "aviso",
    ayuda: "Las cuatro capas validan. Revísala y congélala para usarla en los ensayos.",
  },
  congelada: {
    etiqueta: "Congelada",
    tono: "exito",
    ayuda: "El manifiesto coincide con los archivos: es la entrada fija de los ensayos.",
  },
};

/** Texto del JSON tal como se edita: indentado y estable entre guardados. */
export function comoTexto(artefacto: unknown): string {
  return JSON.stringify(artefacto ?? {}, null, 2);
}

export type Analisis =
  | { valido: true; artefacto: Record<string, unknown> }
  | { valido: false; error: string };

/** Interpreta el texto del editor antes de enviarlo: un JSON roto no debe viajar. */
export function analizar(texto: string): Analisis {
  let datos: unknown;
  try {
    datos = JSON.parse(texto);
  } catch (e) {
    return { valido: false, error: `JSON inválido: ${(e as Error).message}` };
  }
  if (datos === null || typeof datos !== "object" || Array.isArray(datos)) {
    return { valido: false, error: "El artefacto debe ser un objeto JSON." };
  }
  return { valido: true, artefacto: datos as Record<string, unknown> };
}

export type Historia = {
  identificador: string;
  actor: string;
  necesidad: string;
  _clave_objeto?: string;
};

export type Termino = { identificador: string; termino?: string };

/** Escribe `_clave_objeto` en una historia, sin tocar el resto del artefacto. */
export function anotarHistoria(
  cim: Record<string, unknown>,
  identificador: string,
  clave: string,
): Record<string, unknown> {
  const historias = (cim.historias_usuario ?? []) as Historia[];
  return {
    ...cim,
    historias_usuario: historias.map((h) =>
      h.identificador === identificador ? { ...h, _clave_objeto: clave } : h,
    ),
  };
}

/** Importación de sinónimos en bloque, con resumen previo de los cambios. */
export type EstadoAlias = "nuevo" | "cambia" | "igual" | "invalido";

export type EntradaSinonimo = {
  alias: string;
  canonico: string;
  estado: EstadoAlias;
  anterior?: string;
  motivo?: string;
};

export type ModoImportacion = "combinar" | "reemplazar";

export type LecturaSinonimos =
  | { valido: false; error: string }
  | {
      valido: true;
      entradas: EntradaSinonimo[];
      resultado: Record<string, string>;
      cuenta: Record<EstadoAlias, number>;
      bajas: string[];
    };

/** Misma normalización que el emparejamiento: sin tildes, minúsculas, sin espacios extra. */
export function normalizarAlias(texto: string): string {
  return texto
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, "_");
}

/**
 * Interpreta `{canónico: [alias, …]}` contra lo que ya hay y contra los canónicos que
 * la referencia declara. No escribe nada: devuelve el resumen y la tabla resultante.
 */
export function analizarImportacionSinonimos(
  texto: string,
  opciones: {
    existentes: Record<string, string>;
    canonicos: string[];
    modo?: ModoImportacion;
  },
): LecturaSinonimos {
  const { existentes, canonicos, modo = "combinar" } = opciones;

  let datos: unknown;
  try {
    datos = JSON.parse(texto);
  } catch (e) {
    return { valido: false, error: `JSON inválido: ${(e as Error).message}` };
  }
  if (datos === null || typeof datos !== "object" || Array.isArray(datos)) {
    return {
      valido: false,
      error: 'Se espera un objeto: {"invoice": ["comprobante", "factura"]}.',
    };
  }

  const conocidos = new Set(canonicos);
  const entradas: EntradaSinonimo[] = [];
  const vistos = new Map<string, string>();

  for (const [canonico, valor] of Object.entries(datos as Record<string, unknown>)) {
    const alias = Array.isArray(valor) ? valor : [valor];
    for (const bruto of alias) {
      if (typeof bruto !== "string") {
        entradas.push({
          alias: String(bruto),
          canonico,
          estado: "invalido",
          motivo: "El alias debe ser texto.",
        });
        continue;
      }
      const nombre = normalizarAlias(bruto);
      const entrada: EntradaSinonimo = { alias: nombre, canonico, estado: "nuevo" };

      if (!nombre) {
        entradas.push({ ...entrada, estado: "invalido", motivo: "Alias vacío." });
        continue;
      }
      if (conocidos.size > 0 && !conocidos.has(canonico)) {
        entradas.push({
          ...entrada,
          estado: "invalido",
          motivo: "El canónico no existe en la referencia.",
        });
        continue;
      }
      if (conocidos.has(nombre)) {
        entradas.push({
          ...entrada,
          estado: "invalido",
          motivo: "El alias ya es un nombre de la referencia; declararlo la desplazaría.",
        });
        continue;
      }
      const repetido = vistos.get(nombre);
      if (repetido !== undefined) {
        entradas.push({
          ...entrada,
          estado: "invalido",
          motivo: `El mismo alias ya se asignó a '${repetido}' en este JSON.`,
        });
        continue;
      }
      vistos.set(nombre, canonico);

      const anterior = existentes[nombre];
      if (anterior === canonico) entradas.push({ ...entrada, estado: "igual" });
      else if (anterior !== undefined)
        entradas.push({ ...entrada, estado: "cambia", anterior });
      else entradas.push(entrada);
    }
  }

  const aplicables = entradas.filter((e) => e.estado !== "invalido");
  const base = modo === "reemplazar" ? {} : { ...existentes };
  const resultado = { ...base };
  for (const entrada of aplicables) resultado[entrada.alias] = entrada.canonico;

  const cuenta: Record<EstadoAlias, number> = {
    nuevo: 0,
    cambia: 0,
    igual: 0,
    invalido: 0,
  };
  for (const entrada of entradas) cuenta[entrada.estado] += 1;

  const bajas = Object.keys(existentes).filter((alias) => !(alias in resultado));
  return { valido: true, entradas, resultado, cuenta, bajas };
}

/** Historias cuya clave léxica sigue sin revisarse (vacía o ausente). */
export function historiasSinClave(cim: Record<string, unknown> | null | undefined): string[] {
  const historias = ((cim?.historias_usuario ?? []) as Historia[]) ?? [];
  return historias.filter((h) => !h._clave_objeto).map((h) => h.identificador);
}
