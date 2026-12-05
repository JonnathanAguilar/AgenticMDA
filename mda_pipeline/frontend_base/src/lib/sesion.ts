/** Sesión del usuario: token de `POST /auth/login` y su rol. */

import type { Acceso, Entidad, Operacion } from "./modelo";

export interface Sesion {
  token: string;
  usuario: string;
  rol: string;
  nombre_rol: string;
}

const CLAVE = "mda.sesion";
/** Se emite cuando la API rechaza el token (401): la app vuelve al login. */
export const SESION_VENCIDA = "mda:sesion-vencida";

export function leerSesion(): Sesion | null {
  try {
    const texto = localStorage.getItem(CLAVE);
    return texto ? (JSON.parse(texto) as Sesion) : null;
  } catch {
    return null;
  }
}

export function guardarSesion(sesion: Sesion | null): void {
  try {
    if (sesion) localStorage.setItem(CLAVE, JSON.stringify(sesion));
    else localStorage.removeItem(CLAVE);
  } catch {
    // sin almacenamiento la sesión dura lo que la página
  }
}

export function cabeceraDeSesion(): Record<string, string> {
  const sesion = leerSesion();
  return sesion ? { Authorization: `Bearer ${sesion.token}` } : {};
}

/** Si el rol puede ejecutar la operación; sin acceso configurado, todo está permitido. */
export function puede(acceso: Acceso | null | undefined, rol: string | null, op: Operacion): boolean {
  if (!acceso) return true;
  if (!rol) return false;
  const permitidos = acceso.permisos[op.identificador];
  return !permitidos || permitidos.includes(rol);
}

/** Las entidades con solo las operaciones del rol; las que quedan vacías no aparecen. */
export function entidadesDelRol(entidades: Entidad[], acceso: Acceso | null | undefined, rol: string | null): Entidad[] {
  return entidades
    .map((e) => ({ ...e, operaciones: e.operaciones.filter((op) => puede(acceso, rol, op)) }))
    .filter((e) => e.operaciones.length > 0);
}
