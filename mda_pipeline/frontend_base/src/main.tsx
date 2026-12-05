import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./componentes/App";
import type { Modelo } from "./lib/modelo";
import "./estilos.css";

/** Carga el modelo del sistema y monta la app: sin modelo no hay nada que mostrar. */
function Arranque() {
  const [modelo, setModelo] = useState<Modelo | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("./modelo.json")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((m: Modelo) => {
        setModelo(m);
        document.title = m.titulo;
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  if (error) return <p className="p-8 text-red-700">No se pudo cargar el modelo del sistema ({error}).</p>;
  if (!modelo) return <p className="p-8 text-slate-500">Cargando…</p>;
  return <App modelo={modelo} />;
}

createRoot(document.getElementById("raiz")!).render(
  <StrictMode>
    <Arranque />
  </StrictMode>,
);
