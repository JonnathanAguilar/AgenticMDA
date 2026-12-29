"use client";

import { CircleCheck, CircleDashed, CircleMinus, CircleX, Info, TriangleAlert } from "lucide-react";

import {
  AGENTES_OE3,
  escalera,
  formatoDia,
  formatoTasa,
  formatoUsd,
  NOMBRE_METRICA_OE3,
  proveedorDe,
  type EstadoPeldano,
  type Peldano,
  type Resultados,
  type UmbralAgente,
} from "@/lib/resultados";
import { cn } from "@/lib/utils";

/** Qué decide cada agente del OE3, en palabras del usuario del pipeline. */
const QUE_HACE: Record<string, string> = {
  CIM: "Modela el negocio: glosario, actores, historias y reglas, desde la lista de requisitos aprobada.",
  PIM: "Formaliza el negocio en entidades, operaciones y OCL; de él se deriva el PSM sin LLM.",
  CODE: "Escribe solo los cuerpos de las operaciones que el motor no deriva del OCL.",
};

const ESTADOS: Record<EstadoPeldano, { etiqueta: string; icono: React.ElementType; clase: string }> = {
  pendiente: { etiqueta: "Por evaluar", icono: CircleDashed, clase: "text-muted-foreground" },
  elegido: { etiqueta: "Elegido: el más barato que cumple", icono: CircleCheck, clase: "text-estado-exito-texto" },
  no_cumple: { etiqueta: "No cumple", icono: CircleX, clase: "text-estado-error-texto" },
  sin_evaluar: { etiqueta: "No hizo falta evaluarlo", icono: CircleMinus, clase: "text-muted-foreground" },
  mejor_no_conforme: { etiqueta: "Ninguno cumple: el mejor, no conforme", icono: TriangleAlert, clase: "text-estado-aviso-texto" },
};

/** Escalera del OE3 por agente (ADR-023): el primer modelo que cumple los umbrales. */
export function EscaleraOe3({ oe3 }: { oe3: Resultados["oe3"] }) {
  const { umbrales, piloto, escalado } = oe3;
  const registrados = umbrales.estado === "registrado";
  return (
    <div className="flex flex-col gap-4">
      <div
        role="status"
        className={cn(
          "flex items-start gap-2 rounded-lg border p-3 text-sm",
          registrados ? "border-estado-exito/40 bg-estado-exito/5" : "border-estado-aviso/50 bg-estado-aviso/10",
        )}
      >
        {registrados ? (
          <CircleCheck className="mt-0.5 size-4 shrink-0 text-estado-exito-texto" aria-hidden />
        ) : (
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-estado-aviso-texto" aria-hidden />
        )}
        <p>
          {registrados ? (
            <>
              Umbrales v{umbrales.version} <strong>registrados</strong> el {formatoDia(umbrales.fecha_registro)}: desde entonces no
              cambian.
            </>
          ) : (
            <>
              Umbrales v{umbrales.version} <strong>propuestos</strong> el {formatoDia(umbrales.fecha_propuesta)}, antes de ver
              resultados. Se registran antes de la primera corrida del OE3 y desde entonces no cambian.
            </>
          )}
        </p>
      </div>

      {!escalado && piloto && (
        <p className="flex items-start gap-2 text-sm text-muted-foreground">
          <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
          <span>
            El escalado aún no corre. El orden de cada escalera es el costo medio por ensayo medido en el piloto
            exploratorio (caso {piloto.caso}, un ensayo por modelo), que no entra en los resultados. Los modelos sin
            pilotear son los más caros y quedan al final.
          </span>
        </p>
      )}
      <p className="text-sm">
        En cada agente, los modelos se prueban del más barato al más caro con {umbrales.casos.length || "los"} casos ×{" "}
        {umbrales.repeticiones ?? "?"} repeticiones, y se elige el primero que alcanza <strong>todos</strong> sus
        umbrales. Si ninguno los alcanza, se propone el de mayor validez, marcado como no conforme.
      </p>

      <div className="grid gap-4 lg:grid-cols-3">
        {AGENTES_OE3.map((agente) => (
          <TarjetaAgente
            key={agente}
            agente={agente}
            umbral={umbrales.agentes[agente]}
            peldanos={escalera(agente, oe3)}
            reducidos={umbrales.repeticiones_reducidas}
            repeticiones={umbrales.repeticiones}
          />
        ))}
      </div>
    </div>
  );
}

function TarjetaAgente({
  agente,
  umbral,
  peldanos,
  reducidos,
  repeticiones,
}: {
  agente: string;
  umbral: UmbralAgente | undefined;
  peldanos: Peldano[];
  reducidos: { modelos: string[]; repeticiones: number } | null;
  repeticiones: number | null;
}) {
  const maximo = Math.max(...peldanos.map((p) => p.costo ?? 0), 0);
  return (
    <section aria-label={`Escalera de ${agente}`} className="flex flex-col gap-3 rounded-xl border bg-card p-4">
      <div>
        <h3 className="font-semibold">{agente}</h3>
        <p className="text-xs text-muted-foreground">{QUE_HACE[agente]}</p>
      </div>

      {umbral && (
        <dl className="flex flex-col gap-1 rounded-lg bg-muted/50 p-2.5 text-xs">
          <div className="flex justify-between gap-2">
            <dt>Validez (artefacto entregado)</dt>
            <dd className="tabular-nums">≥ {formatoTasa(umbral.validez)}</dd>
          </div>
          {Object.entries(umbral.metricas).map(([nombre, m]) => (
            <div key={nombre} className="flex justify-between gap-2" title={m.definicion}>
              <dt>
                {NOMBRE_METRICA_OE3[nombre] ?? nombre}
                {m.principal && <span className="ml-1 text-muted-foreground">(principal)</span>}
              </dt>
              <dd className="tabular-nums">≥ {formatoTasa(m.umbral)}</dd>
            </div>
          ))}
        </dl>
      )}

      <ol className="flex flex-col gap-1.5">
        {peldanos.map((p, i) => {
          const estado = ESTADOS[p.estado];
          const Icono = estado.icono;
          return (
            <li
              key={p.modelo}
              className={cn(
                "flex flex-col gap-1 rounded-lg border px-2.5 py-2",
                p.estado === "elegido" && "border-estado-exito/60 bg-estado-exito/5",
              )}
            >
              <div className="flex items-center gap-2">
                <span className="w-4 text-xs text-muted-foreground tabular-nums">{i + 1}</span>
                <span className="min-w-0 flex-1 truncate font-mono text-xs font-medium" title={p.modelo}>
                  {p.modelo}
                </span>
                <span className="text-[11px] text-muted-foreground">{proveedorDe(p.modelo)}</span>
                <Icono className={cn("size-4 shrink-0", estado.clase)} aria-label={estado.etiqueta} />
              </div>
              <div className="flex items-center gap-2 pl-6">
                {p.costo != null ? (
                  <>
                    <span aria-hidden className="h-1.5 w-20 shrink-0 rounded-full bg-muted">
                      <span
                        className="block h-full rounded-full bg-viz-secuencial"
                        style={{ width: `${Math.max(4, (p.costo / maximo) * 100)}%` }}
                      />
                    </span>
                    <span className="text-[11px] whitespace-nowrap text-muted-foreground tabular-nums">
                      {formatoUsd(p.costo)} por ensayo
                    </span>
                  </>
                ) : (
                  <span className="text-[11px] text-muted-foreground">sin piloto</span>
                )}
                {reducidos?.modelos.includes(p.modelo) && (
                  <span className="ml-auto text-[11px] text-muted-foreground" title="Decisión del 19-oct por presupuesto">
                    {reducidos.repeticiones} rep.{repeticiones ? ` (no ${repeticiones})` : ""}
                  </span>
                )}
              </div>
              {p.estado !== "pendiente" && (
                <p className={cn("pl-6 text-[11px]", estado.clase)}>
                  {estado.etiqueta}
                  {p.paso && p.estado !== "elegido" && `: ${p.paso.motivo}`}
                </p>
              )}
              {p.paso?.metricas_v2 && (
                <p className="pl-6 text-[11px] text-muted-foreground tabular-nums">
                  validez {formatoTasa(p.paso.exito_final)}
                  {umbral &&
                    Object.keys(umbral.metricas).map(
                      (m) => ` · ${NOMBRE_METRICA_OE3[m] ?? m} ${formatoTasa(p.paso?.metricas_v2?.[m] ?? null)}`,
                    )}
                </p>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
