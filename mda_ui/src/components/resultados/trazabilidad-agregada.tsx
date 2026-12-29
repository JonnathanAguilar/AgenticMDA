"use client";

import { useState } from "react";

import { Selector } from "@/components/selector";
import {
  criteriosCongelados,
  ESLABONES,
  fasesConTraza,
  porcentaje,
  trazaDeFase,
  type FaseRegresion,
  type TrazaCorrida,
} from "@/lib/resultados";

const ORIGENES = [
  { clave: "plantilla", nombre: "Plantilla", color: "bg-viz-1" },
  { clave: "ocl", nombre: "Derivado del OCL", color: "bg-viz-3" },
  { clave: "llm", nombre: "Escrito por el LLM", color: "bg-viz-2" },
] as const;

/** Trazabilidad de un lote de regresión sumada por caso. */
export function TrazabilidadAgregada({ fases }: { fases: FaseRegresion[] }) {
  const disponibles = fasesConTraza(fases);
  const [elegida, setElegida] = useState(disponibles[0]?.fase ?? "");
  const fase = disponibles.find((f) => f.fase === elegida) ?? disponibles[0];
  if (!fase) return <p className="text-sm text-muted-foreground">Ninguna corrida guardó sus artefactos.</p>;
  const { casos, total } = trazaDeFase(fase);
  // Antes de M5 los criterios los escribía el plan de cada corrida, no el dueño.
  const delDueno = criteriosCongelados(fase);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <Selector
          etiqueta="Fase"
          valor={fase.fase}
          onCambio={setElegida}
          opciones={disponibles.map((f) => ({ valor: f.fase, etiqueta: `${f.fase} · ${f.titulo}` }))}
          className="w-auto min-w-72"
        />
        <span className="text-xs text-muted-foreground">Con varias corridas por caso, se suman.</span>
      </div>

      {total && <Resumen total={total} delDueno={delDueno} />}

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span className="font-medium text-foreground">Cuerpos:</span>
        {ORIGENES.map((o) => (
          <span key={o.clave} className="flex items-center gap-1.5">
            <span aria-hidden className={`size-2.5 rounded-sm ${o.color}`} /> {o.nombre}
          </span>
        ))}
      </div>

      <div className="overflow-x-auto rounded-lg border">
        <table className="w-full text-sm">
          <caption className="sr-only">Trazabilidad de {fase.fase} por caso</caption>
          <thead className="bg-muted/50 text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="px-2 py-1.5 text-left font-medium">
                Caso
              </th>
              <th scope="col" className="px-2 py-1.5 text-right font-medium" title="Requisitos funcionales aprobados">
                RF
              </th>
              {ESLABONES.map((e) => (
                <th key={e.clave} scope="col" className="min-w-28 px-2 py-1.5 text-left font-medium" title={e.detalle}>
                  {e.nombre}
                </th>
              ))}
              <th scope="col" className="min-w-40 px-2 py-1.5 text-left font-medium">
                Cuerpos
              </th>
              <th scope="col" className="px-2 py-1.5 text-left font-medium whitespace-nowrap">
                {delDueno ? "Criterios del dueño" : "Criterios del plan"}
              </th>
            </tr>
          </thead>
          <tbody>
            {casos.map((c) => (
              <Fila key={c.caso} nombre={c.nombre} corridas={c.corridas} traza={c.traza} />
            ))}
            {total && casos.length > 1 && <Fila nombre="Total" traza={total} destacada />}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted-foreground">
        Un requisito avanza un eslabón solo si todas sus historias (y todas sus operaciones) lo hacen. Pasa el cursor
        por cada encabezado para ver qué exige.
      </p>
    </div>
  );
}

/** Lo que dice la fase en una frase: dónde se pierde la cadena y cuánto escribió el LLM. */
function Resumen({ total, delDueno }: { total: TrazaCorrida; delDueno: boolean }) {
  const cuerpos = total.cuerpos.plantilla + total.cuerpos.ocl + total.cuerpos.llm;
  return (
    <p className="text-sm">
      De <strong>{total.requisitos}</strong> requisitos funcionales, <strong>{total.con_operacion}</strong> llegan a
      una operación del PIM ({porcentaje(total.con_operacion, total.requisitos)}),{" "}
      <strong>{total.con_ruta}</strong> a una ruta probada y <strong>{total.conformes}</strong> a rutas que responden lo
      esperado ({porcentaje(total.conformes, total.requisitos)}). El LLM escribió <strong>{total.cuerpos.llm}</strong>{" "}
      de {cuerpos} cuerpos ({porcentaje(total.cuerpos.llm, cuerpos)}); el resto se derivó sin él.
      {total.criterios && (
        <>
          {" "}
          Se cumplen <strong>{total.criterios.cumplidos}</strong> de {total.criterios.total}{" "}
          {delDueno ? "criterios del dueño" : "criterios que escribió el plan de cada corrida (no congelados)"} (
          {porcentaje(total.criterios.cumplidos, total.criterios.total)}).
        </>
      )}
    </p>
  );
}

function Fila({
  nombre,
  corridas,
  traza,
  destacada = false,
}: {
  nombre: string;
  corridas?: number;
  traza: TrazaCorrida;
  destacada?: boolean;
}) {
  return (
    <tr className={destacada ? "border-t-2 font-medium" : "border-t"}>
      <th scope="row" className="px-2 py-2 text-left font-normal whitespace-nowrap">
        <span className={destacada ? "font-semibold" : undefined}>{nombre}</span>
        {corridas != null && corridas > 1 && <span className="ml-1 text-xs text-muted-foreground">×{corridas}</span>}
      </th>
      <td className="px-2 py-2 text-right tabular-nums">{traza.requisitos}</td>
      {ESLABONES.map((e) => (
        <td key={e.clave} className="px-2 py-2">
          <Eslabon
            valor={traza[e.clave]}
            total={traza.requisitos}
            sinDocker={!traza.con_docker && (e.clave === "con_ruta" || e.clave === "conformes")}
          />
        </td>
      ))}
      <td className="px-2 py-2">
        <Cuerpos cuerpos={traza.cuerpos} />
      </td>
      <td className="px-2 py-2 tabular-nums whitespace-nowrap">
        {traza.criterios ? (
          <>
            {traza.criterios.cumplidos}/{traza.criterios.total}
            <span className="ml-1 text-xs text-muted-foreground">
              {porcentaje(traza.criterios.cumplidos, traza.criterios.total)}
            </span>
          </>
        ) : (
          <span className="text-muted-foreground">—</span>
        )}
      </td>
    </tr>
  );
}

function Eslabon({ valor, total, sinDocker }: { valor: number; total: number; sinDocker: boolean }) {
  if (sinDocker) return <span className="text-xs text-muted-foreground">sin Macro-QA</span>;
  const fraccion = total ? valor / total : 0;
  return (
    <div className="flex flex-col gap-1" title={`${valor} de ${total} (${porcentaje(valor, total)})`}>
      <span className="text-xs tabular-nums">
        {valor}/{total}
      </span>
      <span className="h-1.5 w-full rounded-full bg-muted">
        <span className="block h-full rounded-full bg-viz-secuencial" style={{ width: `${fraccion * 100}%` }} />
      </span>
    </div>
  );
}

/** Barra apilada plantilla / OCL / LLM, con 2 px entre segmentos y los números a la vista. */
function Cuerpos({ cuerpos }: { cuerpos: TrazaCorrida["cuerpos"] }) {
  const total = cuerpos.plantilla + cuerpos.ocl + cuerpos.llm;
  if (!total) return <span className="text-xs text-muted-foreground">—</span>;
  const texto = ORIGENES.map((o) => `${o.nombre}: ${cuerpos[o.clave]}`).join(", ");
  return (
    <div className="flex flex-col gap-1" title={texto}>
      <span className="flex h-2.5 w-full gap-0.5" aria-label={texto} role="img">
        {ORIGENES.filter((o) => cuerpos[o.clave] > 0).map((o) => (
          <span
            key={o.clave}
            className={`h-full rounded-sm ${o.color}`}
            style={{ width: `${(cuerpos[o.clave] / total) * 100}%` }}
          />
        ))}
      </span>
      <span className="text-[11px] text-muted-foreground tabular-nums">
        {cuerpos.plantilla} · {cuerpos.ocl} · {cuerpos.llm}
      </span>
    </div>
  );
}
