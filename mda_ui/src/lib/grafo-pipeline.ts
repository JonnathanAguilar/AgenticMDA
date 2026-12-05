/** El grafo de LangGraph (`GET /graph`) interpretado y acomodado como pipeline. */

import { esDecision, PRESENTACION_CAPAS } from "./capas";
import { CAPAS, type Capa } from "./eventos";

export interface GrafoBackend {
  nodos: string[];
  aristas: { origen: string; destino: string; etiqueta?: string | null }[];
}

export type TipoBloque = "capa" | "inicio" | "fin" | "finalizar" | "abortar" | "otro";
export type Carril = "principal" | "decision" | "aborto";
export type Rol = "agente" | "qa";

export interface Bloque {
  id: string;
  tipo: TipoBloque;
  carril: Carril;
  capa?: Capa;
  /** Nodos del grafo que contiene: el agente y el QA de una capa, o él mismo. */
  nodos: string[];
}

/**
 * `interna`: del agente a su QA. `reparar`: del QA a su agente. `avanzar`: de un
 * bloque al siguiente. `abortar`: hacia `abortar` y de él al final.
 */
export type TipoArista = "interna" | "reparar" | "avanzar" | "abortar";

export interface AristaPipeline {
  id: string;
  /** Nodo del grafo de origen y de destino, tal como los nombra el backend. */
  origen: string;
  destino: string;
  bloqueOrigen: string;
  bloqueDestino: string;
  tipo: TipoArista;
}

export interface ModeloPipeline {
  bloques: Bloque[];
  aristas: AristaPipeline[];
  /** Bloque de cada nodo del grafo. */
  bloqueDe: Map<string, string>;
  /** Capas con bucle de reparación (la Macro-QA de Docker no lo tiene). */
  conReparacion: Set<Capa>;
}

const ESPECIALES: Record<string, TipoBloque> = {
  __start__: "inicio",
  __end__: "fin",
  finalizar: "finalizar",
  abortar: "abortar",
};

/** `pim_qa` → `{ capa: "PIM", rol: "qa" }`; `null` si no es nodo de una capa. */
export function nodoDeCapa(nodo: string): { capa: Capa; rol: Rol } | null {
  const m = /^([a-z]+)_(agente|qa)$/.exec(nodo);
  if (!m) return null;
  const capa = CAPAS.find((c) => c.toLowerCase() === m[1]);
  return capa ? { capa, rol: m[2] as Rol } : null;
}

export function interpretarGrafo(grafo: GrafoBackend): ModeloPipeline {
  const bloques = new Map<string, Bloque>();
  const bloqueDe = new Map<string, string>();

  for (const nodo of grafo.nodos) {
    const deCapa = nodoDeCapa(nodo);
    if (deCapa) {
      const { capa } = deCapa;
      const bloque = bloques.get(capa) ?? {
        id: capa,
        tipo: "capa" as const,
        carril: esDecision(capa) ? ("decision" as const) : ("principal" as const),
        capa,
        nodos: [],
      };
      bloque.nodos.push(nodo);
      bloques.set(capa, bloque);
      bloqueDe.set(nodo, capa);
    } else {
      const tipo = ESPECIALES[nodo] ?? "otro";
      bloques.set(nodo, { id: nodo, tipo, carril: tipo === "abortar" ? "aborto" : "principal", nodos: [nodo] });
      bloqueDe.set(nodo, nodo);
    }
  }

  const conReparacion = new Set<Capa>();
  const aristas: AristaPipeline[] = grafo.aristas
    .filter((a) => bloqueDe.has(a.origen) && bloqueDe.has(a.destino))
    .map((a, i) => {
      const bloqueOrigen = bloqueDe.get(a.origen)!;
      const bloqueDestino = bloqueDe.get(a.destino)!;
      let tipo: TipoArista;
      if (a.destino === "abortar" || a.origen === "abortar") tipo = "abortar";
      else if (bloqueOrigen === bloqueDestino) {
        tipo = nodoDeCapa(a.origen)?.rol === "qa" ? "reparar" : "interna";
        if (tipo === "reparar") conReparacion.add(bloqueOrigen as Capa);
      } else tipo = "avanzar";
      return { id: `${a.origen}->${a.destino}-${i}`, origen: a.origen, destino: a.destino, bloqueOrigen, bloqueDestino, tipo };
    });

  return { bloques: [...bloques.values()], aristas, bloqueDe, conReparacion };
}

/** Orden de los bloques: camino más largo por las aristas `avanzar`. */
export function ordenarBloques(modelo: ModeloPipeline): Map<string, number> {
  const ids = modelo.bloques.map((b) => b.id);
  const entradas = new Map(ids.map((id) => [id, [] as string[]]));
  for (const a of modelo.aristas) {
    if (a.tipo === "avanzar") entradas.get(a.bloqueDestino)!.push(a.bloqueOrigen);
  }
  const nivel = new Map<string, number>();
  const visitando = new Set<string>();
  const calcular = (id: string): number => {
    if (nivel.has(id)) return nivel.get(id)!;
    // Un ciclo inesperado no debe colgar la interfaz: se corta ahí.
    if (visitando.has(id)) return 0;
    visitando.add(id);
    const previos = entradas.get(id) ?? [];
    const valor = previos.length ? Math.max(...previos.map(calcular)) + 1 : 0;
    visitando.delete(id);
    nivel.set(id, valor);
    return valor;
  };
  ids.forEach(calcular);
  return nivel;
}

// --------------------------------------------------------------------------
// Acomodo
// --------------------------------------------------------------------------

// Compacto a propósito: los nueve bloques del carril principal deben leerse a la vez.
export const GRUPO = { ancho: 232, alto: 132 };
export const HIJO = { ancho: 96, alto: 38, y: 56, margen: 12 };
const TAMANO: Record<Exclude<TipoBloque, "capa">, { ancho: number; alto: number }> = {
  inicio: { ancho: 104, alto: 44 },
  fin: { ancho: 40, alto: 40 },
  finalizar: { ancho: 104, alto: 40 },
  abortar: { ancho: 104, alto: 40 },
  otro: { ancho: 120, alto: 40 },
};
const HUECO = 44;
const ENTRE_CARRILES = 80;

/** Medidas de un acomodo: el normal, con los nodos internos, o el compacto. */
export interface Medidas {
  grupo: { ancho: number; alto: number };
  hueco: number;
  entreCarriles: number;
  tamano: Record<Exclude<TipoBloque, "capa">, { ancho: number; alto: number }>;
  /** Solo las capas: sin el texto de entrada, el fin ni el aborto. */
  soloCapas: boolean;
}

export const MEDIDAS: Medidas = {
  grupo: GRUPO,
  hueco: HUECO,
  entreCarriles: ENTRE_CARRILES,
  tamano: TAMANO,
  soloCapas: false,
};

/** Medidas del grafo compacto: solo las capas con su estado. */
export const MEDIDAS_COMPACTAS: Medidas = {
  grupo: { ancho: 156, alto: 58 },
  hueco: 30,
  entreCarriles: 40,
  tamano: {
    inicio: { ancho: 100, alto: 34 },
    fin: { ancho: 30, alto: 30 },
    finalizar: { ancho: 88, alto: 34 },
    abortar: { ancho: 88, alto: 34 },
    otro: { ancho: 100, alto: 34 },
  },
  soloCapas: true,
};

function yCarril(carril: Carril, m: Medidas): number {
  if (carril === "decision") return 0;
  if (carril === "principal") return m.grupo.alto + m.entreCarriles;
  return 2 * (m.grupo.alto + m.entreCarriles) - 10;
}

export interface Caja {
  x: number;
  y: number;
  ancho: number;
  alto: number;
}

export function tamanoDe(bloque: Bloque, m: Medidas = MEDIDAS): { ancho: number; alto: number } {
  return bloque.tipo === "capa" ? m.grupo : m.tamano[bloque.tipo];
}

/** Posición de cada hijo dentro de su grupo, relativa al grupo. */
export function posicionHijo(rol: Rol): { x: number; y: number } {
  return {
    x: rol === "agente" ? HIJO.margen : GRUPO.ancho - HIJO.margen - HIJO.ancho,
    y: HIJO.y,
  };
}

/** Caja de cada bloque: carril principal, decisiones encima y `abortar` debajo. */
export function acomodarPipeline(modelo: ModeloPipeline, m: Medidas = MEDIDAS): Map<string, Caja> {
  const orden = ordenarBloques(modelo);
  const porOrden = (a: Bloque, b: Bloque) => (orden.get(a.id) ?? 0) - (orden.get(b.id) ?? 0);
  const cajas = new Map<string, Caja>();

  const centrarEnCarril = (bloque: Bloque, x: number): Caja => {
    const { ancho, alto } = tamanoDe(bloque, m);
    const altoCarril = bloque.carril === "aborto" ? alto : m.grupo.alto;
    return { x, y: yCarril(bloque.carril, m) + (altoCarril - alto) / 2, ancho, alto };
  };

  const visibles = modelo.bloques.filter((b) => !m.soloCapas || b.tipo === "capa");
  let x = 0;
  for (const bloque of visibles.filter((b) => b.carril === "principal").sort(porOrden)) {
    const caja = centrarEnCarril(bloque, x);
    cajas.set(bloque.id, caja);
    x += caja.ancho + m.hueco;
  }
  const anchoTotal = Math.max(x - m.hueco, 0);

  const centro = (id: string | undefined) => {
    const c = id ? cajas.get(id) : undefined;
    return c ? c.x + c.ancho / 2 : undefined;
  };
  let finDecisionAnterior = -Infinity;
  for (const bloque of visibles.filter((b) => b.carril === "decision").sort(porOrden)) {
    const desde = modelo.aristas.find((a) => a.tipo === "avanzar" && a.bloqueDestino === bloque.id)?.bloqueOrigen;
    const hacia = modelo.aristas.find((a) => a.tipo === "avanzar" && a.bloqueOrigen === bloque.id)?.bloqueDestino;
    const a = centro(desde);
    const b = centro(hacia);
    const medio = a !== undefined && b !== undefined ? (a + b) / 2 : (a ?? b ?? anchoTotal / 2);
    // Dos decisiones seguidas no se superponen: la segunda se corre a la derecha.
    const xDecision = Math.max(medio - m.grupo.ancho / 2, finDecisionAnterior + m.hueco / 2);
    cajas.set(bloque.id, centrarEnCarril(bloque, xDecision));
    finDecisionAnterior = xDecision + m.grupo.ancho;
  }

  for (const bloque of visibles.filter((b) => b.carril === "aborto")) {
    const { ancho } = tamanoDe(bloque, m);
    cajas.set(bloque.id, centrarEnCarril(bloque, anchoTotal / 2 - ancho / 2));
  }
  return cajas;
}

// --------------------------------------------------------------------------
// Recorrido explicado
// --------------------------------------------------------------------------

export interface PasoExplicacion {
  bloque: string;
  titulo: string;
  texto: string;
}

/** El pipeline contado bloque a bloque, en el orden del flujo. */
export function pasosExplicacion(modelo: ModeloPipeline, humana: boolean): PasoExplicacion[] {
  const orden = ordenarBloques(modelo);
  const revision = humana
    ? " Con revisión humana, el pipeline se detiene aquí hasta que apruebes, edites o pidas regenerar."
    : "";
  const pasos = [...modelo.bloques]
    .filter((b) => b.tipo !== "fin" && b.tipo !== "abortar")
    .sort((a, b) => (orden.get(a.id) ?? 0) - (orden.get(b.id) ?? 0))
    .map((b): PasoExplicacion => {
      if (b.tipo === "inicio")
        return {
          bloque: b.id,
          titulo: "Entrada",
          texto:
            "Describes tu negocio en lenguaje natural. Ese texto es lo único que recibe el pipeline; " +
            "todo lo demás se deriva de él, capa a capa.",
        };
      if (b.tipo === "finalizar")
        return {
          bloque: b.id,
          titulo: "Fin",
          texto: "Todas las capas aprobadas y el sistema generado probado en ejecución.",
        };
      if (b.tipo !== "capa" || !b.capa) return { bloque: b.id, titulo: b.id, texto: "Nodo del grafo." };

      const p = PRESENTACION_CAPAS[b.capa];
      if (p.familia === "decision")
        return {
          bloque: b.id,
          titulo: `${p.nombre} · agente de decisión`,
          texto:
            `${p.transformacion}. No transforma el modelo: recomienda una opción y la argumenta; ` +
            `tú la aceptas o eliges otra, y ${PRESENTACION_CAPAS[p.alimenta!].corto} usa lo decidido.` +
            revision,
        };
      const qa = modelo.conReparacion.has(b.capa)
        ? " El Micro-QA valida el artefacto contra su esquema y sus reglas; si lo rechaza, el agente lo repara con los errores como guía."
        : " La Macro-QA construye el sistema en Docker y lo prueba de punta a punta; aquí no hay reparación automática.";
      return { bloque: b.id, titulo: `${p.paso} · ${p.nombre}`, texto: `${p.transformacion}.${qa}${revision}` };
    });

  if (modelo.bloques.some((b) => b.tipo === "abortar"))
    pasos.push({
      bloque: "abortar",
      titulo: "Abortar",
      texto:
        "Si un QA agota sus intentos de reparación, la ejecución termina aquí sin pasar a la capa " +
        "siguiente. Activa «Caminos de aborto» para ver de dónde puede llegar.",
    });
  return pasos;
}
