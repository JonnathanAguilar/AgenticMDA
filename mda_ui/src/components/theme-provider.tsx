"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useSyncExternalStore,
} from "react";

export type Tema = "light" | "dark" | "system";
export type TemaResuelto = "light" | "dark";

interface ContextoTema {
  tema: Tema;
  temaResuelto: TemaResuelto;
  cambiarTema: (tema: Tema) => void;
}

const ThemeContext = createContext<ContextoTema | undefined>(undefined);

const CLAVE_STORAGE = "mda-theme";

function suscribir(callback: () => void) {
  window.addEventListener("storage", callback);
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  media.addEventListener("change", callback);
  return () => {
    window.removeEventListener("storage", callback);
    media.removeEventListener("change", callback);
  };
}

function leerSnapshot(): Tema {
  try {
    return (localStorage.getItem(CLAVE_STORAGE) as Tema | null) ?? "system";
  } catch {
    return "system";
  }
}

function leerSnapshotServidor(): Tema {
  return "system";
}

function calcularTemaResuelto(tema: Tema): TemaResuelto {
  if (typeof window === "undefined") return "light";
  if (tema === "system") {
    return window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }
  return tema;
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const tema = useSyncExternalStore(
    suscribir,
    leerSnapshot,
    leerSnapshotServidor,
  );
  const temaResuelto = calcularTemaResuelto(tema);

  useEffect(() => {
    const raiz = document.documentElement;
    raiz.classList.toggle("dark", temaResuelto === "dark");
    raiz.style.colorScheme = temaResuelto;
  }, [temaResuelto]);

  const cambiarTema = useCallback((nuevoTema: Tema) => {
    try {
      localStorage.setItem(CLAVE_STORAGE, nuevoTema);
      window.dispatchEvent(new Event("storage"));
    } catch {
      // Ignorar errores de almacenamiento
    }
  }, []);

  return (
    <ThemeContext.Provider value={{ tema, temaResuelto, cambiarTema }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  const contexto = useContext(ThemeContext);
  if (!contexto) {
    throw new Error("useTheme debe usarse dentro de un ThemeProvider");
  }
  return contexto;
}
