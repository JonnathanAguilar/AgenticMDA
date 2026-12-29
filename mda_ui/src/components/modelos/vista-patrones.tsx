"use client";

import { Blocks, CircleSlash, Puzzle, Sparkles } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { alternarEstrategia, estrategiasActivas, type DecisionPatrones } from "@/lib/patrones";
import { cn } from "@/lib/utils";

/** Patrones del estilo y estrategias recomendadas, activables por el usuario. */
export function VistaPatrones({
  decision,
  onCambio,
}: {
  decision: DecisionPatrones;
  onCambio?: (decision: DecisionPatrones) => void;
}) {
  const activas = estrategiasActivas(decision);

  return (
    <div className="flex flex-col gap-6">
      <section className="rounded-lg border border-dashed border-decision/50 bg-decision/5 p-4">
        <p className="flex items-center gap-2 text-xs font-medium tracking-wide text-decision-texto uppercase">
          <Sparkles className="size-3.5" /> Recomendación del agente
        </p>
        <p className="mt-2 text-sm leading-relaxed">{decision.resumen}</p>
      </section>

      {decision.patrones_del_estilo.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="flex items-center gap-2 font-semibold">
            <Blocks className="size-4" /> Patrones que trae la arquitectura elegida
          </h3>
          <div className="flex flex-wrap gap-2">
            {decision.patrones_del_estilo.map((p) => (
              <Badge key={p} variant="secondary">
                {p}
              </Badge>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">
            Vienen con el estilo: no se deciden aquí, sino al elegir la arquitectura.
          </p>
        </section>
      )}

      <section className="flex flex-col gap-3">
        <div>
          <h3 className="flex items-center gap-2 font-semibold">
            <Puzzle className="size-4" /> Reglas de cálculo intercambiables (Strategy)
            <Badge variant="secondary">
              {activas} de {decision.estrategias.length} activas
            </Badge>
          </h3>
          <p className="text-xs text-muted-foreground">
            Cada regla activa se genera como una política propia: si mañana cambia (otra tasa, otro
            tope), se sustituye la política sin tocar las operaciones que la usan.
          </p>
        </div>

        {decision.estrategias.length === 0 && (
          <p className="text-sm text-muted-foreground">El agente no recomienda ninguna estrategia.</p>
        )}

        {decision.estrategias.map((e) => (
          <article
            key={e.regla}
            className={cn(
              "flex flex-col gap-2 rounded-lg border bg-card p-4",
              e.aplicar ? "ring-2 ring-decision/60" : "opacity-70",
            )}
          >
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="secondary" className="font-mono">
                {e.regla}
              </Badge>
              <span className="text-sm font-medium">{e.enunciado ?? e.regla}</span>
              {onCambio ? (
                <label className="ml-auto flex cursor-pointer items-center gap-2 text-sm">
                  <Checkbox
                    checked={e.aplicar}
                    onCheckedChange={(valor) => onCambio(alternarEstrategia(decision, e.regla, valor))}
                    className="data-checked:border-decision data-checked:bg-decision dark:data-checked:bg-decision"
                  />
                  Aplicar Strategy
                </label>
              ) : (
                <Badge variant="outline" className="ml-auto">
                  {e.aplicar ? "aplicada" : "desactivada por el usuario"}
                </Badge>
              )}
            </div>
            <p className="text-sm text-muted-foreground">{e.justificacion}</p>
            <div className="flex flex-wrap items-center gap-1 text-xs">
              <span className="text-muted-foreground">La usan:</span>
              {e.operaciones.map((o) => (
                <Badge key={o} variant="outline" className="font-mono">
                  {o}
                </Badge>
              ))}
            </div>
          </article>
        ))}
      </section>

      {decision.descartadas.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="flex items-center gap-2 font-semibold">
            <CircleSlash className="size-4" /> Reglas de cálculo sin estrategia
          </h3>
          <ul className="flex flex-col gap-2">
            {decision.descartadas.map((d) => (
              <li key={d.regla} className="flex flex-wrap items-start gap-2 rounded-lg border bg-card p-3 text-sm">
                <Badge variant="secondary" className="font-mono">
                  {d.regla}
                </Badge>
                <span className="min-w-0 flex-1 text-muted-foreground">{d.motivo}</span>
              </li>
            ))}
          </ul>
          <p className="text-xs text-muted-foreground">
            Si quieres una estrategia en alguna de ellas, pide al agente que regenere con tu comentario.
          </p>
        </section>
      )}
    </div>
  );
}
