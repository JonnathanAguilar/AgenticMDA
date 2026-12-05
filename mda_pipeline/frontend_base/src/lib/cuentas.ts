/** Cuentas de la plataforma (ADR-054): primer ingreso, gestión y clave propia. */

import type { Modelo } from "./modelo";
import { mensajeDeError } from "./peticion";
import { cabeceraDeSesion, guardarSesion, type Sesion } from "./sesion";

export const CLAVE_MINIMA = 6;

export interface EstadoAcceso {
  demostracion: boolean;
  hay_cuentas: boolean;
  administrador: string;
  nombre_administrador: string;
}

export interface Cuenta {
  usuario: string;
  rol: string;
  nombre_rol: string;
  activa: boolean;
}

type Resultado<T> = { ok: true; datos: T } | { ok: false; error: string };

/** Lo que falla en una clave nueva, o null si sirve. */
export function problemaDeClave(clave: string, confirmacion?: string): string | null {
  if (clave.length < CLAVE_MINIMA) return `La clave debe tener al menos ${CLAVE_MINIMA} caracteres.`;
  if (confirmacion !== undefined && clave !== confirmacion) return "Las dos claves no coinciden.";
  return null;
}

/** Si mostrar el primer ingreso: sin usuarios de prueba y sin ninguna cuenta. */
export function pidePrimerIngreso(estado: EstadoAcceso | null): boolean {
  return estado !== null && !estado.demostracion && !estado.hay_cuentas;
}

async function pedir<T>(modelo: Modelo, ruta: string, metodo = "GET", cuerpo?: unknown): Promise<Resultado<T>> {
  try {
    const respuesta = await fetch(`${modelo.api_base.replace(/\/$/, "")}/auth${ruta}`, {
      method: metodo,
      headers: { ...(cuerpo !== undefined ? { "Content-Type": "application/json" } : {}), ...cabeceraDeSesion() },
      body: cuerpo !== undefined ? JSON.stringify(cuerpo) : undefined,
    });
    const texto = await respuesta.text();
    const datos = texto ? JSON.parse(texto) : null;
    if (!respuesta.ok) return { ok: false, error: mensajeDeError(respuesta.status, datos) };
    return { ok: true, datos: datos as T };
  } catch {
    return { ok: false, error: "No se pudo contactar al servidor. ¿Está levantado el servicio?" };
  }
}

export async function estadoAcceso(modelo: Modelo): Promise<EstadoAcceso | null> {
  const resultado = await pedir<EstadoAcceso>(modelo, "/estado");
  return resultado.ok ? resultado.datos : null;
}

export async function primerIngreso(modelo: Modelo, usuario: string, clave: string): Promise<Resultado<Sesion>> {
  const resultado = await pedir<Sesion>(modelo, "/primer-ingreso", "POST", { usuario, clave });
  if (resultado.ok) guardarSesion(resultado.datos);
  return resultado;
}

export const listarCuentas = (modelo: Modelo) => pedir<Cuenta[]>(modelo, "/cuentas");

export const crearCuenta = (modelo: Modelo, cuenta: { usuario: string; rol: string; clave: string }) =>
  pedir<Cuenta>(modelo, "/cuentas", "POST", cuenta);

export const cambiarCuenta = (
  modelo: Modelo,
  usuario: string,
  cambio: { rol?: string; clave?: string; activa?: boolean },
) => pedir<Cuenta>(modelo, `/cuentas/${encodeURIComponent(usuario)}`, "PATCH", cambio);

export const cambiarClave = (modelo: Modelo, actual: string, nueva: string) =>
  pedir<{ cambiada: boolean }>(modelo, "/clave", "POST", { actual, nueva });
