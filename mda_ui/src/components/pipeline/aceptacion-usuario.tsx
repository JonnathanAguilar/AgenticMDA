import type { Tono } from "@/lib/api";
import {
  type CriterioAceptacion,
  type EstadoCriterio,
  type ResumenAceptacion,
  ordenarAceptacion,
} from "@/lib/artefactos";
import { cn } from "@/lib/utils";

import { Tonal } from "./etiquetas";

export const TONO_CRITERIO: Record<EstadoCriterio, Tono> = {
  cumple: "exito",
  no_cumple: "error",
  no_verificable: "neutro",
  no_ejecutado: "aviso",
};

export const ETIQUETA_CRITERIO: Record<EstadoCriterio, string> = {
  cumple: "cumple",
  no_cumple: "no cumple",
  no_verificable: "no verificable",
  no_ejecutado: "no ejecutado",
};

/** Criterios de aceptación del usuario como escenarios ejecutados contra el sistema. */
export function AceptacionUsuario({ aceptacion }: { aceptacion: ResumenAceptacion }) {
  const comprobados = aceptacion.cumplidos + aceptacion.no_cumplidos;
  const congelados = aceptacion.congelados;
  const { porHistoria, fallan, noVerificables, cumplen } = ordenarAceptacion(aceptacion.criterios);
  return (
    <div className="flex flex-col gap-3">
      {congelados && (
        <p className="text-sm">
          Criterios congelados del caso <span className="font-mono">{congelados.caso}</span> v{congelados.version}:{" "}
          <b>{aceptacion.cumplidos}</b> de <b>{aceptacion.criterios.length}</b> se cumplen (
          {((aceptacion.tasa_aceptacion ?? 0) * 100).toFixed(0)} %).{" "}
          <span className="font-mono text-xs text-muted-foreground" title={congelados.sha256}>
            sha256 {congelados.sha256.slice(0, 12)}…
          </span>
        </p>
      )}
      <p className="text-sm">
        <b>{aceptacion.cumplidos}</b> de <b>{comprobados}</b> criterios comprobados se cumplen (
        {(aceptacion.tasa_cumplimiento * 100).toFixed(0)} %) · {aceptacion.no_verificables} no verificables
        desde la API · {aceptacion.no_ejecutados} no ejecutados
      </p>
      {aceptacion.error && (
        <p className="text-xs text-muted-foreground">El agente de aceptación no produjo un plan válido: {aceptacion.error}</p>
      )}

      {porHistoria.length > 0 && (
        <div className="flex flex-wrap gap-1.5" aria-label="Resumen por historia">
          {porHistoria.map(([historia, conteo]) => {
            const total = conteo.cumple + conteo.no_cumple + conteo.no_verificable + conteo.no_ejecutado;
            const falla = conteo.no_cumple + conteo.no_ejecutado > 0;
            return (
              <span
                key={historia}
                title={`${historia}: ${conteo.cumple} cumplen, ${conteo.no_cumple} no cumplen, ${conteo.no_verificable} no verificables, ${conteo.no_ejecutado} no ejecutados`}
                className={cn(
                  "flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-xs tabular-nums",
                  falla ? "border-destructive/40 bg-destructive/5" : "border-estado-exito/40 bg-estado-exito/5",
                )}
              >
                <span className="font-mono">{historia}</span>
                <span className={falla ? "text-destructive" : "text-estado-exito-texto"}>
                  {conteo.cumple}/{total}
                </span>
              </span>
            );
          })}
        </div>
      )}

      {fallan.length > 0 ? (
        <section className="flex flex-col gap-2">
          <h4 className="text-sm font-medium text-destructive">Lo que falla ({fallan.length})</h4>
          <ListaCriterios criterios={fallan} abiertos />
        </section>
      ) : (
        aceptacion.criterios.length > 0 && (
          <p className="text-sm text-estado-exito-texto">Ningún criterio comprobado falla.</p>
        )
      )}

      {noVerificables.length > 0 && (
        <details className="rounded-lg border p-2">
          <summary className="cursor-pointer text-sm select-none">
            No verificables desde la API ({noVerificables.length})
          </summary>
          <div className="mt-2">
            <ListaCriterios criterios={noVerificables} />
          </div>
        </details>
      )}

      {cumplen.length > 0 && (
        <details className="rounded-lg border p-2">
          <summary className="cursor-pointer text-sm select-none">Se cumplen ({cumplen.length})</summary>
          <div className="mt-2">
            <ListaCriterios criterios={cumplen} />
          </div>
        </details>
      )}
    </div>
  );
}

function ListaCriterios({ criterios, abiertos = false }: { criterios: CriterioAceptacion[]; abiertos?: boolean }) {
  return (
    <ul className="flex flex-col gap-2">
      {criterios.map((c) => (
        <li key={`${c.historia}-${c.criterio}`} className="text-sm">
          <div className="flex flex-wrap items-baseline gap-2">
            <Tonal tono={TONO_CRITERIO[c.estado]}>{ETIQUETA_CRITERIO[c.estado]}</Tonal>
            <span className="font-mono text-xs text-muted-foreground">{c.historia}</span>
            <span>
              {c.criterio}. {c.texto}
            </span>
          </div>
          {(c.dado || c.motivo || c.pasos.length > 0) && (
            <details className="mt-1 ml-2 text-xs text-muted-foreground" open={abiertos}>
              <summary className="cursor-pointer select-none">{c.dado ? "Escenario" : "Motivo"}</summary>
              {c.dado && (
                <p className="mt-1">
                  <b>Dado</b> {c.dado} <b>Cuando</b> {c.cuando} <b>Entonces</b> {c.entonces}
                </p>
              )}
              {c.motivo && <p className="mt-1">{c.motivo}</p>}
              {c.pasos.length > 0 && (
                <ol className="mt-1 list-decimal pl-5 font-mono">
                  {c.pasos.map((paso, i) => (
                    <li key={i} className={paso.correcto ? "" : "text-red-700 dark:text-red-300"}>
                      {paso.operacion} {paso.metodo} {paso.ruta} → {paso.codigo ?? "—"}
                      {paso.detalle && <span className="block font-sans">{paso.detalle}</span>}
                    </li>
                  ))}
                </ol>
              )}
            </details>
          )}
        </li>
      ))}
    </ul>
  );
}
