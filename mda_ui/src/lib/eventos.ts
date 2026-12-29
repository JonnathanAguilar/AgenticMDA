/** Reductor de la bitácora: eventos SSE -> estado de la vista (ADR-013, ADR-019). */

// Orden de ejecucion (ADR-039): ARQ y PATRONES marcan el PIM antes de derivar el PSM.
export const CAPAS = ["REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "PSM", "CODE", "DOCKER"] as const;
export type Capa = (typeof CAPAS)[number];

export type EstadoCapa =
  | "pendiente"
  | "generando"
  | "validando"
  | "rechazada"
  | "aprobada"
  | "en_revision"
  | "abortada"
  | "cancelada"
  // Copiada de la ejecución de origen al arrancar desde el CIM o el PIM: no se generó aquí.
  | "heredada";

export const EVENTOS_TERMINALES = [
  "ejecucion_completada",
  "ejecucion_fallida",
  "ejecucion_cancelada",
] as const;

/** Todos los tipos que la vista escucha en el `EventSource`. */
export const TIPOS_DE_EVENTO = [
  "ejecucion_iniciada",
  "capa_iniciada",
  "intento_reparacion",
  "generacion_terminada",
  "validacion_fallida",
  "capa_completada",
  "etapa_macro_qa",
  "log_macro_qa",
  "revision_solicitada",
  "revision_resuelta",
  ...EVENTOS_TERMINALES,
] as const;

/** Decisiones del revisor humano, en el orden en que se muestran. */
export const DECISIONES_REVISION = ["aprobar", "editar", "regenerar"] as const;
export type DecisionRevision = (typeof DECISIONES_REVISION)[number];

/** La ronda de la Macro-QA que devolvió cuerpos del LLM al CODE (M4). */
export interface ReparacionEnEjecucion {
  ronda: number;
  rutas: number;
  conformes: number;
  operaciones: string[];
}

export interface RevisionEnCurso {
  capa: Capa;
  intento: number;
  regeneraciones: number;
  /** Errores de la última edición rechazada por el Micro-QA, si la hubo. */
  errores: string | null;
  /** El CODE vuelve a revisarse porque la Macro-QA devolvió cuerpos que fallaban. */
  reparacion?: ReparacionEnEjecucion | null;
}

export interface EventoPipeline {
  id: string;
  type: string;
  layer: Capa | null;
  attempt: number | null;
  timestamp: string;
  detail: Record<string, unknown>;
}

export interface InfoCapa {
  estado: EstadoCapa;
  intentos: number;
  tokens: number;
  segundos: number;
  /** Último rechazo del Micro-QA o error de transporte. */
  ultimoError?: string;
}

/** Cada nueva pasada de la Macro-QA (reparación o regeneración) repite las etapas: el intento las separa. */
export interface EtapaDocker {
  nombre: string;
  exito: boolean;
  segundos: number;
  intento: number;
}

export interface LineaLog {
  etapa: string;
  linea: string;
  intento: number;
}

export interface EstadoEjecucion {
  capas: Record<Capa, InfoCapa>;
  /** Eventos significativos, en orden. Los lotes de log van aparte. */
  bitacora: EventoPipeline[];
  logs: LineaLog[];
  etapasDocker: EtapaDocker[];
  /** Nodo del grafo que está trabajando, para resaltarlo en el diagrama. */
  nodoActivo: string | null;
  terminal: EventoPipeline | null;
  /** Identificador del último evento aplicado: evita duplicados al reconectar. */
  ultimoId: string | null;
  /** Capa que espera la decisión del revisor humano, o null. */
  revision: RevisionEnCurso | null;
  /** Versión del artefacto por capa, parte de la clave de su consulta. */
  versionArtefacto: Record<Capa, number>;
}

/** Tope de líneas de log retenidas en memoria del navegador. */
export const MAXIMO_LINEAS_LOG = 5000;

export function estadoInicial(): EstadoEjecucion {
  const capas = Object.fromEntries(
    CAPAS.map((c) => [c, { estado: "pendiente", intentos: 0, tokens: 0, segundos: 0 }]),
  ) as Record<Capa, InfoCapa>;
  return {
    capas,
    bitacora: [],
    logs: [],
    etapasDocker: [],
    nodoActivo: null,
    terminal: null,
    ultimoId: null,
    revision: null,
    versionArtefacto: Object.fromEntries(CAPAS.map((c) => [c, 0])) as Record<Capa, number>,
  };
}

function nuevaVersion(estado: EstadoEjecucion, capa: Capa): Record<Capa, number> {
  return { ...estado.versionArtefacto, [capa]: estado.versionArtefacto[capa] + 1 };
}

export function esTerminal(tipo: string): boolean {
  return (EVENTOS_TERMINALES as readonly string[]).includes(tipo);
}

function nodo(capa: Capa, sufijo: "agente" | "qa" | "revision"): string {
  return `${capa.toLowerCase()}_${sufijo}`;
}

function conCapa(
  estado: EstadoEjecucion,
  capa: Capa,
  cambios: Partial<InfoCapa>,
): Record<Capa, InfoCapa> {
  return { ...estado.capas, [capa]: { ...estado.capas[capa], ...cambios } };
}

function reparacionDe(valor: unknown): ReparacionEnEjecucion | null {
  if (!valor || typeof valor !== "object") return null;
  const r = valor as Record<string, unknown>;
  return {
    ronda: numero(r.ronda),
    rutas: numero(r.rutas),
    conformes: numero(r.conformes),
    operaciones: Array.isArray(r.operaciones) ? r.operaciones.map(String) : [],
  };
}

function numero(valor: unknown): number {
  return typeof valor === "number" && Number.isFinite(valor) ? valor : 0;
}

/** Aplica un evento; ignora los ya aplicados (ObjectId crecientes). */
export function reducir(estado: EstadoEjecucion, evento: EventoPipeline): EstadoEjecucion {
  if (estado.ultimoId !== null && evento.id <= estado.ultimoId) {
    return estado;
  }
  const base = { ...estado, ultimoId: evento.id };
  const capa = evento.layer;
  const d = evento.detail ?? {};

  if (evento.type === "log_macro_qa") {
    const etapa = String(d.etapa ?? "");
    const intento = evento.attempt ?? 1;
    const nuevas = ((d.lineas as string[] | undefined) ?? []).map((linea) => ({ etapa, linea, intento }));
    return { ...base, logs: [...estado.logs, ...nuevas].slice(-MAXIMO_LINEAS_LOG) };
  }

  const conBitacora = { ...base, bitacora: [...estado.bitacora, evento] };

  switch (evento.type) {
    case "capa_iniciada":
    case "intento_reparacion":
      if (!capa) return conBitacora;
      return {
        ...conBitacora,
        capas: conCapa(estado, capa, { estado: "generando", intentos: evento.attempt ?? 1 }),
        nodoActivo: nodo(capa, "agente"),
      };

    case "generacion_terminada":
      if (!capa) return conBitacora;
      return {
        ...conBitacora,
        capas: conCapa(estado, capa, {
          estado: "validando",
          tokens: estado.capas[capa].tokens + numero((d.tokens as Record<string, unknown>)?.total),
          segundos: estado.capas[capa].segundos + numero(d.segundos),
          ...(d.error_transporte ? { ultimoError: String(d.error_transporte) } : {}),
        }),
        nodoActivo: nodo(capa, "qa"),
      };

    case "validacion_fallida":
      if (!capa) return conBitacora;
      return {
        ...conBitacora,
        capas: conCapa(estado, capa, { estado: "rechazada", ultimoError: String(d.errores ?? "") }),
      };

    case "capa_completada":
      if (!capa) return conBitacora;
      return {
        ...conBitacora,
        capas: conCapa(estado, capa, { estado: "aprobada", intentos: evento.attempt ?? 1 }),
        nodoActivo: null,
        versionArtefacto: nuevaVersion(estado, capa),
      };

    case "revision_solicitada":
      if (!capa) return conBitacora;
      return {
        ...conBitacora,
        capas: conCapa(estado, capa, { estado: "en_revision" }),
        nodoActivo: nodo(capa, "revision"),
        revision: {
          capa,
          intento: numero(d.intento) || (evento.attempt ?? 1),
          regeneraciones: numero(d.regeneraciones),
          errores: typeof d.errores === "string" && d.errores ? d.errores : null,
          reparacion: reparacionDe(d.reparacion),
        },
      };

    case "revision_resuelta": {
      if (!capa) return conBitacora;
      const decision = d.decision as DecisionRevision | undefined;
      return {
        ...conBitacora,
        revision: null,
        nodoActivo: null,
        // Regenerar deja la capa como estaba hasta que el agente empiece de nuevo.
        capas:
          decision === "regenerar" ? estado.capas : conCapa(estado, capa, { estado: "aprobada" }),
        versionArtefacto:
          decision === "editar" ? nuevaVersion(estado, capa) : estado.versionArtefacto,
      };
    }

    case "etapa_macro_qa":
      return {
        ...conBitacora,
        etapasDocker: [
          ...estado.etapasDocker,
          {
            nombre: String(d.nombre),
            exito: Boolean(d.exito),
            segundos: numero(d.segundos),
            intento: evento.attempt ?? 1,
          },
        ],
        nodoActivo: "docker_agente",
      };

    case "ejecucion_completada":
      return { ...conBitacora, terminal: evento, nodoActivo: "finalizar" };

    case "ejecucion_fallida":
      return {
        ...conBitacora,
        terminal: evento,
        nodoActivo: "abortar",
        capas: capa ? conCapa(estado, capa, { estado: "abortada" }) : estado.capas,
      };

    case "ejecucion_cancelada":
      return {
        ...conBitacora,
        terminal: evento,
        nodoActivo: null,
        revision: null,
        capas:
          capa && estado.capas[capa].estado !== "aprobada"
            ? conCapa(estado, capa, { estado: "cancelada" })
            : estado.capas,
      };

    default:
      return conBitacora;
  }
}

/** Texto breve de un evento para la bitácora. */
export function describir(evento: EventoPipeline): string {
  const d = evento.detail ?? {};
  const capa = evento.layer ?? "";
  switch (evento.type) {
    case "ejecucion_iniciada":
      return `Ejecución iniciada (${String(d.modelo ?? "motor")})`;
    case "capa_iniciada":
      return `${capa}: generando (intento ${evento.attempt})`;
    case "intento_reparacion":
      return d.origen === "revision_humana"
        ? `${capa}: regenerando a pedido del revisor, intento ${evento.attempt}`
        : d.origen === "ejecucion"
          ? `${capa}: reparando los cuerpos que fallaron en ejecución (Macro-QA), intento ${evento.attempt}`
          : d.con_comentario_revisor
          ? `${capa}: reparación que conserva los pedidos del revisor, intento ${evento.attempt}`
          : `${capa}: reparación, intento ${evento.attempt}`;
    case "revision_solicitada":
      return d.errores
        ? `${capa}: la edición no superó el Micro-QA; esperando otra decisión`
        : `${capa}: esperando la revisión humana`;
    case "revision_resuelta": {
      const acciones: Record<string, string> = {
        aprobar: "aprobada por el revisor",
        editar: `editada por el revisor (${numero(d.total_cambios)} cambios)`,
        regenerar: d.partio_de_edicion
          ? `el revisor editó (${numero(d.total_cambios)} cambios) y pidió regenerar desde su versión`
          : "el revisor pidió regenerar",
      };
      const comentario = d.comentario ? `: «${String(d.comentario)}»` : "";
      return `${capa}: ${acciones[String(d.decision)] ?? String(d.decision)}${comentario}`;
    }
    case "generacion_terminada": {
      if (d.error_transporte) return `${capa}: fallo de transporte: ${String(d.error_transporte)}`;
      const tokens = numero((d.tokens as Record<string, unknown>)?.total);
      const archivos = d.archivos !== undefined ? `, ${numero(d.archivos)} archivos` : "";
      return `${capa}: generación terminada en ${numero(d.segundos).toFixed(1)} s, ${tokens} tokens${archivos}`;
    }
    case "validacion_fallida":
      return `${capa}: el Micro-QA rechazó el intento ${evento.attempt}`;
    case "capa_completada":
      return `${capa}: aprobada${d.reparado ? " tras reparación" : ""}`;
    case "etapa_macro_qa":
      return `DOCKER: ${String(d.nombre)} ${d.exito ? "correcta" : "FALLIDA"} (${numero(d.segundos).toFixed(1)} s)`;
    case "ejecucion_completada": {
      const mq = d.macro_qa as { veredicto?: string; nivel?: number } | undefined;
      return `Ejecución completada${mq ? ` · Macro-QA: ${mq.veredicto}, nivel ${mq.nivel}` : ""}`;
    }
    case "ejecucion_fallida":
      return `Ejecución terminada sin éxito: ${String(d.motivo ?? "")} (${String(d.clasificacion ?? "")})`;
    case "ejecucion_cancelada":
      return "Ejecución cancelada";
    default:
      return evento.type;
  }
}
