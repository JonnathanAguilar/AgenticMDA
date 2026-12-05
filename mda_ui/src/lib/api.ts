/** Cliente de la API; los tipos se generan del OpenAPI (`pnpm gen:api`). */

import type { components } from "./api-schema";
import type { HiloChat, HiloUnico } from "./chat";
import type { Capa } from "./eventos";
import type { Resultados } from "./resultados";

type Esquemas = components["schemas"];

export type EjecucionResumen = Esquemas["EjecucionResumen"];
export type ResumenEjecucion = Esquemas["ResumenEjecucion"];
export type EjecucionLanzada = Esquemas["EjecucionLanzada"];
export type Grafo = Esquemas["Grafo"];
export type PeticionEjecucion = Esquemas["PeticionEjecucion"];
export type CasoResumen = Esquemas["CasoResumen"];
export type CasoDetalle = Esquemas["CasoDetalle"];
export type VersionCaso = Esquemas["VersionCaso"];
export type PeticionCrearCaso = Esquemas["PeticionCrearCaso"];
export type PeticionGuardarCaso = Esquemas["PeticionGuardarCaso"];
export type ReferenciaResumen = Esquemas["ReferenciaResumen"];
export type ReferenciaDetalle = Esquemas["ReferenciaDetalle"];
export type ValidacionCapa = Esquemas["ValidacionCapa"];
export type PromptResumen = Esquemas["PromptResumen"];
export type PromptDetalle = Esquemas["PromptDetalle"];
export type VersionPrompt = Esquemas["VersionPrompt"];
export type HistorialPrompts = Esquemas["HistorialPrompts"];
export type VistaPreviaPrompt = Esquemas["VistaPreviaPrompt"];
export type PeticionVistaPrevia = Esquemas["PeticionVistaPrevia"];
export type RevisionPendiente = Esquemas["RevisionPendiente"];
export type PeticionRevision = Esquemas["PeticionRevision"];
export type ResultadoValidacion = Esquemas["ResultadoValidacion"];

/**
 * El navegador habla directamente con FastAPI, sin pasar por Next: un proxy o la
 * compresión pueden acumular el stream SSE en búfer (ADR-014).
 */
export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(
  /\/$/,
  "",
);

export class ErrorApi extends Error {
  constructor(
    readonly estado: number,
    mensaje: string,
  ) {
    super(mensaje);
    this.name = "ErrorApi";
  }
}

async function pedir<T>(ruta: string, init?: RequestInit): Promise<T> {
  let respuesta: Response;
  try {
    respuesta = await fetch(`${API_URL}${ruta}`, init);
  } catch {
    throw new ErrorApi(0, `No se pudo contactar la API en ${API_URL}. ¿Está corriendo uvicorn?`);
  }
  if (!respuesta.ok) {
    let detalle = respuesta.statusText;
    try {
      const cuerpo = await respuesta.json();
      detalle = typeof cuerpo.detail === "string" ? cuerpo.detail : JSON.stringify(cuerpo.detail);
    } catch {
      // cuerpo no JSON: se conserva el texto de estado
    }
    throw new ErrorApi(respuesta.status, detalle);
  }
  if (respuesta.status === 204) return undefined as T;
  return (await respuesta.json()) as T;
}

const JSON_ = { "Content-Type": "application/json" };
const caso = (nombre: string) => `/corpus/${encodeURIComponent(nombre)}`;
const prompt = (agente: string) => `/prompts/${encodeURIComponent(agente)}`;
const referencia = (nombre: string, version: string) =>
  `/referencias/${encodeURIComponent(nombre)}/${encodeURIComponent(version)}`;

export const api = {
  listarEjecuciones: (limite = 20) =>
    pedir<{ runs: EjecucionResumen[] }>(`/runs?limit=${limite}`).then((r) => r.runs),

  obtenerEjecucion: (runId: string) =>
    pedir<ResumenEjecucion>(`/runs/${encodeURIComponent(runId)}`),

  artefacto: <T>(runId: string, capa: Capa) =>
    pedir<T>(`/runs/${encodeURIComponent(runId)}/artifacts/${capa}`),

  lanzar: (peticion: PeticionEjecucion) =>
    pedir<EjecucionLanzada>("/runs", {
      method: "POST",
      headers: JSON_,
      body: JSON.stringify(peticion),
    }),

  /** Revisión humana pendiente (ADR-019), con el artefacto vigente y el original. */
  revision: (runId: string) =>
    pedir<RevisionPendiente>(`/runs/${encodeURIComponent(runId)}/revision`),

  /** Aprueba, edita o pide regenerar; la API valida una edición antes de reanudar. */
  decidirRevision: (runId: string, peticion: PeticionRevision) =>
    pedir<{ run_id: string; capa: string; decision: string }>(
      `/runs/${encodeURIComponent(runId)}/revision`,
      { method: "POST", headers: JSON_, body: JSON.stringify(peticion) },
    ),

  /** Hilo del chat de refinamiento de una capa (C4). */
  chat: (runId: string, capa: Capa) =>
    pedir<HiloChat>(`/runs/${encodeURIComponent(runId)}/chat/${capa}`),

  /** Un turno del chat: la respuesta del agente y, si la hay, su propuesta validada. */
  enviarChat: (runId: string, capa: Capa, mensaje: string) =>
    pedir<HiloChat>(`/runs/${encodeURIComponent(runId)}/chat/${capa}`, {
      method: "POST",
      headers: JSON_,
      body: JSON.stringify({ mensaje }),
    }),

  /** El chat único de la ejecución (M6f): todas las capas y las decisiones narradas. */
  chatUnico: (runId: string) => pedir<HiloUnico>(`/runs/${encodeURIComponent(runId)}/chat`),

  /**
   * Ejecución nueva que arranca en el PSM con el PIM de esta, editado o no (M6e). Los
   * renombres se propagan solos y los cuerpos de contrato intacto se reutilizan.
   */
  lanzarDesdePim: (runId: string, pim?: Record<string, unknown> | null, revisionHumana = false) =>
    pedir<EjecucionLanzada>(`/runs/${encodeURIComponent(runId)}/desde-pim`, {
      method: "POST",
      headers: JSON_,
      body: JSON.stringify({ ...(pim ? { pim } : {}), revision_humana: revisionHumana }),
    }),

  /**
   * Ejecución nueva que arranca en el PIM con el CIM aprobado de esta (C4). Con revisión
   * humana el PIM se detiene para el revisor y su chat corrige las operaciones (ADR-057).
   */
  lanzarDesdeCim: (runId: string, revisionHumana = false) =>
    pedir<EjecucionLanzada>(`/runs/${encodeURIComponent(runId)}/desde-cim`, {
      method: "POST",
      headers: JSON_,
      body: JSON.stringify({ revision_humana: revisionHumana }),
    }),

  /** Aplica el Micro-QA de la capa a una edición, sin reanudar la ejecución. */
  validarEdicion: (runId: string, capa: Capa, artefacto: Record<string, unknown>) =>
    pedir<ResultadoValidacion>(`/runs/${encodeURIComponent(runId)}/validar/${capa}`, {
      method: "POST",
      headers: JSON_,
      body: JSON.stringify({ artefacto }),
    }),

  cancelar: (runId: string) =>
    pedir<{ run_id: string; estado: string }>(`/runs/${encodeURIComponent(runId)}/cancel`, {
      method: "POST",
    }),

  corpus: () => pedir<{ casos: CasoResumen[] }>("/corpus").then((r) => r.casos),

  caso: (nombre: string, version?: number) =>
    pedir<CasoDetalle>(version ? `${caso(nombre)}?version=${version}` : caso(nombre)),

  versiones: (nombre: string) =>
    pedir<{ versiones: VersionCaso[] }>(`${caso(nombre)}/versiones`).then((r) => r.versiones),

  crearCaso: (peticion: PeticionCrearCaso) =>
    pedir<CasoDetalle>("/corpus", { method: "POST", headers: JSON_, body: JSON.stringify(peticion) }),

  guardarCaso: (nombre: string, peticion: PeticionGuardarCaso) =>
    pedir<CasoDetalle>(caso(nombre), {
      method: "PUT",
      headers: JSON_,
      body: JSON.stringify(peticion),
    }),

  eliminarCaso: (nombre: string) => pedir<void>(caso(nombre), { method: "DELETE" }),

  referencias: () =>
    pedir<{ referencias: ReferenciaResumen[] }>("/referencias").then((r) => r.referencias),

  referencia: (nombre: string, version: string) =>
    pedir<ReferenciaDetalle>(referencia(nombre, version)),

  guardarCapaReferencia: (
    nombre: string,
    version: string,
    capa: string,
    artefacto: Record<string, unknown>,
  ) =>
    pedir<ReferenciaDetalle>(`${referencia(nombre, version)}/${capa.toLowerCase()}`, {
      method: "PUT",
      headers: JSON_,
      body: JSON.stringify({ artefacto }),
    }),

  guardarSinonimos: (nombre: string, version: string, alias: Record<string, string>) =>
    pedir<ReferenciaDetalle>(`${referencia(nombre, version)}/sinonimos`, {
      method: "PUT",
      headers: JSON_,
      body: JSON.stringify({ alias }),
    }),

  congelarReferencia: (
    nombre: string,
    version: string,
    datos: { redactor?: string | null; corpus?: Record<string, unknown> | null },
  ) =>
    pedir<ReferenciaDetalle>(`${referencia(nombre, version)}/congelar`, {
      method: "POST",
      headers: JSON_,
      body: JSON.stringify(datos),
    }),

  grafo: () => pedir<Grafo>("/graph"),

  /** Regresión por fase, OE3 y trazabilidad, consolidados sin LLM (`consolidar_resultados.py`). */
  resultados: () => pedir<Resultados>("/resultados"),

  /** Si la API responde, y con qué motor por defecto. `/health` no declara su forma. */
  salud: () => pedir<{ status: string; llm?: { provider?: string; model?: string } }>("/health"),

  /** Estado de la aplicación generada levantada para la demostración (ADR-021). */
  aplicacion: (runId: string) =>
    pedir<Esquemas["EstadoAplicacion"]>(`/runs/${encodeURIComponent(runId)}/app`),

  /** Arranca vacía y sin cuentas; con `demostracion`, con datos de ejemplo y un usuario por rol. */
  levantarAplicacion: (runId: string, demostracion = false) =>
    pedir<Esquemas["EstadoAplicacion"]>(
      `/runs/${encodeURIComponent(runId)}/app${demostracion ? "?demostracion=true" : ""}`,
      { method: "POST" },
    ),

  /** Para los contenedores; la base y sus datos se conservan. */
  apagarAplicacion: (runId: string) =>
    pedir<Esquemas["EstadoAplicacion"]>(`/runs/${encodeURIComponent(runId)}/app/apagar`, {
      method: "POST",
    }),

  /** Borra contenedores, volumen (los datos) e imágenes. */
  eliminarAplicacion: (runId: string) =>
    pedir<Esquemas["EstadoAplicacion"]>(`/runs/${encodeURIComponent(runId)}/app`, { method: "DELETE" }),

  /** Estilos arquitectónicos del catálogo y si ya tienen plantillas. */
  plataforma: () => pedir<Esquemas["Plataforma"]>("/plataforma"),

  /** Modelos asignables por capa, con tarifa y disponibilidad (ADR-023). */
  modelos: () => pedir<Esquemas["CatalogoModelos"]>("/modelos"),

  prompts: () => pedir<{ agentes: PromptResumen[] }>("/prompts").then((r) => r.agentes),

  /** `version`: un número, "borrador" o nada para la activa. */
  prompt: (agente: string, version?: number | "borrador") =>
    pedir<PromptDetalle>(version ? `${prompt(agente)}?version=${version}` : prompt(agente)),

  historialPrompts: (agente: string) => pedir<HistorialPrompts>(`${prompt(agente)}/versiones`),

  crearBorrador: (agente: string, desde?: number) =>
    pedir<PromptDetalle>(`${prompt(agente)}/borrador`, {
      method: "POST",
      headers: JSON_,
      body: JSON.stringify({ desde: desde ?? null }),
    }),

  guardarBorrador: (
    agente: string,
    datos: { piezas: Record<string, string>; hash_base: string; nota: string },
  ) =>
    pedir<PromptDetalle>(`${prompt(agente)}/borrador`, {
      method: "PUT",
      headers: JSON_,
      body: JSON.stringify(datos),
    }),

  descartarBorrador: (agente: string) =>
    pedir<void>(`${prompt(agente)}/borrador`, { method: "DELETE" }),

  publicarPrompt: (agente: string, nota: string) =>
    pedir<PromptDetalle>(`${prompt(agente)}/publicar`, {
      method: "POST",
      headers: JSON_,
      body: JSON.stringify({ nota }),
    }),

  activarPrompt: (agente: string, version: number) =>
    pedir<PromptDetalle>(`${prompt(agente)}/activar`, {
      method: "POST",
      headers: JSON_,
      body: JSON.stringify({ version }),
    }),

  vistaPrevia: (agente: string, peticion: PeticionVistaPrevia) =>
    pedir<VistaPreviaPrompt>(`${prompt(agente)}/vista-previa`, {
      method: "POST",
      headers: JSON_,
      body: JSON.stringify(peticion),
    }),

  urlEventos: (runId: string) => `${API_URL}/runs/${encodeURIComponent(runId)}/events`,
};

/** Estados de `RunStatus` del backend, con su etiqueta y su tono visual. */
export const ESTADOS_EJECUCION: Record<string, { etiqueta: string; tono: Tono }> = {
  pendiente: { etiqueta: "Pendiente", tono: "neutro" },
  corriendo: { etiqueta: "En curso", tono: "activo" },
  esperando_revision: { etiqueta: "Esperando revisión", tono: "aviso" },
  completado: { etiqueta: "Completada", tono: "exito" },
  agotado: { etiqueta: "Cota agotada", tono: "error" },
  defecto_origen: { etiqueta: "Defecto de origen", tono: "aviso" },
  defecto_configuracion: { etiqueta: "Defecto de configuración", tono: "aviso" },
  cancelado: { etiqueta: "Cancelada", tono: "neutro" },
  fallido: { etiqueta: "Fallida", tono: "error" },
};

export type Tono = "neutro" | "activo" | "exito" | "aviso" | "error";

export const ESTADOS_TERMINALES = new Set([
  "completado",
  "agotado",
  "defecto_origen",
  "defecto_configuracion",
  "cancelado",
  "fallido",
]);
