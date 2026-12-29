"use client";

import { Button } from "@/components/ui/button";
import type { CasoResumen } from "@/lib/api";
import { cn } from "@/lib/utils";

export function ListaCasos({
  casos,
  seleccionado,
  onSeleccionar,
  onNuevo,
}: {
  casos: CasoResumen[];
  seleccionado: string | null;
  onSeleccionar: (nombre: string) => void;
  onNuevo: () => void;
}) {
  return (
    <div className="flex flex-col gap-2">
      <Button variant="outline" onClick={onNuevo} className={cn(seleccionado === null && "bg-muted")}>
        + Nuevo caso
      </Button>
      <ul className="flex flex-col gap-1">
        {casos.map((caso) => (
          <li key={caso.nombre}>
            <button
              type="button"
              onClick={() => onSeleccionar(caso.nombre)}
              aria-current={caso.nombre === seleccionado ? "true" : undefined}
              className={cn(
                "w-full rounded-lg border px-3 py-2 text-left transition-colors hover:bg-muted",
                caso.nombre === seleccionado && "border-primary bg-muted",
              )}
            >
              <div className="flex items-baseline justify-between gap-2">
                <span className="text-sm font-medium">{caso.titulo}</span>
                <span className="shrink-0 font-mono text-xs text-muted-foreground">
                  v{caso.version_vigente}
                </span>
              </div>
              <div className="font-mono text-xs text-muted-foreground">{caso.nombre}</div>
            </button>
          </li>
        ))}
      </ul>
      {casos.length === 0 && (
        <p className="text-sm text-muted-foreground">
          El corpus está vacío. Crea un caso o carga la semilla con{" "}
          <code className="font-mono">scripts/sembrar_corpus.py</code>.
        </p>
      )}
    </div>
  );
}
