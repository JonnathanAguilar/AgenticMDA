"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { formatearFecha } from "@/components/pipeline/etiquetas";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

import { EscaleraOe3 } from "./escalera-oe3";
import { RegresionPorFase } from "./regresion-por-fase";
import { TrazabilidadAgregada } from "./trazabilidad-agregada";

type Vista = "regresion" | "oe3" | "trazabilidad";

const VISTAS: { clave: Vista; nombre: string; descripcion: string }[] = [
  {
    clave: "regresion",
    nombre: "Regresión por fase",
    descripcion: "Cómo cambió la aplicación generada en cada fase del desarrollo, con los mismos casos.",
  },
  {
    clave: "oe3",
    nombre: "Modelo por agente (OE3)",
    descripcion: "Para cada agente, el modelo más barato que cumple todos sus umbrales.",
  },
  {
    clave: "trazabilidad",
    nombre: "Trazabilidad",
    descripcion: "Hasta dónde llega cada requisito, de dónde sale cada cuerpo y qué criterios del dueño se cumplen.",
  },
];

/**
 * Los resultados de la tesis en una página: se leen de `GET /resultados`, que consolida
 * lo guardado (regresiones, OE3, artefactos de cada corrida) sin invocar a ningún modelo.
 */
export function PaginaResultados() {
  const consulta = useQuery({ queryKey: ["resultados"], queryFn: api.resultados, staleTime: 60_000 });
  const [vista, setVista] = useState<Vista>("regresion");
  const actual = VISTAS.find((v) => v.clave === vista)!;

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-xl font-semibold">Resultados</h1>
        <p className="text-sm text-muted-foreground">
          Lo medido hasta ahora, consolidado de lo guardado sin invocar a ningún modelo.
          {consulta.data && <> Datos del {formatearFecha(consulta.data.generado)}.</>} Tras una regresión o una etapa
          del OE3 se actualizan con <code className="font-mono text-xs">python scripts/consolidar_resultados.py</code>.
        </p>
      </div>

      {consulta.isPending && (
        <div className="flex flex-col gap-3" aria-busy>
          <div className="h-9 w-96 max-w-full animate-pulse rounded-md bg-muted" />
          <div className="h-72 animate-pulse rounded-lg bg-muted" />
        </div>
      )}
      {consulta.error && (
        <p className="rounded-lg border border-estado-aviso/50 bg-estado-aviso/10 p-3 text-sm">
          {consulta.error.message}
        </p>
      )}

      {consulta.data && (
        <>
          <div role="tablist" className="flex flex-wrap gap-1 border-b">
            {VISTAS.map((v) => (
              <button
                key={v.clave}
                role="tab"
                type="button"
                aria-selected={vista === v.clave}
                onClick={() => setVista(v.clave)}
                className={cn(
                  "-mb-px border-b-2 px-3 py-2 text-sm",
                  vista === v.clave
                    ? "border-foreground font-medium"
                    : "border-transparent text-muted-foreground hover:text-foreground",
                )}
              >
                {v.nombre}
              </button>
            ))}
          </div>
          <p className="-mt-1 text-sm text-muted-foreground">{actual.descripcion}</p>
          <div role="tabpanel" aria-label={actual.nombre}>
            {vista === "regresion" && <RegresionPorFase datos={consulta.data.regresion} />}
            {vista === "oe3" && <EscaleraOe3 oe3={consulta.data.oe3} />}
            {vista === "trazabilidad" && <TrazabilidadAgregada fases={consulta.data.regresion.fases} />}
          </div>
        </>
      )}
    </div>
  );
}
