"use client";

import { ArrowDown, Signpost } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Selector } from "@/components/selector";
import { Button } from "@/components/ui/button";
import { agruparBitacora, esProblema, filtrarBitacora } from "@/lib/bitacora";
import { esDecision, estiloCapa, PRESENTACION_CAPAS } from "@/lib/capas";
import { CAPAS, describir, type Capa, type EventoPipeline } from "@/lib/eventos";
import { cn } from "@/lib/utils";

function tonoDe(evento: EventoPipeline): string {
  switch (evento.type) {
    case "capa_completada":
    case "ejecucion_completada":
      return "text-estado-exito-texto";
    case "ejecucion_fallida":
      return "text-estado-error-texto";
    case "validacion_fallida":
    case "intento_reparacion":
    case "ejecucion_cancelada":
      return esProblema(evento) ? "text-estado-aviso-texto" : "";
    default:
      return esProblema(evento) ? "text-estado-error-texto" : "";
  }
}

// Distancia al final, en píxeles, por debajo de la cual se considera que el lector
// está «al final» y quiere seguir los eventos nuevos.
const CERCA_DEL_FINAL = 48;

/** Bitácora por capa; solo se desplaza sola si el lector estaba al final. */
export function Bitacora({ eventos }: { eventos: EventoPipeline[] }) {
  const contenedor = useRef<HTMLDivElement>(null);
  const [alFinal, setAlFinal] = useState(true);
  const [capa, setCapa] = useState<Capa | null>(null);
  const [soloProblemas, setSoloProblemas] = useState(false);

  const visibles = filtrarBitacora(eventos, { capa, soloProblemas });
  const grupos = agruparBitacora(visibles);
  const problemas = eventos.filter(esProblema).length;

  useEffect(() => {
    const el = contenedor.current;
    if (el && alFinal) el.scrollTop = el.scrollHeight;
  }, [visibles.length, alFinal]);

  const alDesplazar = () => {
    const el = contenedor.current;
    if (el) setAlFinal(el.scrollHeight - el.scrollTop - el.clientHeight < CERCA_DEL_FINAL);
  };

  if (eventos.length === 0) {
    return <p className="text-sm text-muted-foreground">Esperando eventos…</p>;
  }

  const capasPresentes = CAPAS.filter((c) => eventos.some((e) => e.layer === c));

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Selector
          etiqueta="Filtrar por capa"
          valor={capa ?? ""}
          onCambio={(v) => setCapa((v || null) as Capa | null)}
          destacado={capa !== null}
          className="w-auto min-w-44"
          opciones={[
            { valor: "", etiqueta: "Todas las capas" },
            ...capasPresentes.map((c) => ({ valor: c, etiqueta: PRESENTACION_CAPAS[c].nombre })),
          ]}
        />
        <Button
          variant={soloProblemas ? "default" : "outline"}
          size="sm"
          aria-pressed={soloProblemas}
          disabled={problemas === 0}
          onClick={() => setSoloProblemas((v) => !v)}
        >
          Solo rechazos y errores
          <span className="rounded-sm bg-background/20 px-1 tabular-nums">{problemas}</span>
        </Button>
        <span className="ml-auto text-xs text-muted-foreground">
          {visibles.length === eventos.length ? `${eventos.length} eventos` : `${visibles.length} de ${eventos.length} eventos`}
        </span>
      </div>

      <div className="relative">
        <div
          ref={contenedor}
          onScroll={alDesplazar}
          className="max-h-128 overflow-y-auto rounded-lg bg-muted/40 px-2 pb-2 font-mono text-xs"
        >
          {grupos.length === 0 && <p className="p-2 text-muted-foreground">Ningún evento coincide.</p>}
          {grupos.map((grupo) => (
            <section key={grupo.clave} className="mb-2 last:mb-0">
              <EncabezadoGrupo capa={grupo.capa} eventos={grupo.eventos.length} />
              {grupo.eventos.map((evento) => (
                <div key={evento.id} className="border-b border-dashed border-border/60 py-1 pl-4 last:border-0">
                  <span className="text-muted-foreground">
                    {new Date(evento.timestamp).toLocaleTimeString("es")}
                  </span>{" "}
                  {evento.attempt != null && evento.attempt > 1 && (
                    <span className="mr-1 rounded-sm bg-estado-aviso/15 px-1 text-estado-aviso-texto">
                      intento {evento.attempt}
                    </span>
                  )}
                  <span className={cn(tonoDe(evento))}>{describir(evento)}</span>
                  {evento.type === "validacion_fallida" && Boolean(evento.detail?.errores) && (
                    <pre className="mt-1 whitespace-pre-wrap wrap-break-word text-[11px] text-muted-foreground">
                      {String(evento.detail.errores).slice(0, 1500)}
                    </pre>
                  )}
                </div>
              ))}
            </section>
          ))}
        </div>
        {!alFinal && (
          <Button
            size="sm"
            variant="secondary"
            className="absolute right-3 bottom-3 shadow-md"
            onClick={() => setAlFinal(true)}
          >
            <ArrowDown className="size-4" /> Ir al final
          </Button>
        )}
      </div>
    </div>
  );
}

function EncabezadoGrupo({ capa, eventos }: { capa: Capa | null; eventos: number }) {
  return (
    <h4
      className="sticky top-0 z-10 -mx-2 flex items-center gap-2 border-b bg-background px-4 py-1.5 font-sans text-xs font-semibold"
      style={capa ? estiloCapa(capa) : undefined}
    >
      {capa === null ? (
        <span className="size-2 rounded-full bg-muted-foreground" aria-hidden />
      ) : esDecision(capa) ? (
        <Signpost className="size-3.5 text-decision" aria-hidden />
      ) : (
        <span className="size-2 rounded-full bg-(--capa)" aria-hidden />
      )}
      {capa === null ? "Ejecución" : PRESENTACION_CAPAS[capa].nombre}
      <span className="font-normal text-muted-foreground">· {eventos}</span>
    </h4>
  );
}
