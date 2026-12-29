/** Validaciones en el frontend de los requisitos del negocio. */

export const MIN_CARACTERES_REQUISITOS = 30;
export const MIN_PALABRAS_REQUISITOS = 4;

export interface ResultadoValidacionRequisitos {
  valido: boolean;
  caracteres: number;
  palabras: number;
  faltaCaracteres: number;
  faltaPalabras: number;
  motivo: string | null;
}

/**
 * Valida que los requisitos cumplan con un mínimo de caracteres y palabras.
 */
export function validarRequisitos(texto: string): ResultadoValidacionRequisitos {
  const limpio = texto.trim();
  const palabras = limpio.length > 0 ? limpio.split(/\s+/).filter(Boolean) : [];
  const cantidadCaracteres = limpio.length;
  const cantidadPalabras = palabras.length;

  const faltaCaracteres = Math.max(0, MIN_CARACTERES_REQUISITOS - cantidadCaracteres);
  const faltaPalabras = Math.max(0, MIN_PALABRAS_REQUISITOS - cantidadPalabras);

  let motivo: string | null = null;
  if (cantidadCaracteres === 0) {
    motivo = "Los requisitos no pueden estar vacíos.";
  } else if (faltaCaracteres > 0 && faltaPalabras > 0) {
    motivo = `Se requieren al menos ${MIN_CARACTERES_REQUISITOS} caracteres (faltan ${faltaCaracteres}) y al menos ${MIN_PALABRAS_REQUISITOS} palabras (faltan ${faltaPalabras}).`;
  } else if (faltaCaracteres > 0) {
    motivo = `Se requieren al menos ${MIN_CARACTERES_REQUISITOS} caracteres (faltan ${faltaCaracteres}).`;
  } else if (faltaPalabras > 0) {
    motivo = `Se requieren al menos ${MIN_PALABRAS_REQUISITOS} palabras para describir el negocio (faltan ${faltaPalabras}).`;
  }

  return {
    valido: faltaCaracteres === 0 && faltaPalabras === 0,
    caracteres: cantidadCaracteres,
    palabras: cantidadPalabras,
    faltaCaracteres,
    faltaPalabras,
    motivo,
  };
}

