/** Tipos mínimos de los artefactos; los contratos completos están en `schemas/layers/`. */

export type ArtefactoJson = Record<string, unknown>;

export interface ArchivoGenerado {
  ruta: string;
  contenido: string;
  /** `plantilla`: solo motor determinista. `mixto`: contiene un cuerpo del modelo. */
  origen: "plantilla" | "mixto" | "modelo";
}

/** Origen del cuerpo de una operación: plantilla, OCL o LLM. */
export type OrigenCuerpo = "plantilla" | "ocl" | "llm";

export interface DecisionCuerpo {
  operacion: string;
  nombre: string;
  origen: OrigenCuerpo;
  motivo: string | null;
}

export interface ArtefactoCodigo {
  pila: string;
  estilo_arquitectonico: string;
  archivos: ArchivoGenerado[];
  /** Ausente en los artefactos anteriores a R2-F3, en los que el modelo escribía todos. */
  cuerpos?: DecisionCuerpo[];
}

export const ETIQUETA_ORIGEN_CUERPO: Record<OrigenCuerpo, string> = {
  plantilla: "plantilla",
  ocl: "OCL",
  llm: "modelo",
};

/** Cuántas operaciones tienen cada origen y qué fracción no pasó por el modelo. */
export function resumirCuerpos(cuerpos: DecisionCuerpo[] | undefined): {
  plantilla: number;
  ocl: number;
  llm: number;
  derivadas: number;
  total: number;
} {
  const cuenta = { plantilla: 0, ocl: 0, llm: 0 };
  for (const decision of cuerpos ?? []) cuenta[decision.origen] += 1;
  const total = cuenta.plantilla + cuenta.ocl + cuenta.llm;
  return { ...cuenta, derivadas: cuenta.plantilla + cuenta.ocl, total };
}

/** El archivo de la operación: el módulo de servicio o caso de uso con su nombre. */
export function archivoDeOperacion(archivos: ArchivoGenerado[], nombre: string): string | undefined {
  return archivos.find(
    (a) =>
      (a.ruta.startsWith("app/services/") || a.ruta.startsWith("app/application/use_cases/")) &&
      a.ruta.endsWith(`/${nombre}.py`),
  )?.ruta;
}

export interface EtapaInforme {
  nombre: string;
  exito: boolean;
  segundos: number;
  detalle: string;
}

export interface SondaInforme {
  metodo: string;
  ruta: string;
  ruta_invocada: string;
  origen_pim: string;
  codigo_esperado: number;
  codigo_obtenido: number | null;
  clasificacion:
    | "conforme"
    | "codigo_inesperado"
    | "rechazo_4xx"
    | "rechazo_regla"
    | "rechazo_contrato"
    | "rechazo_no_trazable"
    | "error_5xx"
    | "sin_respuesta"
    | "sin_dependencia";
  segundos: number;
  extracto: string;
  atribucion: "modelo" | "derivado" | "plantilla" | "indeterminada" | null;
  archivo_del_fallo: string | null;
  excepcion: string | null;
  // Desde R2-F1; ausentes en los informes anteriores.
  motivo_rechazo?: "regla_negocio" | "contrato" | null;
  regla?: string | null;
  dependencia_faltante?: string | null;
  // Desde C1: a qué invariante o precondición del PIM se trazó el rechazo de regla.
  traza_regla?: string | null;
  // Desde R2-F3b: postcondiciones del PIM evaluadas en la base (oráculo OCL).
  postcondiciones?: VerificacionPostcondicion[];
}

export interface VerificacionPostcondicion {
  indice: number;
  texto: string;
  ocl: string | null;
  /** `null`: no se pudo evaluar (sin OCL, no traducible o error). */
  cumple: boolean | null;
  detalle: string | null;
}

export interface MetricasInforme {
  rutas_totales: number;
  conformes: number;
  codigo_inesperado: number;
  rechazos_4xx: number;
  errores_5xx: number;
  sin_respuesta: number;
  tasa_conformidad: number;
  errores_5xx_del_modelo: number;
  // Desde R2-F1; ausentes en los informes anteriores.
  rechazos_regla?: number;
  rechazos_contrato?: number;
  sin_dependencia?: number;
  tasa_conformidad_ajustada?: number;
  // Desde R2-F3b.
  postcondiciones_evaluadas?: number;
  postcondiciones_cumplidas?: number;
  postcondiciones_no_evaluables?: number;
  conformes_que_incumplen?: number;
  // Desde C1 (medición real); ausentes en los informes anteriores.
  rechazos_no_trazables?: number;
  errores_5xx_derivados?: number;
  errores_5xx_de_plantilla?: number;
  tasa_real?: number;
  defectos_4xx?: number;
  // Desde M5: conformes que cumplen sus postcondiciones, sobre todas las rutas.
  tasa_semantica?: number;
}

/** Desglose de la medición de C1: la tasa real como principal y los defectos separados. */
export function desgloseMedicion(m: MetricasInforme): {
  total: number;
  conformes: number;
  tasaReal: number;
  tasaSemantica: number;
  reglasVerificadas: number;
  defectos4xx: number;
  errores5xx: number;
  sinDependencia: number;
  origen5xx: { modelo: number; derivado: number; plantilla: number; indeterminado: number };
} {
  const modelo = m.errores_5xx_del_modelo ?? 0;
  const derivado = m.errores_5xx_derivados ?? 0;
  const plantilla = m.errores_5xx_de_plantilla ?? 0;
  return {
    total: m.rutas_totales,
    conformes: m.conformes,
    tasaReal: m.tasa_real ?? m.tasa_conformidad,
    // Los informes anteriores a M5 no la traen: se calcula igual que en el servidor.
    tasaSemantica:
      m.tasa_semantica ??
      (m.rutas_totales ? (m.conformes - (m.conformes_que_incumplen ?? 0)) / m.rutas_totales : 0),
    reglasVerificadas: m.rechazos_regla ?? 0,
    defectos4xx:
      m.defectos_4xx ?? m.rechazos_4xx + (m.rechazos_contrato ?? 0) + (m.rechazos_no_trazables ?? 0),
    errores5xx: m.errores_5xx,
    sinDependencia: m.sin_dependencia ?? 0,
    origen5xx: {
      modelo,
      derivado,
      plantilla,
      indeterminado: Math.max(0, m.errores_5xx - modelo - derivado - plantilla),
    },
  };
}

export type EstadoCriterio = "cumple" | "no_cumple" | "no_verificable" | "no_ejecutado";

export interface PasoAceptacion {
  operacion: string;
  metodo: string;
  ruta: string;
  codigo: number | null;
  correcto: boolean;
  detalle: string | null;
}

export interface CriterioAceptacion {
  historia: string;
  criterio: number;
  texto: string;
  estado: EstadoCriterio;
  /** OE4: por qué no se cumplió, cuando la Macro-QA lo sabe sin LLM. */
  causa?: "criterio_inconsistente" | null;
  dado: string | null;
  cuando: string | null;
  entonces: string | null;
  motivo: string | null;
  pasos: PasoAceptacion[];
}

export interface ResumenAceptacion {
  criterios: CriterioAceptacion[];
  cumplidos: number;
  no_cumplidos: number;
  no_verificables: number;
  no_ejecutados: number;
  tasa_cumplimiento: number;
  error: string | null;
  // Desde C1: llamadas al agente para obtener el plan, con sus reparaciones.
  intentos?: number;
  // Desde M5: el instrumento, si se midió con los criterios congelados del caso.
  congelados?: { caso: string; version: number; sha256: string } | null;
  // Desde M5: cumplidos sobre todos los criterios.
  tasa_aceptacion?: number;
}

/** Los criterios agrupados por historia, en orden. */
export function criteriosPorHistoria(criterios: CriterioAceptacion[]): [string, CriterioAceptacion[]][] {
  const grupos = new Map<string, CriterioAceptacion[]>();
  for (const criterio of [...criterios].sort((a, b) =>
    a.historia === b.historia ? a.criterio - b.criterio : a.historia.localeCompare(b.historia),
  )) {
    grupos.set(criterio.historia, [...(grupos.get(criterio.historia) ?? []), criterio]);
  }
  return [...grupos.entries()];
}

export type ConteoCriterios = Record<EstadoCriterio, number>;

/** Agrupa los criterios: primero los que fallan, aparte los cumplidos y los no verificables. */
export function ordenarAceptacion(criterios: CriterioAceptacion[]): {
  porHistoria: [string, ConteoCriterios][];
  fallan: CriterioAceptacion[];
  noVerificables: CriterioAceptacion[];
  cumplen: CriterioAceptacion[];
} {
  const vacio = (): ConteoCriterios => ({ cumple: 0, no_cumple: 0, no_verificable: 0, no_ejecutado: 0 });
  const porHistoria = criteriosPorHistoria(criterios).map(([historia, lista]): [string, ConteoCriterios] => {
    const conteo = vacio();
    for (const c of lista) conteo[c.estado] += 1;
    return [historia, conteo];
  });
  const ordenados = criteriosPorHistoria(criterios).flatMap(([, lista]) => lista);
  return {
    porHistoria,
    // Lo que no se cumple antes que lo que no llegó a ejecutarse.
    fallan: [
      ...ordenados.filter((c) => c.estado === "no_cumple"),
      ...ordenados.filter((c) => c.estado === "no_ejecutado"),
    ],
    noVerificables: ordenados.filter((c) => c.estado === "no_verificable"),
    cumplen: ordenados.filter((c) => c.estado === "cumple"),
  };
}

/** `✓ 2/2`, `✗ 1/2` o `—` para la columna del oráculo de una sonda. */
export function resumenPostcondiciones(postcondiciones: VerificacionPostcondicion[] | undefined): {
  cumplidas: number;
  evaluadas: number;
  incumple: boolean;
} {
  const evaluadas = (postcondiciones ?? []).filter((p) => p.cumple !== null);
  return {
    cumplidas: evaluadas.filter((p) => p.cumple).length,
    evaluadas: evaluadas.length,
    incumple: evaluadas.some((p) => p.cumple === false),
  };
}

export interface InformeDocker {
  veredicto: string;
  nivel_alcanzado: number;
  motivo: string;
  proyecto_compose: string;
  etapas: EtapaInforme[];
  sondas: SondaInforme[];
  metricas: MetricasInforme;
  atribucion_arranque: string | null;
  archivo_del_fallo_arranque: string | null;
  excepcion_arranque: string | null;
  segundos_totales: number;
  /** Desde R2-F3b: los criterios de aceptación del usuario, ejecutados. */
  aceptacion?: ResumenAceptacion | null;
  /** Desde C5: un rol no permitido por operación restringida debe recibir 403. */
  permisos?: PermisoProbado[];
  /** Desde M6d: cada táctica de los RNF, comprobada (null: no se pudo comprobar). */
  tacticas?: TacticaVerificada[];
  /** Desde M6g: el dueño de su registro envió una referencia ajena; debe quedar la propia. */
  duenos?: DuenoProbado[];
  /** OE4: peticiones aceptadas, alteradas como el negocio prohíbe; deben rechazarse. */
  negativas?: SondaNegativa[];
}

export interface SondaNegativa {
  familia: "valor_negativo" | "referencia_dada_de_baja" | "fecha_vencida" | "tope_acumulado" | "campo_derivado" | string;
  origen_pim: string;
  metodo: string;
  ruta: string;
  mutacion: string;
  codigo_obtenido: number | null;
  conforme: boolean;
  detalle: string;
}

export interface TacticaVerificada {
  rnf: string;
  tactica: string;
  realizacion: string;
  cumple: boolean | null;
  detalle: string;
}

export interface DuenoProbado {
  origen_pim: string;
  rol: string;
  entrada: string;
  codigo_obtenido: number | null;
  conforme: boolean;
  detalle: string;
}

export interface PermisoProbado {
  origen_pim: string;
  metodo: string;
  ruta: string;
  rol: string;
  codigo_obtenido: number | null;
  conforme: boolean;
}

/** Resumen de una línea de cada artefacto de modelo, para la cabecera de su pestaña. */
export function resumirArtefacto(capa: string, artefacto: ArtefactoJson): string {
  const n = (clave: string) => (Array.isArray(artefacto[clave]) ? (artefacto[clave] as unknown[]).length : 0);
  switch (capa) {
    case "REQUISITOS":
      return `${n("requisitos_funcionales")} funcionales · ${n("requisitos_no_funcionales")} no funcionales · ${n("preguntas")} dudas`;
    case "CIM":
      return `${n("glosario")} términos · ${n("actores")} actores · ${n("historias_usuario")} historias · ${n("reglas_negocio")} reglas`;
    case "PIM":
      return `${n("entidades")} entidades · ${n("relaciones")} relaciones · ${n("operaciones")} operaciones`;
    case "PSM":
      return `${String(artefacto.pila ?? "")} · ${n("tablas")} tablas · ${n("rutas")} rutas`;
    default:
      return "";
  }
}
