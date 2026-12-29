"use client";

import { useMutation } from "@tanstack/react-query";
import { GitBranchPlus, ListChecks, Pencil } from "lucide-react";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { api, type ResultadoValidacion } from "@/lib/api";
import { cn } from "@/lib/utils";

import { VistaCapa } from "./vista-capa";

/** Editar el PIM aprobado y volver a correr desde el PSM (ADR-049). */
export function EdicionDesdePim({ runId, pim }: { runId: string; pim: Record<string, unknown> }) {
  const router = useRouter();
  const original = useMemo(() => JSON.stringify(pim), [pim]);
  const [editando, setEditando] = useState(false);
  const [borrador, setBorrador] = useState<Record<string, unknown>>(pim);
  const [validacion, setValidacion] = useState<ResultadoValidacion | null>(null);
  const cambiado = JSON.stringify(borrador) !== original;

  const validar = useMutation({
    mutationFn: () => api.validarEdicion(runId, "PIM", borrador),
    onSuccess: setValidacion,
  });
  const lanzar = useMutation({
    mutationFn: () => api.lanzarDesdePim(runId, cambiado ? borrador : null),
    onSuccess: (datos) => router.push(`/runs/${datos.run_id}`),
  });

  if (!editando) {
    return (
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-3 rounded-lg border bg-muted/30 px-4 py-3 text-sm">
          <span className="min-w-0 flex-1 text-muted-foreground">
            ¿Quieres cambiar algo del modelo —por ejemplo, el nombre de un atributo— y volver a correr desde aquí?
            Lo que no cambie se reutiliza.
          </span>
          <Button size="sm" variant="outline" onClick={() => setEditando(true)}>
            <Pencil className="size-4" /> Editar y lanzar desde este PIM
          </Button>
        </div>
        <VistaCapa capa="PIM" datos={pim} runId={runId} />
      </div>
    );
  }

  const ocupado = lanzar.isPending || lanzar.isSuccess;
  return (
    <div className="flex flex-col gap-4">
      <p className="rounded-lg border border-primary/40 bg-primary/5 px-4 py-3 text-sm">
        Estás editando <strong>una copia</strong> del PIM: esta ejecución no cambia. Al lanzar, se crea otra que
        arranca en el PSM con tu versión.
      </p>

      <VistaCapa
        capa="PIM"
        datos={borrador}
        onCambio={(nuevo) => {
          setBorrador(nuevo);
          setValidacion(null);
        }}
      />

      {validacion && (
        <div
          className={cn(
            "rounded-lg border p-3 text-sm",
            validacion.valido ? "border-estado-exito/50 bg-estado-exito/5" : "border-destructive/40 bg-destructive/5",
          )}
        >
          {validacion.valido ? (
            <>
              <p className="font-medium text-estado-exito-texto">El PIM pasa el Micro-QA. Esto es lo que cambiará:</p>
              {validacion.cambios?.length ? (
                <ul className="mt-1 list-disc space-y-0.5 pl-5">
                  {validacion.cambios.map((c, i) => (
                    <li key={i}>{c}</li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1 text-muted-foreground">Nada: es el mismo PIM.</p>
              )}
            </>
          ) : (
            <>
              <p className="font-medium text-destructive">El Micro-QA rechaza esta versión del PIM</p>
              <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap font-mono text-xs">{validacion.errores}</pre>
            </>
          )}
        </div>
      )}
      {(validar.error || lanzar.error) && (
        <p className="text-sm text-destructive">{(validar.error ?? lanzar.error)!.message}</p>
      )}

      <div className="sticky bottom-0 z-20 -mx-4 -mb-4 flex flex-wrap items-center gap-2 rounded-b-xl border-t bg-card/95 px-4 py-3 shadow-[0_-8px_16px_-12px_rgb(0_0_0/0.4)] backdrop-blur">
        <span className={cn("text-sm", cambiado ? "text-estado-aviso-texto" : "text-muted-foreground")}>
          {cambiado ? "Tienes cambios sin lanzar" : "Sin cambios todavía"}
        </span>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <Button
            variant="ghost"
            disabled={ocupado}
            onClick={() => {
              setEditando(false);
              setBorrador(pim);
              setValidacion(null);
            }}
          >
            Cancelar
          </Button>
          <Button variant="outline" disabled={!cambiado || validar.isPending || ocupado} onClick={() => validar.mutate()}>
            <ListChecks className="size-4" />
            {validar.isPending ? "Revisando…" : "Ver qué cambiará"}
          </Button>
          <Button disabled={ocupado || validacion?.valido === false} onClick={() => lanzar.mutate()}>
            <GitBranchPlus className="size-4" />
            {lanzar.isPending ? "Lanzando…" : cambiado ? "Lanzar con mis cambios" : "Lanzar sin cambios"}
          </Button>
        </div>
      </div>
    </div>
  );
}
