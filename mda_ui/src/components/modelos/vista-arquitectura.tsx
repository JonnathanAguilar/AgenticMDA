"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CircleCheck, CircleMinus, Sparkles, UserCheck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import {
  ADECUACIONES,
  elegir,
  ESTILOS,
  estiloVigente,
  evaluacionesOrdenadas,
  seApartaDeLaRecomendacion,
  type Adecuacion,
  type DecisionArquitectonica,
  type Estilo,
} from "@/lib/arquitectura";
import { cn } from "@/lib/utils";

const TONO_ADECUACION: Record<Adecuacion, string> = {
  alta: "bg-estado-exito/15 text-estado-exito-texto",
  media: "bg-estado-aviso/15 text-estado-aviso-texto",
  baja: "bg-estado-error/15 text-estado-error-texto",
};

/** Decisión arquitectónica: recomendación del agente y elección del usuario. */
export function VistaArquitectura({
  decision,
  onCambio,
}: {
  decision: DecisionArquitectonica;
  onCambio?: (decision: DecisionArquitectonica) => void;
}) {
  const plataforma = useQuery({ queryKey: ["plataforma"], queryFn: api.plataforma, staleTime: Infinity });
  const conPlantillas = new Map((plataforma.data?.estilos ?? []).map((e) => [e.estilo, e.plantillas]));
  const vigente = estiloVigente(decision);
  const recomendado = decision.estilo_recomendado;
  const apartado = seApartaDeLaRecomendacion(decision);

  return (
    <div className="flex flex-col gap-6">
      <section className="rounded-lg border border-dashed border-decision/50 bg-decision/5 p-4">
        <p className="flex items-center gap-2 text-xs font-medium tracking-wide text-decision-texto uppercase">
          <Sparkles className="size-3.5" /> Recomendación del agente
        </p>
        <h2 className="mt-1 text-lg font-semibold">Arquitectura {ESTILOS[recomendado]?.nombre.toLowerCase()}</h2>
        <p className="mt-2 text-sm leading-relaxed">{decision.justificacion}</p>
      </section>

      <section
        className={cn(
          "flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm",
          apartado ? "border-estado-aviso/60 bg-estado-aviso/10" : "bg-muted/40",
        )}
      >
        <UserCheck className="size-4" />
        {apartado ? (
          <span>
            <strong>Tu decisión: {ESTILOS[vigente]?.nombre}</strong>. El agente recomendó{" "}
            {ESTILOS[recomendado]?.nombre.toLowerCase()}; tu elección queda registrada y el PSM se generará
            con ella.
          </span>
        ) : (
          <span>
            <strong>Decisión: {ESTILOS[vigente]?.nombre}</strong>
            {onCambio ? " (la recomendada). Puedes elegir otro estilo abajo." : ", la recomendada por el agente."}
          </span>
        )}
      </section>

      {conPlantillas.get(vigente) === false && (
        <div className="flex items-start gap-2 rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" />
          <span>
            El estilo {ESTILOS[vigente]?.nombre.toLowerCase()} todavía no tiene plantillas de código: el PSM se
            generará con él, pero la capa de código terminará como defecto de configuración.
          </span>
        </div>
      )}

      <section className="grid gap-3 md:grid-cols-2">
        {evaluacionesOrdenadas(decision).map((e) => (
          <TarjetaEstilo
            key={e.estilo}
            estilo={e.estilo}
            adecuacion={e.adecuacion}
            ventajas={e.ventajas}
            desventajas={e.desventajas}
            recomendado={e.estilo === recomendado}
            elegido={e.estilo === vigente}
            sinPlantillas={conPlantillas.get(e.estilo) === false}
            onElegir={onCambio ? () => onCambio(elegir(decision, e.estilo)) : undefined}
          />
        ))}
      </section>

      <section className="flex flex-col gap-2">
        <h3 className="font-semibold">En qué se apoya la recomendación</h3>
        <ul className="flex flex-col gap-2">
          {decision.factores.map((f, i) => (
            <li key={`${f.referencia}-${i}`} className="flex flex-wrap items-start gap-2 rounded-lg border bg-card p-3 text-sm">
              <Badge variant="secondary" className="font-mono">
                {f.referencia}
              </Badge>
              <span className="min-w-0 flex-1">{f.observacion}</span>
              <Badge variant="outline" className={cn(f.favorece === recomendado && "border-decision/60 text-decision-texto")}>
                favorece: {ESTILOS[f.favorece]?.nombre ?? f.favorece}
              </Badge>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function TarjetaEstilo({
  estilo,
  adecuacion,
  ventajas,
  desventajas,
  recomendado,
  elegido,
  sinPlantillas,
  onElegir,
}: {
  estilo: Estilo;
  adecuacion: Adecuacion;
  ventajas: string[];
  desventajas: string[];
  recomendado: boolean;
  elegido: boolean;
  sinPlantillas: boolean;
  onElegir?: () => void;
}) {
  return (
    <article
      className={cn(
        "flex flex-col gap-3 rounded-lg border bg-card p-4",
        elegido && "ring-2 ring-decision",
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{ESTILOS[estilo]?.nombre ?? estilo}</h3>
        {recomendado && (
          <Badge className="gap-1 border-transparent bg-decision text-white">
            <Sparkles className="size-3" /> Recomendado
          </Badge>
        )}
        <Badge className={cn("border-transparent", TONO_ADECUACION[adecuacion])}>
          {ADECUACIONES[adecuacion]?.etiqueta ?? adecuacion}
        </Badge>
        {sinPlantillas && <Badge variant="outline">sin plantillas aún</Badge>}
      </div>
      <p className="text-xs text-muted-foreground">{ESTILOS[estilo]?.resumen}</p>
      <ul className="flex flex-col gap-1 text-sm">
        {ventajas.map((v) => (
          <li key={v} className="flex items-start gap-2">
            <CircleCheck className="mt-0.5 size-3.5 shrink-0 text-estado-exito" /> {v}
          </li>
        ))}
        {desventajas.map((d) => (
          <li key={d} className="flex items-start gap-2 text-muted-foreground">
            <CircleMinus className="mt-0.5 size-3.5 shrink-0 text-estado-error" /> {d}
          </li>
        ))}
      </ul>
      {onElegir && (
        <Button
          type="button"
          size="sm"
          variant={elegido ? "default" : "outline"}
          disabled={elegido}
          onClick={onElegir}
          className="mt-auto self-start"
        >
          {elegido ? "Elegido" : `Elegir ${ESTILOS[estilo]?.nombre.toLowerCase() ?? estilo}`}
        </Button>
      )}
    </article>
  );
}
