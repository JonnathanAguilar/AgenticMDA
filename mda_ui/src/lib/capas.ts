/** Presentación de cada capa: nombre, familia, grupo y color. */

import type { CSSProperties } from "react";

import { CAPAS, type Capa } from "./eventos";

export type Familia = "modelo" | "decision";

/** Grupos de las pestañas de una ejecución. */
export type Grupo = "modelos" | "decisiones" | "resultado";

export interface PresentacionCapa {
  familia: Familia;
  grupo: Grupo;
  /** Etiqueta corta: pestañas y chips. */
  corto: string;
  /** Nombre en la franja de capas. */
  nombre: string;
  /** Título de la tarjeta del artefacto. */
  titulo: string;
  /** Qué entra y qué sale; en una decisión, sobre qué decide. */
  transformacion: string;
  /** Color de identidad, como variable CSS (ver globals.css). */
  color: string;
  /** Paso en el eje MDA; las decisiones no lo tienen. */
  paso?: number;
  /** Capa que consume la decisión. */
  alimenta?: Capa;
}

export const PRESENTACION_CAPAS: Record<Capa, PresentacionCapa> = {
  REQUISITOS: {
    familia: "modelo",
    grupo: "modelos",
    corto: "Requisitos",
    nombre: "Requisitos",
    titulo: "Requisitos aprobados por el usuario",
    transformacion: "Lenguaje natural → lista de requisitos",
    color: "var(--capa-requisitos)",
    paso: 1,
  },
  CIM: {
    familia: "modelo",
    grupo: "modelos",
    corto: "CIM",
    nombre: "CIM · negocio",
    titulo: "CIM · Modelo del negocio sobre los requisitos aprobados",
    transformacion: "Requisitos → modelo del negocio (M2M)",
    color: "var(--capa-cim)",
    paso: 2,
  },
  PIM: {
    familia: "modelo",
    grupo: "modelos",
    corto: "PIM",
    nombre: "PIM · modelo lógico",
    titulo: "PIM · Modelo Independiente de la Plataforma",
    transformacion: "CIM → modelo lógico (M2M)",
    color: "var(--capa-pim)",
    paso: 3,
  },
  ARQ: {
    familia: "decision",
    grupo: "decisiones",
    corto: "Arquitectura",
    nombre: "Arquitectura",
    titulo: "Arquitectura · recomendación del agente y decisión del usuario",
    transformacion: "Decide el estilo arquitectónico a partir del PIM",
    color: "var(--decision)",
    alimenta: "PSM",
  },
  PSM: {
    familia: "modelo",
    grupo: "modelos",
    corto: "PSM",
    nombre: "PSM · plataforma",
    titulo: "PSM · Modelo Específico de la Plataforma",
    transformacion: "PIM + arquitectura + patrones → modelo de plataforma (M2M)",
    color: "var(--capa-psm)",
    paso: 4,
  },
  PATRONES: {
    familia: "decision",
    grupo: "decisiones",
    corto: "Patrones",
    nombre: "Patrones",
    titulo: "Patrones de diseño · recomendación del agente y decisión del usuario",
    transformacion: "Decide qué reglas de cálculo aislar con Strategy",
    color: "var(--decision)",
    // Desde M1 (ADR-039) es una marca sobre el PIM que aplica la transformación PIM → PSM:
    // el código la recibe dentro del PSM, no de esta capa.
    alimenta: "PSM",
  },
  CODE: {
    familia: "modelo",
    grupo: "resultado",
    corto: "Código",
    nombre: "Código",
    titulo: "Código generado (Model-to-Text)",
    transformacion: "PSM → código (M2T)",
    color: "var(--capa-code)",
    paso: 5,
  },
  DOCKER: {
    familia: "modelo",
    grupo: "resultado",
    corto: "Docker",
    nombre: "Docker · Macro-QA",
    titulo: "Macro-QA sobre el sistema en ejecución",
    transformacion: "Código → sistema en ejecución, probado",
    color: "var(--capa-docker)",
    paso: 6,
  },
};

export const GRUPOS: { grupo: Grupo; etiqueta: string }[] = [
  { grupo: "modelos", etiqueta: "Modelos MDA" },
  { grupo: "decisiones", etiqueta: "Decisiones" },
  { grupo: "resultado", etiqueta: "Resultado" },
];

/** Las capas de un grupo, en el orden del pipeline. */
export function capasDelGrupo(grupo: Grupo): Capa[] {
  return CAPAS.filter((c) => PRESENTACION_CAPAS[c].grupo === grupo);
}

export function esDecision(capa: Capa): boolean {
  return PRESENTACION_CAPAS[capa].familia === "decision";
}

/** Variable CSS `--capa` para que un elemento y sus hijos usen el color de la capa. */
export function estiloCapa(capa: Capa): CSSProperties {
  return { "--capa": PRESENTACION_CAPAS[capa].color } as CSSProperties;
}
