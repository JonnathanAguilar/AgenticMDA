/** Trazabilidad de cada requisito por las capas, enlazada por los identificadores del Micro-QA. */

import type { ArtefactoCodigo, CriterioAceptacion, InformeDocker, OrigenCuerpo, SondaInforme } from "./artefactos";
import type { Cim, HistoriaUsuario } from "./cim";
import type { CondicionPim, Entidad, Invariante, Operacion, Pim, Psm, Ruta } from "./modelo-visual";

export interface ArtefactosTraza {
  cim: Cim | null;
  pim: Pim | null;
  psm: Psm | null;
  code: ArtefactoCodigo | null;
  docker: InformeDocker | null;
}

/** Cómo terminó la cadena de un requisito o de una operación. */
export type EstadoTraza = "conforme" | "parcial" | "falla" | "sin_probar" | "incompleta";

export const ESTADOS_TRAZA: Record<EstadoTraza, { etiqueta: string; detalle: string }> = {
  conforme: { etiqueta: "Conforme", detalle: "todas sus rutas responden lo esperado" },
  parcial: {
    etiqueta: "Parcial",
    detalle: "sin fallos, pero alguna sonda fue rechazada por una regla verificada o no tuvo de qué depender",
  },
  falla: { etiqueta: "Falla", detalle: "alguna de sus rutas no respondió lo esperado" },
  sin_probar: { etiqueta: "Sin probar", detalle: "la Macro-QA no corrió o no probó sus rutas" },
  incompleta: { etiqueta: "Incompleta", detalle: "le falta una historia o una operación que la formalice" },
};

export interface OperacionTraza {
  operacion: Operacion;
  historias: string[];
  invariantes: Invariante[];
  rutas: Ruta[];
  cuerpo: OrigenCuerpo | null;
  sondas: SondaInforme[];
  estado: EstadoTraza;
}

export interface RequisitoTraza {
  identificador: string;
  enunciado: string;
  criterios: string[];
  historias: HistoriaUsuario[];
  /** Las citadas que el CIM no tiene (no debería pasar: lo impide el Micro-QA). */
  historiasPerdidas: string[];
  operaciones: OperacionTraza[];
  /** Los criterios de aceptación que comprueban este requisito (ver `comprueba`). */
  comprobaciones: CriterioAceptacion[];
  estado: EstadoTraza;
}

export interface CriterioTraza {
  clave: string;
  criterio: CriterioAceptacion;
  operaciones: OperacionTraza[];
  requisitos: string[];
}

export interface IndiceTraza {
  requisitos: RequisitoTraza[];
  criterios: CriterioTraza[];
  /** Si los criterios son los del dueño congelados por caso (CA-xx) o los del plan de la corrida. */
  criteriosDelDueno: boolean;
  operaciones: Map<string, OperacionTraza>;
  /** Hasta qué capa hay artefacto: lo que falta no se puede seguir. */
  hasta: { pim: boolean; psm: boolean; code: boolean; docker: boolean };
}

/** Lo que puede decir una sonda de su ruta. */
export function estadoDeSonda(sonda: SondaInforme): "conforme" | "parcial" | "falla" {
  if (sonda.clasificacion === "conforme") return "conforme";
  if (sonda.clasificacion === "sin_dependencia") return "parcial";
  if (sonda.clasificacion === "rechazo_regla" && sonda.traza_regla) return "parcial";
  return "falla";
}

/** El peor estado de una lista, con la cadena rota primero. */
export function peorEstado(estados: EstadoTraza[]): EstadoTraza {
  for (const estado of ["incompleta", "falla", "sin_probar", "parcial"] as const) {
    if (estados.includes(estado)) return estado;
  }
  return "conforme";
}

function estadoDeOperacion(sondas: SondaInforme[], hayDocker: boolean): EstadoTraza {
  if (!hayDocker || sondas.length === 0) return "sin_probar";
  return peorEstado(sondas.map(estadoDeSonda));
}

/** El texto de una condición del PIM y su OCL (texto suelto en los PIM anteriores a R1-F7). */
export function condicion(c: CondicionPim): { texto: string; ocl: string | null } {
  return typeof c === "string" ? { texto: c, ocl: null } : c;
}

/** Identificador legible de un criterio: el congelado (CA-04) o la historia y su número. */
export function claveDeCriterio(criterio: CriterioAceptacion): string {
  return esCongelado(criterio) ? criterio.historia : `${criterio.historia} · ${criterio.criterio}`;
}

/** Si el criterio es uno congelado del dueño (CA-04) y no el de una historia (HU-02 · 1). */
export function esCongelado(criterio: CriterioAceptacion): boolean {
  return /^CA-/.test(criterio.historia);
}

/** Operaciones que comprueba un criterio, sin contar el paso de preparación. */
export function operacionesComprobadas(criterio: CriterioAceptacion): string[] {
  const pasos = (criterio.pasos ?? []).map((p) => p.operacion);
  if (pasos.length <= 1) return pasos;
  return [...new Set(pasos.slice(1))];
}

export function indexar(artefactos: ArtefactosTraza): IndiceTraza {
  const { cim, pim, psm, code, docker } = artefactos;
  const historias = new Map((cim?.historias_usuario ?? []).map((h) => [h.identificador, h]));
  const entidades = new Map<string, Entidad>((pim?.entidades ?? []).map((e) => [e.identificador, e]));
  const cuerpos = new Map((code?.cuerpos ?? []).map((c) => [c.operacion, c.origen]));
  const criteriosDocker = docker?.aceptacion?.criterios ?? [];

  const operaciones = new Map<string, OperacionTraza>();
  const porHistoria = new Map<string, OperacionTraza[]>();
  for (const operacion of pim?.operaciones ?? []) {
    const otras = (operacion as Operacion & { otras_historias?: string[] }).otras_historias ?? [];
    const suyas = [operacion.origen_cim, ...otras].filter(Boolean);
    const sondas = (docker?.sondas ?? []).filter((s) => s.origen_pim === operacion.identificador);
    const traza: OperacionTraza = {
      operacion,
      historias: suyas,
      invariantes: entidades.get(operacion.entidad_propietaria)?.invariantes ?? [],
      rutas: (psm?.rutas ?? []).filter((r) => r.origen_pim === operacion.identificador),
      cuerpo: cuerpos.get(operacion.identificador) ?? null,
      sondas,
      estado: estadoDeOperacion(sondas, Boolean(docker)),
    };
    operaciones.set(operacion.identificador, traza);
    for (const historia of suyas) porHistoria.set(historia, [...(porHistoria.get(historia) ?? []), traza]);
  }

  const requisitos: RequisitoTraza[] = (cim?.requisitos_funcionales ?? []).map((rf) => {
    const citadas = rf.historias ?? [];
    const suyas = citadas.flatMap((h) => historias.get(h) ?? []);
    const ops = [...new Map(suyas.flatMap((h) => porHistoria.get(h.identificador) ?? []).map((o) => [o.operacion.identificador, o])).values()];
    const sinOperacion = suyas.some((h) => !(porHistoria.get(h.identificador)?.length));
    const estado: EstadoTraza =
      !pim ? "sin_probar" : suyas.length === 0 || sinOperacion ? "incompleta" : peorEstado(ops.map((o) => o.estado));
    const idsHistorias = new Set(suyas.map((h) => h.identificador));
    const idsOperaciones = new Set(ops.map((o) => o.operacion.identificador));
    const comprobaciones = criteriosDocker.filter((c) =>
      esCongelado(c) ? operacionesComprobadas(c).some((o) => idsOperaciones.has(o)) : idsHistorias.has(c.historia),
    );
    return {
      identificador: rf.identificador,
      enunciado: rf.enunciado,
      criterios: rf.criterios_aceptacion ?? [],
      historias: suyas,
      historiasPerdidas: citadas.filter((h) => !historias.has(h)),
      operaciones: ops,
      comprobaciones,
      estado,
    };
  });

  const criterios: CriterioTraza[] = criteriosDocker.map((criterio) => {
    const ops = [...new Set((criterio.pasos ?? []).map((p) => p.operacion))].flatMap((id) => operaciones.get(id) ?? []);
    return {
      clave: claveDeCriterio(criterio),
      criterio,
      operaciones: ops,
      // La relación inversa de `comprobaciones`: los requisitos que este criterio comprueba.
      requisitos: requisitos.filter((r) => r.comprobaciones.includes(criterio)).map((r) => r.identificador),
    };
  });

  return {
    requisitos,
    criterios,
    criteriosDelDueno: criteriosDocker.length > 0 && criteriosDocker.every(esCongelado),
    operaciones,
    hasta: { pim: Boolean(pim), psm: Boolean(psm), code: Boolean(code), docker: Boolean(docker) },
  };
}

/** Cuántos requisitos terminan en cada estado, para el resumen de la lista. */
export function conteoPorEstado(requisitos: RequisitoTraza[]): Record<EstadoTraza, number> {
  const conteo: Record<EstadoTraza, number> = { conforme: 0, parcial: 0, falla: 0, sin_probar: 0, incompleta: 0 };
  for (const r of requisitos) conteo[r.estado] += 1;
  return conteo;
}
