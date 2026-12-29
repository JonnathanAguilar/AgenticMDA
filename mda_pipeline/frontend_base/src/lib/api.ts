import type { Modelo, Operacion } from "./modelo";
import { construirPeticion, ErrorDeFormulario, mensajeDeError, type Valores } from "./peticion";
import { cabeceraDeSesion, guardarSesion, SESION_VENCIDA, type Sesion } from "./sesion";

export type Respuesta = { ok: true; datos: unknown } | { ok: false; error: string };

/** Ejecuta una operación del sistema contra la API generada (vía el proxy /api). */
export async function ejecutar(modelo: Modelo, op: Operacion, valores: Valores): Promise<Respuesta> {
  let peticion;
  try {
    peticion = construirPeticion(modelo.api_base, op, valores);
  } catch (error) {
    if (error instanceof ErrorDeFormulario) return { ok: false, error: error.message };
    throw error;
  }
  try {
    const respuesta = await fetch(peticion.url, {
      method: peticion.metodo,
      headers: { ...(peticion.cuerpo ? { "Content-Type": "application/json" } : {}), ...cabeceraDeSesion() },
      body: peticion.cuerpo,
    });
    const texto = await respuesta.text();
    const cuerpo = texto ? JSON.parse(texto) : null;
    if (respuesta.status === 401) avisarSesionVencida();
    if (!respuesta.ok) return { ok: false, error: mensajeDeError(respuesta.status, cuerpo) };
    return { ok: true, datos: cuerpo };
  } catch {
    return { ok: false, error: "No se pudo contactar al servidor. ¿Está levantado el servicio?" };
  }
}

/** Opciones de un selector de referencia: el listado de la entidad destino. */
export async function listar(modelo: Modelo, ruta: string): Promise<Record<string, unknown>[]> {
  const respuesta = await fetch(`${modelo.api_base.replace(/\/$/, "")}${ruta}`, { headers: cabeceraDeSesion() });
  if (!respuesta.ok) return [];
  const datos = await respuesta.json();
  return Array.isArray(datos) ? datos : [];
}

/** Una fila por su ruta de consulta (la venta con sus líneas), o null si no se pudo. */
export async function consultar(modelo: Modelo, ruta: string): Promise<Record<string, unknown> | null> {
  const respuesta = await fetch(`${modelo.api_base.replace(/\/$/, "")}${ruta}`, { headers: cabeceraDeSesion() });
  if (!respuesta.ok) return null;
  const datos = await respuesta.json();
  return datos && typeof datos === "object" && !Array.isArray(datos) ? datos : null;
}

function avisarSesionVencida(): void {
  guardarSesion(null);
  window.dispatchEvent(new Event(SESION_VENCIDA));
}

/** Inicia sesión; devuelve la sesión o el mensaje de error. */
export async function iniciarSesion(
  modelo: Modelo,
  usuario: string,
  clave: string,
): Promise<{ ok: true; sesion: Sesion } | { ok: false; error: string }> {
  try {
    const respuesta = await fetch(`${modelo.api_base.replace(/\/$/, "")}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ usuario, clave }),
    });
    if (!respuesta.ok) return { ok: false, error: "Usuario o clave incorrectos." };
    const sesion = (await respuesta.json()) as Sesion;
    guardarSesion(sesion);
    return { ok: true, sesion };
  } catch {
    return { ok: false, error: "No se pudo contactar al servidor. ¿Está levantado el servicio?" };
  }
}
