/** Normalización del corpus igual a la del backend (ADR-015). */

/** Saltos de línea Unix y sin blancos en los extremos, como `normalizar()` del backend. */
export function normalizar(texto: string): string {
  return texto.replace(/\r\n?/g, "\n").trim();
}

/** ¿El texto ya no es el de la versión cargada? */
export function estaEditado(textoCargado: string | null | undefined, textoActual: string): boolean {
  if (textoCargado == null) return false;
  return normalizar(textoCargado) !== normalizar(textoActual);
}

/** Mismo patrón que `PATRON_NOMBRE` del backend: la clave estable del caso. */
export const PATRON_NOMBRE = /^[a-z0-9_]{3,64}$/;

/** Sugerencia de clave a partir del título: «Gimnasio de barrio» → `gimnasio_de_barrio`. */
export function sugerirNombre(titulo: string): string {
  return titulo
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 64);
}
