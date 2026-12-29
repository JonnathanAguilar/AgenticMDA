"use client";

import { useCallback, useSyncExternalStore } from "react";

/** Preferencias guardadas en el navegador, leídas sin avisos de hidratación. */
const EVENTO = "mda-preferencia";
const enMemoria = new Map<string, string>();

function leer(clave: string): string | null {
  try {
    return localStorage.getItem(clave) ?? enMemoria.get(clave) ?? null;
  } catch {
    return enMemoria.get(clave) ?? null;
  }
}

function suscribir(aviso: () => void): () => void {
  window.addEventListener("storage", aviso);
  window.addEventListener(EVENTO, aviso);
  return () => {
    window.removeEventListener("storage", aviso);
    window.removeEventListener(EVENTO, aviso);
  };
}

export function usePreferencia(clave: string, porDefecto = false): [boolean, (valor: boolean) => void] {
  const valor = useSyncExternalStore(
    suscribir,
    () => {
      const guardado = leer(clave);
      return guardado === null ? porDefecto : guardado === "1";
    },
    () => porDefecto,
  );
  const cambiar = useCallback(
    (nuevo: boolean) => {
      enMemoria.set(clave, nuevo ? "1" : "0");
      try {
        localStorage.setItem(clave, nuevo ? "1" : "0");
      } catch {
        // Sin almacenamiento: queda en memoria.
      }
      window.dispatchEvent(new Event(EVENTO));
    },
    [clave],
  );
  return [valor, cambiar];
}
