"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Selector } from "@/components/selector";
import { api } from "@/lib/api";
import { casoDe, FILTROS_ESTADO, filtrarEjecuciones, hayEnCurso, type FiltroEstado } from "@/lib/historial";

import { TablaEjecuciones } from "./tabla-ejecuciones";

/** Historial de ejecuciones; se refresca solo mientras alguna sigue en marcha. */
export function Historial({ limite = 50, filtros = false }: { limite?: number; filtros?: boolean }) {
  const consulta = useQuery({
    queryKey: ["ejecuciones", limite],
    queryFn: () => api.listarEjecuciones(limite),
    refetchInterval: (q) => (hayEnCurso(q.state.data) ? 5_000 : false),
  });
  const corpus = useQuery({ queryKey: ["corpus"], queryFn: api.corpus, staleTime: 60_000, enabled: filtros });
  const [caso, setCaso] = useState("");
  const [estado, setEstado] = useState<FiltroEstado>("todos");

  if (consulta.isPending) return <p className="text-sm text-muted-foreground">Cargando…</p>;
  if (consulta.error) return <p className="text-sm text-destructive">{consulta.error.message}</p>;
  if (consulta.data.length === 0)
    return <p className="text-sm text-muted-foreground">Todavía no hay ejecuciones registradas.</p>;

  const casos = [...new Set(consulta.data.map(casoDe).filter((c): c is string => c !== null))];
  const titulos = new Map((corpus.data ?? []).map((c) => [c.nombre, c.titulo]));
  const visibles = filtros ? filtrarEjecuciones(consulta.data, { caso: caso || null, estado }) : consulta.data;

  return (
    <div className="flex flex-col gap-3">
      {filtros && (
        <div className="flex flex-wrap items-center gap-2">
          <Selector
            etiqueta="Filtrar por caso"
            valor={caso}
            onCambio={setCaso}
            destacado={caso !== ""}
            className="w-auto min-w-56"
            opciones={[
              { valor: "", etiqueta: "Todos los casos" },
              ...casos.map((c) => ({ valor: c, etiqueta: titulos.get(c) ?? c })),
            ]}
          />
          <Selector
            etiqueta="Filtrar por estado"
            valor={estado === "todos" ? "" : estado}
            onCambio={(v) => setEstado((v || "todos") as FiltroEstado)}
            destacado={estado !== "todos"}
            className="w-auto min-w-56"
            opciones={Object.entries(FILTROS_ESTADO).map(([clave, f]) => ({
              valor: clave === "todos" ? "" : clave,
              etiqueta: f.etiqueta,
            }))}
          />
          <span className="text-sm text-muted-foreground">
            {visibles.length} de {consulta.data.length}
          </span>
        </div>
      )}
      <TablaEjecuciones ejecuciones={visibles} />
    </div>
  );
}
