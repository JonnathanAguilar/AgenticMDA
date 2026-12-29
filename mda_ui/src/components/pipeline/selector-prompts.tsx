"use client";

import { useQueries, useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Selector } from "@/components/selector";
import { api } from "@/lib/api";
import { type Agente, AGENTES, type SeleccionPrompts } from "@/lib/prompts";
import { cn } from "@/lib/utils";

import { EtiquetaCapa } from "./etiqueta-capa";

/** `"CIM:borrador,PIM:2"` -> `{ CIM: "borrador", PIM: "2" }`; ignora lo que no entienda. */
export function seleccionDesdeUrl(valor: string | null): SeleccionPrompts {
  const seleccion: SeleccionPrompts = {};
  for (const parte of (valor ?? "").split(",")) {
    const [agente, version] = parte.split(":");
    if ((AGENTES as readonly string[]).includes(agente) && (version === "borrador" || /^\d+$/.test(version ?? ""))) {
      seleccion[agente as Agente] = version;
    }
  }
  return seleccion;
}

/** Versión de prompts por agente; un borrador marca la ejecución (ADR-018). */
export function SelectorPrompts({
  seleccion,
  onCambio,
}: {
  seleccion: SeleccionPrompts;
  onCambio: (seleccion: SeleccionPrompts) => void;
}) {
  const resumen = useQuery({ queryKey: ["prompts"], queryFn: api.prompts });
  const historiales = useQueries({
    queries: AGENTES.map((agente) => ({
      queryKey: ["historial-prompts", agente],
      queryFn: () => api.historialPrompts(agente),
    })),
  });

  if (resumen.error) {
    return <p className="text-sm text-destructive">No se pudieron cargar los prompts: {resumen.error.message}</p>;
  }

  const conBorrador = AGENTES.filter((a) => seleccion[a] === "borrador");

  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-2 text-sm font-medium">Versión de prompts por agente</legend>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
        {AGENTES.map((agente, i) => {
          const fila = resumen.data?.find((p) => p.agente === agente);
          const versiones = historiales[i].data?.versiones ?? [];
          return (
            <div key={agente} className="flex flex-col gap-1">
              <EtiquetaCapa capa={agente} htmlFor={`prompt-${agente}`} />
              <Selector
                id={`prompt-${agente}`}
                valor={seleccion[agente] ?? ""}
                onCambio={(valor) => onCambio({ ...seleccion, [agente]: valor })}
                destacado={Boolean(seleccion[agente])}
                className={cn(seleccion[agente] === "borrador" && "border-estado-aviso")}
                opciones={[
                  { valor: "", etiqueta: `Activa${fila ? ` (v${fila.version_activa})` : ""}` },
                  ...(fila?.borrador != null ? [{ valor: "borrador", etiqueta: `Borrador (v${fila.borrador})` }] : []),
                  ...versiones
                    .filter((v) => v.estado === "publicada" && !v.activa)
                    .map((v) => ({ valor: String(v.version), etiqueta: `v${v.version}` })),
                ]}
              />
            </div>
          );
        })}
      </div>
      <p className="text-xs text-muted-foreground">
        {conBorrador.length > 0
          ? `Con borrador en ${conBorrador.join(", ")}: la ejecución guarda una copia del texto y queda marcada como prueba. Los experimentos solo aceptan versiones publicadas.`
          : "Cada ejecución registra la versión y el hash de los prompts con que corrió."}{" "}
        <Link href="/prompts" className="text-primary hover:underline">
          Editar prompts
        </Link>
      </p>
    </fieldset>
  );
}
