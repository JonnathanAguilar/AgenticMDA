"use client";

import { useEffect, useRef } from "react";

import type { EtapaDocker, LineaLog } from "@/lib/eventos";

import { Tonal } from "./etiquetas";

function Etapas({ etapas }: { etapas: EtapaDocker[] }) {
  return (
    <div className="flex flex-wrap gap-2">
      {etapas.map((etapa, i) => (
        <Tonal key={`${etapa.nombre}-${i}`} tono={etapa.exito ? "exito" : "error"}>
          {etapa.nombre} · {etapa.segundos.toFixed(1)} s
        </Tonal>
      ))}
    </div>
  );
}

/** Salida de Docker por etapa; las pasadas anteriores quedan plegadas. */
export function LogsDocker({ logs, etapas }: { logs: LineaLog[]; etapas: EtapaDocker[] }) {
  const contenedor = useRef<HTMLPreElement>(null);
  const vigente = Math.max(1, ...etapas.map((e) => e.intento), ...logs.map((l) => l.intento));
  const lineas = logs.filter((l) => l.intento === vigente);
  const actuales = etapas.filter((e) => e.intento === vigente);
  const anteriores = [...new Set(etapas.map((e) => e.intento))]
    .filter((i) => i !== vigente)
    .map((intento) => ({ intento, etapas: etapas.filter((e) => e.intento === intento) }));

  useEffect(() => {
    const el = contenedor.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [lineas.length]);

  return (
    <div className="flex flex-col gap-3">
      {vigente > 1 && (
        <p className="text-xs text-muted-foreground">
          Intento {vigente}: la Macro-QA vuelve a correr todas sus etapas sobre el código nuevo.
        </p>
      )}
      {actuales.length > 0 && <Etapas etapas={actuales} />}
      {anteriores.length > 0 && (
        <details className="text-xs text-muted-foreground">
          <summary className="cursor-pointer select-none">
            {anteriores.length === 1 ? "Intento anterior" : `${anteriores.length} intentos anteriores`}
          </summary>
          <div className="mt-2 flex flex-col gap-2 opacity-70">
            {anteriores.map((a) => (
              <div key={a.intento} className="flex flex-col gap-1">
                <span>Intento {a.intento}</span>
                <Etapas etapas={a.etapas} />
              </div>
            ))}
          </div>
        </details>
      )}
      {lineas.length === 0 ? (
        <p className="text-sm text-muted-foreground">Sin salida de Docker todavía.</p>
      ) : (
        <pre
          ref={contenedor}
          className="max-h-[28rem] overflow-auto rounded-lg bg-muted/40 p-3 font-mono text-[11px] leading-relaxed"
        >
          {lineas.map((l) => `[${l.etapa}] ${l.linea}`).join("\n")}
        </pre>
      )}
    </div>
  );
}
