"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api } from "@/lib/api";
import { type Agente, AGENTES, NOMBRE_AGENTE } from "@/lib/prompts";
import { cn } from "@/lib/utils";

import { EditorAgente } from "./editor-agente";

/** Página de prompts: una pestaña por agente con su paquete versionado (ADR-018). */
export function GestorPrompts() {
  const prompts = useQuery({ queryKey: ["prompts"], queryFn: api.prompts });
  const [agente, setAgente] = useState<Agente>("CIM");
  const resumen = prompts.data?.find((p) => p.agente === agente);

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-xl font-semibold">Prompts</h1>
        <p className="text-sm text-muted-foreground">
          Paquetes versionados de cada agente en MongoDB Atlas. Se edita un borrador; al publicarlo
          queda activo y ya no cambia. Cada ejecución registra la versión y el hash con que corrió.
        </p>
      </div>

      {prompts.isPending && <EsqueletoPrompts />}

      {prompts.error && (
        <p className="text-sm text-destructive">
          No se pudieron cargar los prompts: {prompts.error.message}
        </p>
      )}
      {prompts.data && prompts.data.length === 0 && (
        <p className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm">
          Atlas no tiene prompts. Restaura el respaldo con{" "}
          <code className="font-mono">python scripts/importar_prompts.py --si</code>.
        </p>
      )}

      {prompts.data && prompts.data.length > 0 && (
        <>
          <div role="tablist" className="flex flex-wrap gap-1 border-b">
            {AGENTES.map((nombre) => {
              const fila = prompts.data.find((p) => p.agente === nombre);
              return (
                <button
                  key={nombre}
                  role="tab"
                  type="button"
                  aria-selected={agente === nombre}
                  onClick={() => setAgente(nombre)}
                  className={cn(
                    "-mb-px flex items-center gap-2 border-b-2 px-3 py-2 text-sm",
                    agente === nombre
                      ? "border-foreground font-medium"
                      : "border-transparent text-muted-foreground hover:text-foreground",
                  )}
                >
                  {NOMBRE_AGENTE[nombre]}
                  {fila && (
                    <span className="font-mono text-xs text-muted-foreground">
                      v{fila.version_activa}
                    </span>
                  )}
                  {fila?.borrador && (
                    <span className="rounded bg-amber-500/15 px-1.5 text-xs text-amber-800 dark:text-amber-300">
                      borrador
                    </span>
                  )}
                </button>
              );
            })}
          </div>
          {resumen && <EditorAgente key={agente} resumen={resumen} />}
        </>
      )}
    </div>
  );
}

/** Mientras Atlas responde (puede tardar varios segundos), la forma de la página. */
function EsqueletoPrompts() {
  return (
    <div aria-busy="true" aria-live="polite" className="flex flex-col gap-3">
      <p className="text-sm text-muted-foreground">Cargando los prompts desde MongoDB Atlas…</p>
      <div className="flex gap-2 border-b pb-2">
        {AGENTES.map((a) => (
          <div key={a} className="h-6 w-20 rounded bg-muted motion-safe:animate-pulse" />
        ))}
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        <div className="h-96 rounded-xl border bg-muted/30 motion-safe:animate-pulse" />
        <div className="h-96 rounded-xl border bg-muted/30 motion-safe:animate-pulse" />
      </div>
    </div>
  );
}
