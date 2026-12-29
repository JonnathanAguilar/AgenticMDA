"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { api, type EjecucionResumen } from "@/lib/api";
import { esDecision, estiloCapa, PRESENTACION_CAPAS } from "@/lib/capas";
import { CAPAS } from "@/lib/eventos";
import { casoDe } from "@/lib/historial";
import { resumenPrompts } from "@/lib/prompts";
import { cn } from "@/lib/utils";
import { tituloDeEjecucion } from "@/lib/vista-ejecucion";

import { EstadoEjecucion, formatearFecha, Tonal, tonoVeredicto } from "./etiquetas";

export function TablaEjecuciones({ ejecuciones }: { ejecuciones: EjecucionResumen[] }) {
  const corpus = useQuery({ queryKey: ["corpus"], queryFn: api.corpus, staleTime: 60_000 });
  const titulos = new Map((corpus.data ?? []).map((c) => [c.nombre, c.titulo]));

  if (ejecuciones.length === 0) {
    return <p className="text-sm text-muted-foreground">No hay ejecuciones que mostrar.</p>;
  }
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Caso</TableHead>
            <TableHead>Estado</TableHead>
            <TableHead>Capas</TableHead>
            <TableHead className="text-right">Tokens</TableHead>
            <TableHead>Macro-QA</TableHead>
            <TableHead>Inicio</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {ejecuciones.map((e) => {
            const caso = casoDe(e);
            return (
              <TableRow key={e.run_id}>
                {/* Títulos largos (el dominio del CIM) parten línea en vez de montarse sobre Estado. */}
                <TableCell className="max-w-80 whitespace-normal">
                  <Link href={`/runs/${e.run_id}`} className="font-medium hover:underline">
                    {tituloDeEjecucion(caso ? (titulos.get(caso) ?? caso) : null, e.dominio)}
                    {e.version_corpus != null && (
                      <span className="ml-1 font-mono text-xs font-normal text-muted-foreground">
                        v{e.version_corpus}
                      </span>
                    )}
                    {e.editado && <span className="ml-1 text-xs font-normal text-muted-foreground">(editado)</span>}
                  </Link>
                  <span className="block font-mono text-xs text-muted-foreground">{e.run_id}</span>
                  {resumenPrompts(e.prompts) && (
                    <span
                      className={cn(
                        "block truncate text-xs text-muted-foreground",
                        Object.values(e.prompts ?? {}).includes("borrador") && "text-estado-aviso-texto",
                      )}
                      title={`prompts ${resumenPrompts(e.prompts)}`}
                    >
                      prompts {resumenPrompts(e.prompts)}
                    </span>
                  )}
                </TableCell>
                <TableCell>
                  <EstadoEjecucion estado={e.status} />
                </TableCell>
                <TableCell>
                  <MiniFranja intentos={e.intentos ?? {}} />
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {e.tokens_totales ? e.tokens_totales.toLocaleString("es") : "—"}
                </TableCell>
                <TableCell>
                  {e.macro_qa ? (
                    <Tonal tono={tonoVeredicto(e.macro_qa.veredicto, e.macro_qa.nivel)}>
                      nivel {e.macro_qa.nivel} · {e.macro_qa.veredicto}
                    </Tonal>
                  ) : (
                    <span className="text-muted-foreground">—</span>
                  )}
                </TableCell>
                <TableCell className="text-xs whitespace-nowrap text-muted-foreground">
                  {formatearFecha(e.created_at)}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
      <LeyendaCapas />
    </div>
  );
}

/** Cómo leer la columna «Capas»: forma, relleno y número. */
function LeyendaCapas() {
  return (
    <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 px-2 text-xs text-muted-foreground">
      <span className="font-medium text-foreground">Capas:</span>
      <span className="flex items-center gap-1.5">
        <span className="size-2.5 rounded-full border-2 border-foreground/60 bg-foreground/60" /> capa MDA que corrió
      </span>
      <span className="flex items-center gap-1.5">
        <span className="size-2.5 rotate-45 rounded-xs border-2 border-foreground/60 bg-foreground/60" /> decisión
        (arquitectura, patrones)
      </span>
      <span className="flex items-center gap-1.5">
        <span className="size-2.5 rounded-full border-2 border-foreground/60 opacity-40" /> no corrió
      </span>
      <span className="flex items-center gap-1.5">
        <span className="font-semibold text-estado-aviso-texto tabular-nums">2</span> intentos, si repitió
      </span>
      <span>Pasa el cursor por cada punto para ver su capa.</span>
    </p>
  );
}

/** Una marca por capa con su color y el número de intentos si repitió. */
function MiniFranja({ intentos }: { intentos: Record<string, number> }) {
  const resumen = CAPAS.map((c) => `${PRESENTACION_CAPAS[c].corto}: ${intentos[c] ? `${intentos[c]} intento(s)` : "no corrió"}`).join("\n");
  return (
    <span className="flex items-center gap-1.5 pt-2" title={resumen} aria-label={resumen.replaceAll("\n", "; ")}>
      {CAPAS.map((capa) => {
        const n = intentos[capa] ?? 0;
        return (
          <span
            key={capa}
            className="relative flex items-center"
            style={estiloCapa(capa)}
            title={`${PRESENTACION_CAPAS[capa].nombre}: ${n ? `${n} ${n === 1 ? "intento" : "intentos"}` : "no corrió"}`}
          >
            <span
              className={cn(
                "size-2.5 border-2 border-(--capa)",
                esDecision(capa) ? "rotate-45 rounded-xs" : "rounded-full",
                n > 0 ? "bg-(--capa)" : "opacity-40",
              )}
            />
            {n > 1 && (
              <span className="absolute -top-3 left-1/2 -translate-x-1/2 text-[9px] leading-none font-semibold text-estado-aviso-texto tabular-nums">
                {n}
              </span>
            )}
          </span>
        );
      })}
    </span>
  );
}
