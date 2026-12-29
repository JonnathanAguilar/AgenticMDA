"use client";

import { useState } from "react";

import { EstadoEjecucion, formatearFecha } from "@/components/pipeline/etiquetas";
import {
  columnasDeCasos,
  filasRegresion,
  formatoTasa,
  formatoUsd,
  intensidad,
  METRICAS_REGRESION,
  PERFIL_CASO,
  type CeldaRegresion,
  type FaseRegresion,
  type MetricaRegresion,
  type Resultados,
} from "@/lib/resultados";
import { cn } from "@/lib/utils";

/** Mapa de calor de la regresión por lote y caso. */
export function RegresionPorFase({ datos }: { datos: Resultados["regresion"] }) {
  const [metrica, setMetrica] = useState<MetricaRegresion>("tasa_real");
  const [elegida, setElegida] = useState<string | null>(null);
  const casos = columnasDeCasos(datos.fases);
  const filas = filasRegresion(datos, metrica);
  const fase = datos.fases.find((f) => f.fase === elegida) ?? datos.fases.at(-1) ?? null;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Métrica">
        {(Object.keys(METRICAS_REGRESION) as MetricaRegresion[]).map((m) => (
          <button
            key={m}
            type="button"
            aria-pressed={metrica === m}
            onClick={() => setMetrica(m)}
            className={cn(
              "rounded-full border px-3 py-1 text-sm",
              metrica === m ? "border-foreground bg-foreground text-background" : "hover:bg-muted",
            )}
          >
            {METRICAS_REGRESION[m].nombre}
          </button>
        ))}
      </div>
      <p className="-mt-2 text-sm text-muted-foreground">{METRICAS_REGRESION[metrica].definicion}</p>

      <div className="overflow-x-auto rounded-lg border bg-card">
        <table className="w-full border-separate border-spacing-0.5 text-sm">
          <caption className="sr-only">
            {METRICAS_REGRESION[metrica].nombre} media por fase y caso. Elige una fase para ver sus corridas.
          </caption>
          <thead>
            <tr>
              <th scope="col" className="sticky left-0 bg-card px-2 py-1.5 text-left font-medium">
                Fase
              </th>
              {casos.map((c) => (
                <th key={c.caso} scope="col" className="min-w-24 px-2 py-1.5 text-center text-xs font-medium">
                  {c.nombre}
                  {PERFIL_CASO[c.caso] && (
                    <span className="block font-normal text-muted-foreground">{PERFIL_CASO[c.caso]}</span>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filas.map((fila, i) =>
              fila.tipo === "etapa" ? (
                <FilaEtapa key={`etapa-${i}`} texto={fila.texto} columnas={casos.length + 1}>
                  {fila.etapa === "v1" && metrica === "tasa_real" && (
                    <LineaBase casos={casos.map((c) => c.caso)} base={datos.linea_base} />
                  )}
                </FilaEtapa>
              ) : (
                <tr
                  key={fila.fase.fase}
                  onClick={() => setElegida(fila.fase.fase)}
                  className={cn("cursor-pointer", fase?.fase === fila.fase.fase && "outline-2 -outline-offset-1 outline-foreground")}
                >
                  <th scope="row" className="sticky left-0 bg-card px-2 py-1 text-left font-normal">
                    <button
                      type="button"
                      aria-pressed={fase?.fase === fila.fase.fase}
                      onClick={() => setElegida(fila.fase.fase)}
                      className="flex flex-col items-start text-left"
                      title={fila.fase.titulo}
                    >
                      <span className="font-mono text-xs font-medium">{fila.fase.fase}</span>
                      <span className="hidden max-w-52 truncate text-xs text-muted-foreground sm:block">{fila.fase.titulo}</span>
                    </button>
                  </th>
                  {casos.map((c) => (
                    <Celda
                      key={c.caso}
                      celda={fila.celdas[c.caso] ?? null}
                      titulo={`${fila.fase.fase} · ${c.nombre}`}
                      metrica={metrica}
                    />
                  ))}
                </tr>
              ),
            )}
          </tbody>
        </table>
      </div>
      <Leyenda />

      {fase && <DetalleFase fase={fase} />}
    </div>
  );
}

function FilaEtapa({ texto, columnas, children }: { texto: string; columnas: number; children?: React.ReactNode }) {
  return (
    <>
      <tr>
        <td colSpan={columnas} className="px-2 pt-3 pb-1 text-xs font-medium text-muted-foreground">
          <span className="flex items-center gap-2">
            <span className="h-px w-3 bg-border" />
            {texto}
            <span className="h-px flex-1 bg-border" />
          </span>
        </td>
      </tr>
      {children}
    </>
  );
}

function LineaBase({ casos, base }: { casos: string[]; base: Resultados["regresion"]["linea_base"] }) {
  return (
    <tr>
      <th scope="row" className="sticky left-0 bg-card px-2 py-1 text-left font-normal">
        <span className="font-mono text-xs font-medium">{base.fase}</span>
        <span className="hidden max-w-52 truncate text-xs text-muted-foreground sm:block">{base.titulo}</span>
      </th>
      {casos.map((caso) => {
        const valor = base.tasa_real[caso];
        return (
          <Celda
            key={caso}
            celda={valor == null ? null : { valor, corridas: [], comparable: true }}
            titulo={`${base.fase} · ${caso}`}
            metrica="tasa_real"
          />
        );
      })}
    </tr>
  );
}

function Celda({ celda, titulo, metrica }: { celda: CeldaRegresion | null; titulo: string; metrica: MetricaRegresion }) {
  const nombre = METRICAS_REGRESION[metrica].nombre.toLowerCase();
  if (!celda) return <td className="px-2 py-1 text-center text-muted-foreground/50">·</td>;
  if (celda.valor == null) {
    return (
      <td
        className="rounded-sm px-2 py-1 text-center text-muted-foreground"
        title={`${titulo}: sin ${nombre} (ninguna corrida llegó a medirla)`}
      >
        —
      </td>
    );
  }
  const detalle =
    celda.corridas.length > 1 ? ` (${celda.corridas.length} corridas: ${celda.corridas.map(formatoTasa).join(", ")})` : "";
  if (!celda.comparable) {
    return (
      <td
        className="rounded-sm border border-dashed px-2 py-1 text-center text-muted-foreground italic tabular-nums"
        title={`${titulo}: ${nombre} ${formatoTasa(celda.valor)}${detalle}. Criterios escritos por el plan de cada corrida, no congelados: no se compara con la etapa M5.`}
      >
        {formatoTasa(celda.valor)}
      </td>
    );
  }
  const mezcla = intensidad(celda.valor);
  return (
    <td
      className={cn("rounded-sm px-2 py-1 text-center tabular-nums", mezcla > 55 ? "text-white" : "text-foreground")}
      style={{ background: `color-mix(in oklab, var(--viz-secuencial) ${mezcla}%, var(--card))` }}
      title={`${titulo}: ${nombre} ${formatoTasa(celda.valor)}${detalle}`}
    >
      {formatoTasa(celda.valor)}
      {celda.corridas.length > 1 && <span className="ml-1 text-[10px] opacity-80">×{celda.corridas.length}</span>}
    </td>
  );
}

function Leyenda() {
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-muted-foreground">
      <span className="flex items-center gap-2">
        0
        <span
          aria-hidden
          className="h-2.5 w-28 rounded-sm"
          style={{
            background: `linear-gradient(to right, color-mix(in oklab, var(--viz-secuencial) 8%, var(--card)), color-mix(in oklab, var(--viz-secuencial) 88%, var(--card)))`,
          }}
        />
        1 · media de las corridas de la fase
      </span>
      <span>
        <span className="font-medium text-foreground">×3</span> corridas
      </span>
      <span className="flex items-center gap-1.5">
        <span aria-hidden className="inline-block h-3 w-5 rounded-sm border border-dashed" /> criterios no congelados
      </span>
      <span>
        <span className="font-medium text-foreground">—</span> ninguna corrida llegó a medirla
      </span>
    </div>
  );
}

const ESTILO: Record<string, string> = { por_capas: "por capas", hexagonal: "hexagonal" };

/** Las corridas de una fase, con lo que mide cada métrica y lo que costó. */
function DetalleFase({ fase }: { fase: FaseRegresion }) {
  return (
    <section aria-label={`Corridas de ${fase.fase}`} className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold">
        {fase.fase} · {fase.titulo}
        {fase.fecha && <span className="ml-2 text-xs font-normal text-muted-foreground">{formatearFecha(fase.fecha)}</span>}
      </h3>
      <div className="overflow-x-auto rounded-lg border">
        <table className="w-full text-sm">
          <thead className="bg-muted/50 text-xs text-muted-foreground">
            <tr>
              {["Caso", "Corrida", "Estilo", "Estado", "Nivel Docker", "Conformes", "Tasa real", "Tasa semántica", "Criterios", "Costo", "Duración"].map(
                (t) => (
                  <th key={t} scope="col" className="px-2 py-1.5 text-left font-medium whitespace-nowrap">
                    {t}
                  </th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {fase.casos.flatMap((caso) =>
              caso.corridas.map((c) => (
                <tr key={`${caso.caso}-${c.corrida}`} className="border-t">
                  <td className="px-2 py-1.5 whitespace-nowrap">{caso.nombre}</td>
                  <td className="px-2 py-1.5 font-mono text-xs">{c.corrida}</td>
                  <td className="px-2 py-1.5 text-xs whitespace-nowrap">
                    {ESTILO[c.estilo ?? "por_capas"] ?? c.estilo}
                    {c.semilla && (
                      <span className="block text-muted-foreground" title={c.semilla}>
                        desde el PIM de {c.semilla.split("/")[2]}
                      </span>
                    )}
                    {caso.recomendacion_arq && (
                      <span className="block text-muted-foreground">
                        ARQ recomienda {ESTILO[caso.recomendacion_arq] ?? caso.recomendacion_arq}
                      </span>
                    )}
                  </td>
                  <td className="px-2 py-1.5">
                    <EstadoEjecucion estado={c.estado} />
                  </td>
                  <td className="px-2 py-1.5 tabular-nums">{c.nivel_docker ?? "—"}</td>
                  <td className="px-2 py-1.5 tabular-nums">{c.rutas != null ? `${c.conformes ?? 0}/${c.rutas}` : "—"}</td>
                  <td className="px-2 py-1.5 tabular-nums">{formatoTasa(c.tasa_real)}</td>
                  <td className="px-2 py-1.5 tabular-nums">{formatoTasa(c.tasa_semantica)}</td>
                  <td className="px-2 py-1.5 tabular-nums" title={c.criterios_congelados ? "criterios del dueño congelados" : "criterios del plan de la corrida"}>
                    {c.criterios ?? "—"}
                    {c.criterios && !c.criterios_congelados && <span className="ml-1 text-xs text-muted-foreground">(plan)</span>}
                  </td>
                  <td className="px-2 py-1.5 whitespace-nowrap tabular-nums">{formatoUsd(c.costo_usd)}</td>
                  <td className="px-2 py-1.5 whitespace-nowrap tabular-nums">
                    {c.segundos != null ? `${Math.round(c.segundos / 60)} min` : "—"}
                  </td>
                </tr>
              )),
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
