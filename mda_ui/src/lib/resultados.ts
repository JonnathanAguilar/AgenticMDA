/** Resultados consolidados (`GET /resultados`), escritos por `scripts/consolidar_resultados.py`. */

export interface TrazaCorrida {
  requisitos: number;
  con_historia: number;
  con_operacion: number;
  con_ruta: number;
  conformes: number;
  con_docker: boolean;
  cuerpos: { plantilla: number; ocl: number; llm: number };
  criterios: { cumplidos: number; total: number } | null;
}

export interface CorridaRegresion {
  corrida: string;
  estado: string;
  nivel_docker: number | null;
  rutas: number | null;
  conformes: number | null;
  tasa_real: number | null;
  tasa_semantica: number | null;
  aceptacion: number | null;
  criterios: string | null;
  criterios_congelados: boolean;
  costo_usd: number | null;
  /** Desde el lote del 22-oct: el estilo con que corrió y, si arrancó en el PSM, de qué corrida. */
  estilo?: string;
  semilla?: string | null;
  segundos: number | null;
  inicio: string | null;
  trazabilidad: TrazaCorrida | null;
}

export interface CasoRegresion {
  caso: string;
  nombre: string;
  corridas: CorridaRegresion[];
  completas: number;
  tasa_real: number | null;
  tasa_semantica: number | null;
  aceptacion: number | null;
  nivel_docker: number | null;
  costo_usd: number | null;
  /** Lo que el agente ARQ recomendaría para el PIM del caso, si se midió. */
  recomendacion_arq?: string | null;
}

export interface FaseRegresion {
  fase: string;
  titulo: string;
  etapa: string;
  fecha: string | null;
  casos: CasoRegresion[];
}

export interface UmbralAgente {
  validez: number;
  metricas: Record<string, { umbral: number; principal?: boolean; definicion: string }>;
}

export interface PasoEscalado {
  modelo: string;
  cumple: boolean;
  motivo: string;
  no_aplican: string[];
  exito_final: number | null;
  metricas_v2: Record<string, number | null> | null;
  costo_total_usd: number | null;
  costo_medio_ensayo_usd: number | null;
}

export interface Resultados {
  generado: string;
  regresion: {
    etapas: Record<string, string>;
    linea_base: { fase: string; titulo: string; etapa: string; tasa_real: Record<string, number> };
    fases: FaseRegresion[];
  };
  oe3: {
    umbrales: {
      version: number | null;
      estado: string | null;
      fecha_propuesta: string | null;
      fecha_registro: string | null;
      modelos: string[];
      regla: string | null;
      casos: string[];
      repeticiones: number | null;
      repeticiones_reducidas: { modelos: string[]; repeticiones: number } | null;
      agentes: Record<string, UmbralAgente>;
      justificacion: Record<string, string>;
    };
    piloto: { caso: string; proposito: string; costo_medio_ensayo_usd: Record<string, Record<string, number>> } | null;
    escalado: {
      ordenes?: Record<string, string[]>;
      agentes?: Record<string, { elegido: string | null; conforme: boolean; ruta: PasoEscalado[] }>;
    } | null;
    celdas: Record<string, Record<string, unknown>> | null;
  };
}

/** Los casos en el orden de la tesis: por nivel, el escrito por IA y luego el de una persona. */
export const ORDEN_CASOS = ["simple", "tienda_mascotas", "medio", "kardex_llantas", "complejo", "farmacia"];

/** Nivel y autor de cada caso: dos por nivel, uno escrito con IA y otro por una persona real. */
export const PERFIL_CASO: Record<string, string> = {
  simple: "simple · IA",
  tienda_mascotas: "simple · persona",
  medio: "medio · IA",
  kardex_llantas: "medio · persona",
  complejo: "complejo · IA",
  farmacia: "complejo · persona",
};

/** 2026-10-17 → 17/10/2026. */
export function formatoDia(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [anio, mes, dia] = iso.slice(0, 10).split("-");
  return `${dia}/${mes}/${anio}`;
}

export type MetricaRegresion = "tasa_real" | "tasa_semantica" | "aceptacion";

export const METRICAS_REGRESION: Record<MetricaRegresion, { nombre: string; definicion: string }> = {
  tasa_real: {
    nombre: "Tasa real",
    definicion: "Rutas de la API generada que responden lo esperado, sobre todas las rutas (medición de C1).",
  },
  tasa_semantica: {
    nombre: "Tasa semántica",
    definicion: "Rutas conformes que además cumplen sus postcondiciones del PIM, sobre todas las rutas (M5).",
  },
  aceptacion: {
    nombre: "Aceptación del dueño",
    definicion:
      "Criterios de aceptación que se cumplen sobre la aplicación en marcha. Desde M5, los criterios del dueño congelados por caso; antes, los que escribía el plan de cada corrida.",
  },
};

/** 0,85: dos decimales con coma, como en el manuscrito. */
export function formatoTasa(valor: number | null | undefined): string {
  return valor == null ? "—" : valor.toFixed(2).replace(".", ",");
}

export function formatoUsd(valor: number | null | undefined): string {
  if (valor == null) return "—";
  return `${valor < 0.01 ? valor.toFixed(4) : valor.toFixed(3)} USD`.replace(".", ",");
}

/** Los casos que aparecen en alguna fase, en el orden de la tesis (los desconocidos al final). */
export function columnasDeCasos(fases: FaseRegresion[]): { caso: string; nombre: string }[] {
  const nombres = new Map<string, string>();
  for (const fase of fases) for (const c of fase.casos) nombres.set(c.caso, c.nombre);
  const conocidos = ORDEN_CASOS.filter((c) => nombres.has(c));
  const otros = [...nombres.keys()].filter((c) => !ORDEN_CASOS.includes(c)).sort();
  return [...conocidos, ...otros].map((caso) => ({ caso, nombre: nombres.get(caso)! }));
}

export interface CeldaRegresion {
  valor: number | null;
  corridas: number[];
  /** Falso si la medida no es la de la etapa vigente (aceptación sin criterios congelados). */
  comparable: boolean;
}

export type FilaRegresion =
  | { tipo: "etapa"; etapa: string; texto: string }
  | { tipo: "fase"; fase: FaseRegresion; celdas: Record<string, CeldaRegresion | null> };

/**
 * Las filas del mapa de calor: una por fase, en orden, con una fila de corte cada vez que
 * cambia la etapa del instrumento (entre etapas los casos o la medida no son los mismos).
 */
export function filasRegresion(datos: Resultados["regresion"], metrica: MetricaRegresion): FilaRegresion[] {
  const filas: FilaRegresion[] = [];
  let etapa: string | null = null;
  for (const fase of datos.fases) {
    if (fase.etapa !== etapa) {
      etapa = fase.etapa;
      filas.push({ tipo: "etapa", etapa, texto: datos.etapas[etapa] ?? etapa });
    }
    const celdas: Record<string, CeldaRegresion | null> = {};
    for (const caso of fase.casos) {
      const valores = caso.corridas.map((c) => c[metrica]).filter((v): v is number => v != null);
      celdas[caso.caso] = {
        valor: caso[metrica],
        corridas: valores,
        comparable: metrica !== "aceptacion" || caso.corridas.every((c) => c.criterios_congelados),
      };
    }
    filas.push({ tipo: "fase", fase, celdas });
  }
  return filas;
}

/** Cuánto del color secuencial lleva una celda (0–1 → 8–88 %), para `color-mix` con la superficie. */
export function intensidad(valor: number): number {
  return Math.round(8 + Math.max(0, Math.min(1, valor)) * 80);
}

// --------------------------------------------------------------------------
// OE3
// --------------------------------------------------------------------------

export const AGENTES_OE3 = ["CIM", "PIM", "CODE"] as const;

export const NOMBRE_METRICA_OE3: Record<string, string> = {
  consistencia_glosario: "Consistencia del glosario",
  transformable_a_psm: "Transformable a PSM",
  derivacion_sin_llm: "Derivación sin LLM",
  consistencia_entidades: "Consistencia de entidades",
  aceptacion: "Aceptación del dueño",
  tasa_semantica_llm: "Tasa semántica de rutas con cuerpo LLM",
};

export function proveedorDe(modelo: string): string {
  if (modelo.startsWith("gpt")) return "OpenAI";
  if (modelo.startsWith("claude")) return "Anthropic";
  if (modelo.startsWith("deepseek")) return "DeepSeek";
  return "";
}

export type EstadoPeldano = "pendiente" | "elegido" | "no_cumple" | "sin_evaluar" | "mejor_no_conforme";

export interface Peldano {
  modelo: string;
  /** Costo medio por ensayo medido en el piloto, si lo hay. */
  costo: number | null;
  estado: EstadoPeldano;
  paso: PasoEscalado | null;
}

/** Escalera de un agente: orden del escalado o, si no corrió, el del piloto. */
export function escalera(agente: string, oe3: Resultados["oe3"]): Peldano[] {
  const costos = oe3.piloto?.costo_medio_ensayo_usd?.[agente] ?? {};
  const resultado = oe3.escalado?.agentes?.[agente];
  const orden =
    oe3.escalado?.ordenes?.[agente] ??
    [...oe3.umbrales.modelos].sort((a, b) => {
      const ca = costos[a] ?? Number.POSITIVE_INFINITY;
      const cb = costos[b] ?? Number.POSITIVE_INFINITY;
      return ca === cb ? oe3.umbrales.modelos.indexOf(a) - oe3.umbrales.modelos.indexOf(b) : ca - cb;
    });
  return orden.map((modelo) => {
    const paso = resultado?.ruta.find((p) => p.modelo === modelo) ?? null;
    let estado: EstadoPeldano = "pendiente";
    if (resultado) {
      if (resultado.elegido === modelo) estado = resultado.conforme ? "elegido" : "mejor_no_conforme";
      else estado = paso ? "no_cumple" : "sin_evaluar";
    }
    return { modelo, costo: paso?.costo_medio_ensayo_usd ?? costos[modelo] ?? null, estado, paso };
  });
}

// --------------------------------------------------------------------------
// Trazabilidad
// --------------------------------------------------------------------------

export const ESLABONES = [
  { clave: "con_historia", nombre: "Con historia", detalle: "el CIM lo realiza en al menos una historia" },
  { clave: "con_operacion", nombre: "Con operación", detalle: "todas sus historias tienen operación en el PIM" },
  { clave: "con_ruta", nombre: "Ruta probada", detalle: "todas sus operaciones tienen una sonda en la Macro-QA" },
  { clave: "conformes", nombre: "Conforme", detalle: "todas esas rutas respondieron lo esperado" },
] as const;

export interface TrazaCaso {
  caso: string;
  nombre: string;
  corridas: number;
  traza: TrazaCorrida;
}

/** Si los criterios de la fase son los del dueño, congelados (desde M5), o los del plan de cada corrida. */
export function criteriosCongelados(fase: FaseRegresion): boolean {
  return fase.casos.every((c) => c.corridas.every((r) => !r.criterios || r.criterios_congelados));
}

function sumar(a: TrazaCorrida, b: TrazaCorrida): TrazaCorrida {
  const criterios =
    a.criterios || b.criterios
      ? {
          cumplidos: (a.criterios?.cumplidos ?? 0) + (b.criterios?.cumplidos ?? 0),
          total: (a.criterios?.total ?? 0) + (b.criterios?.total ?? 0),
        }
      : null;
  return {
    requisitos: a.requisitos + b.requisitos,
    con_historia: a.con_historia + b.con_historia,
    con_operacion: a.con_operacion + b.con_operacion,
    con_ruta: a.con_ruta + b.con_ruta,
    conformes: a.conformes + b.conformes,
    con_docker: a.con_docker || b.con_docker,
    cuerpos: {
      plantilla: a.cuerpos.plantilla + b.cuerpos.plantilla,
      ocl: a.cuerpos.ocl + b.cuerpos.ocl,
      llm: a.cuerpos.llm + b.cuerpos.llm,
    },
    criterios,
  };
}

/** La trazabilidad de una fase por caso (sumando sus corridas) y el total de la fase. */
export function trazaDeFase(fase: FaseRegresion): { casos: TrazaCaso[]; total: TrazaCorrida | null } {
  const casos: TrazaCaso[] = [];
  for (const caso of fase.casos) {
    const trazas = caso.corridas.map((c) => c.trazabilidad).filter((t): t is TrazaCorrida => t !== null);
    if (trazas.length) casos.push({ caso: caso.caso, nombre: caso.nombre, corridas: trazas.length, traza: trazas.reduce(sumar) });
  }
  const orden = (c: string) => (ORDEN_CASOS.includes(c) ? ORDEN_CASOS.indexOf(c) : ORDEN_CASOS.length);
  casos.sort((a, b) => orden(a.caso) - orden(b.caso));
  return { casos, total: casos.length ? casos.map((c) => c.traza).reduce(sumar) : null };
}

/** Las fases que tienen trazabilidad que mostrar, de la más reciente a la más antigua. */
export function fasesConTraza(fases: FaseRegresion[]): FaseRegresion[] {
  return fases.filter((f) => f.casos.some((c) => c.corridas.some((r) => r.trazabilidad))).reverse();
}

export function porcentaje(parte: number, total: number): string {
  return total ? `${Math.round((parte / total) * 100)} %` : "—";
}
