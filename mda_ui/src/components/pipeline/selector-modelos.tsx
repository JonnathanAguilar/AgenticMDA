"use client";

import { useQuery } from "@tanstack/react-query";

import { Selector } from "@/components/selector";
import { api } from "@/lib/api";

import { PRESENTACION_CAPAS } from "@/lib/capas";
import { CAPAS, type Capa } from "@/lib/eventos";

import { EtiquetaCapa } from "./etiqueta-capa";

function nombreCapa(capa: string): string {
  return (CAPAS as readonly string[]).includes(capa) ? PRESENTACION_CAPAS[capa as Capa].corto : capa;
}

export type SeleccionModelos = Record<string, string>;

/** Solo las capas con un modelo elegido; vacío, `null` (cada capa usa el suyo). */
export function peticionDeModelos(seleccion: SeleccionModelos): Record<string, string> | null {
  const elegidos = Object.fromEntries(Object.entries(seleccion).filter(([, modelo]) => modelo));
  return Object.keys(elegidos).length ? elegidos : null;
}

/** Modelo por capa (ADR-023); solo las capas asignadas en el servidor. */
export function SelectorModelos({
  seleccion,
  onCambio,
}: {
  seleccion: SeleccionModelos;
  onCambio: (seleccion: SeleccionModelos) => void;
}) {
  const catalogo = useQuery({ queryKey: ["modelos"], queryFn: api.modelos });

  if (catalogo.error) {
    return <p className="text-sm text-destructive">No se pudieron cargar los modelos: {catalogo.error.message}</p>;
  }
  if (!catalogo.data) return null;

  const { modelos, capas, por_defecto, asignacion_configurada } = catalogo.data;
  const elegibles = capas.filter((capa) => capa in asignacion_configurada);
  const fijas = capas.filter((capa) => !(capa in asignacion_configurada));
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-2 text-sm font-medium">
        Modelo por capa{" "}
        <span className="font-normal text-muted-foreground">· selección del Capítulo 6</span>
      </legend>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-7">
        {elegibles.map((capa) => {
          const asignado = asignacion_configurada[capa] ?? por_defecto;
          return (
            <div key={capa} className="flex flex-col gap-1">
              <EtiquetaCapa capa={capa} htmlFor={`modelo-${capa}`} />
              <Selector
                id={`modelo-${capa}`}
                valor={seleccion[capa] ?? ""}
                onCambio={(valor) => onCambio({ ...seleccion, [capa]: valor })}
                destacado={Boolean(seleccion[capa])}
                opciones={[
                  { valor: "", etiqueta: asignado },
                  ...modelos.map((m) => ({
                    valor: m.nombre,
                    deshabilitada: !m.disponible,
                    etiqueta: (
                      <span className="flex w-full items-baseline justify-between gap-3">
                        {m.nombre}
                        <span className="text-xs text-muted-foreground tabular-nums">
                          {m.disponible
                            ? m.entrada_usd_millon != null && m.salida_usd_millon != null
                              ? `$${m.entrada_usd_millon} / $${m.salida_usd_millon}`
                              : ""
                            : "sin clave"}
                        </span>
                      </span>
                    ),
                  })),
                ]}
              />
            </div>
          );
        })}
      </div>
      <p className="text-xs text-muted-foreground">
        {fijas.length > 0 && (
          <>
            {fijas.map(nombreCapa).join(", ")} usan siempre {por_defecto}.{" "}
          </>
        )}
        Tarifas en USD por millón de tokens (entrada / salida); la ejecución registra el modelo de
        cada capa.
      </p>
    </fieldset>
  );
}
