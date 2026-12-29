"use client";

import { useQuery } from "@tanstack/react-query";
import { CircleAlert } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { buttonVariants } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { ArtefactoCodigo, InformeDocker } from "@/lib/artefactos";
import type { EstadoEjecucion } from "@/lib/eventos";
import { ETIQUETA_ORIGEN, type Fallo, diagnosticarFallos } from "@/lib/fallos";

import { Tonal } from "./etiquetas";

const TONO_ORIGEN = {
  cuerpo_llm: "error",
  contrato_pim: "aviso",
  regla_sin_traza: "aviso",
  plantilla: "neutro",
  oraculo: "neutro",
  regla_sin_cumplir: "error",
  desconocido: "neutro",
} as const;

/**
 * Qué falló en la Macro-QA y dónde se corrige (reunión 03): cada fallo con su operación,
 * su mensaje, su origen y un enlace a la capa donde se arregla de forma persistente.
 */
export function PanelFallos({
  runId,
  informe,
  ejecucion,
}: {
  runId: string;
  informe: InformeDocker;
  ejecucion: EstadoEjecucion;
}) {
  const codigo = useQuery({
    queryKey: ["artefacto", runId, "CODE", ejecucion.versionArtefacto.CODE],
    queryFn: () => api.artefacto<ArtefactoCodigo>(runId, "CODE"),
    staleTime: Infinity,
  });
  const fallos = diagnosticarFallos(informe, codigo.data);
  if (fallos.length === 0) return null;
  const corregibles = fallos.filter((f) => f.capa !== null).length;

  return (
    <section className="flex flex-col gap-3 rounded-lg border border-destructive/40 p-3" aria-labelledby="titulo-fallos">
      <h3 id="titulo-fallos" className="flex items-center gap-2 text-sm font-semibold">
        <CircleAlert className="size-4 text-destructive" aria-hidden />
        Qué falló y dónde corregirlo ({fallos.length})
      </h3>
      <p className="text-xs text-muted-foreground">
        {corregibles} se corrigen en el modelo; la corrección queda en una ejecución nueva y esta se conserva como
        evidencia.
      </p>
      <ul className="flex flex-col divide-y">
        {fallos.map((f) => (
          <FilaFallo key={f.clave} fallo={f} />
        ))}
      </ul>
    </section>
  );
}

function FilaFallo({ fallo }: { fallo: Fallo }) {
  const ruta = usePathname();
  return (
    <li className="flex flex-col gap-1 py-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        {fallo.operacion && <span className="font-mono text-xs">{fallo.operacion}</span>}
        {fallo.nombreOperacion && <span className="font-mono text-xs text-muted-foreground">{fallo.nombreOperacion}</span>}
        {fallo.ruta && <span className="font-mono text-xs text-muted-foreground">{fallo.ruta}</span>}
        <Tonal tono={TONO_ORIGEN[fallo.origen]}>{ETIQUETA_ORIGEN[fallo.origen]}</Tonal>
      </div>
      <p className="font-medium">{fallo.titulo}</p>
      {fallo.mensaje && (
        <p className="max-h-24 overflow-auto font-mono text-xs break-words whitespace-pre-wrap text-muted-foreground">
          {fallo.mensaje}
        </p>
      )}
      <p className="text-xs">{fallo.sugerencia}</p>
      <div className="flex flex-wrap gap-2">
        {fallo.capa && (
          <Link href={`${ruta}?vista=${fallo.capa}`} scroll={false} className={buttonVariants({ size: "sm", variant: "outline" })}>
            Ir a {fallo.capa === "PIM" ? "el PIM" : "el código"}
          </Link>
        )}
        {fallo.operacion && (
          <Link
            href={`${ruta}?vista=trazabilidad`}
            scroll={false}
            className={buttonVariants({ size: "sm", variant: "ghost" })}
          >
            Ver su trazabilidad
          </Link>
        )}
      </div>
    </li>
  );
}
