"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Boxes, ShieldCheck, Workflow } from "lucide-react";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { api } from "@/lib/api";
import {
  actualizarEntidad,
  actualizarRelacion,
  agregarRelacion,
  eliminarRelacion,
} from "@/lib/modelo-edicion";
import { grafoPim, NATURALEZAS, TIPOS_LOGICOS, type CondicionPim, type Pim, type Psm } from "@/lib/modelo-visual";
import { normalizarCondicion } from "@/lib/ocl";
import { cn } from "@/lib/utils";

import { CodigoOcl } from "./codigo-ocl";
import { DescargasModelo } from "./descargas-modelo";
import { Diagrama, LeyendaDiagrama, type Seleccion } from "./diagrama";
import { AyudaEdicion, EditorEntidad, EditorRelacion, PanelEdicion } from "./editor-modelo";

/** El PIM: diagrama de clases y operaciones trazadas a sus historias. */
export function VistaPim({ pim, runId, onCambio }: { pim: Pim; runId?: string; onCambio?: (pim: Pim) => void }) {
  // El PSM puede no existir aún: sin él no hay políticas que marcar.
  const { data: psm } = useQuery({
    queryKey: ["artefacto", runId, "PSM", "politicas"],
    queryFn: () => api.artefacto<Psm>(runId!, "PSM"),
    enabled: Boolean(runId),
    retry: false,
  });
  const politicas = psm?.politicas;
  const grafo = useMemo(() => grafoPim(pim, politicas), [pim, politicas]);
  const [seleccion, setSeleccion] = useState<Seleccion>(null);

  return (
    <div className="flex flex-col gap-6">
      {pim.resumen && <p className="rounded-lg bg-muted/40 p-4 text-sm leading-relaxed">{pim.resumen}</p>}

      <section className="flex flex-col gap-2">
        <h3 className="flex items-center gap-2 font-semibold">
          <Boxes className="size-4" /> Entidades y relaciones
          <Badge variant="secondary">{pim.entidades.length}</Badge>
        </h3>
        <LeyendaDiagrama variante="entidad" />
        {runId && <DescargasModelo runId={runId} capa="PIM" />}
        {onCambio ? (
          <>
            <AyudaEdicion variante="entidad" />
            <Diagrama
              grafo={grafo}
              variante="entidad"
              seleccion={seleccion}
              onSeleccionar={setSeleccion}
              onConectar={({ origen, destino }) => {
                const nuevo = agregarRelacion(pim, { origen, destino });
                onCambio(nuevo);
                setSeleccion({ tipo: "linea", id: nuevo.relaciones.at(-1)!.identificador });
              }}
              panel={<PanelPim pim={pim} seleccion={seleccion} onSeleccionar={setSeleccion} onCambio={onCambio} />}
            />
          </>
        ) : (
          <Diagrama grafo={grafo} variante="entidad" />
        )}
      </section>

      <Invariantes pim={pim} />

      <section className="flex flex-col gap-3">
        <h3 className="flex items-center gap-2 font-semibold">
          <Workflow className="size-4" /> Operaciones
          <Badge variant="secondary">{pim.operaciones.length}</Badge>
        </h3>
        <div className="grid gap-3 lg:grid-cols-2">
          {pim.operaciones.map((op) => (
            <article key={op.identificador} className="flex flex-col gap-2 rounded-lg border bg-card p-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="secondary" className="font-mono">
                  {op.identificador}
                </Badge>
                <span className="font-mono text-sm font-semibold">{op.nombre}</span>
                {op.naturaleza && (
                  <Badge variant="secondary" title="Qué hace con su entidad: de esto sale su ruta en la API">
                    {NATURALEZAS[op.naturaleza]}
                  </Badge>
                )}
                <Badge variant="outline" className="ml-auto font-mono" title="Historia que la origina">
                  {op.origen_cim}
                </Badge>
                <Badge variant="outline" className="font-mono" title="Entidad a la que pertenece">
                  {op.entidad_propietaria}
                </Badge>
              </div>
              <p className="text-sm text-muted-foreground">{op.descripcion}</p>

              {op.entradas.length > 0 && (
                <div className="flex flex-wrap items-center gap-1 text-xs">
                  <span className="text-muted-foreground">Recibe:</span>
                  {op.entradas.map((e) => (
                    <Badge
                      key={e.nombre}
                      variant="outline"
                      className={cn("font-mono font-normal", e.obligatorio && "font-semibold")}
                      title={e.descripcion}
                    >
                      {e.nombre}: {e.tipo_elemento ?? TIPOS_LOGICOS[e.tipo_logico] ?? e.tipo_logico}
                      {e.tipo_logico === "lista" ? "[]" : ""}
                      {!e.obligatorio && "?"}
                    </Badge>
                  ))}
                </div>
              )}
              <p className="flex items-start gap-1 text-xs">
                <ArrowRight className="mt-0.5 size-3 shrink-0" />
                <span>
                  <span className="text-muted-foreground">Devuelve{op.salida_es_coleccion ? " una lista" : ""}: </span>
                  {op.salida}
                  {op.resultado && op.resultado.length > 0 && (
                    <span className="ml-1 font-mono text-muted-foreground">
                      ({op.resultado.map((c) => `${c.nombre}: ${TIPOS_LOGICOS[c.tipo_logico] ?? c.tipo_logico}`).join(", ")})
                    </span>
                  )}
                </span>
              </p>

              <div className="grid gap-2 text-xs sm:grid-cols-2">
                <Condiciones titulo="Antes (precondiciones)" items={op.precondiciones} />
                <Condiciones titulo="Después (postcondiciones)" items={op.postcondiciones} />
              </div>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}

function Condiciones({ titulo, items }: { titulo: string; items: CondicionPim[] }) {
  return (
    <div className="rounded-md bg-muted/40 p-2">
      <p className="font-medium text-muted-foreground">{titulo}</p>
      <ul className="mt-1 flex list-disc flex-col gap-1 pl-4">
        {items.map(normalizarCondicion).map((c, i) => (
          <li key={`${c.texto}-${i}`}>
            {c.texto}
            {c.ocl && <CodigoOcl expresion={c.ocl} className="mt-0.5" />}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Las reglas que cada entidad cumple siempre, en OCL y trazadas a su regla del CIM. */
function Invariantes({ pim }: { pim: Pim }) {
  const conInvariantes = pim.entidades.filter((e) => e.invariantes?.length);
  if (!conInvariantes.length) return null;
  const total = conInvariantes.reduce((n, e) => n + (e.invariantes?.length ?? 0), 0);
  return (
    <section className="flex flex-col gap-3">
      <h3 className="flex items-center gap-2 font-semibold">
        <ShieldCheck className="size-4" /> Invariantes
        <Badge variant="secondary">{total}</Badge>
      </h3>
      <p className="-mt-2 text-xs text-muted-foreground">
        Lo que cada entidad cumple siempre. Las que comparan datos de la propia entidad se
        convierten en restricciones de la base de datos.
      </p>
      <div className="grid gap-2 lg:grid-cols-2">
        {conInvariantes.flatMap((e) =>
          (e.invariantes ?? []).map((inv, i) => (
            <div key={`${e.identificador}-${i}`} className="rounded-lg border bg-card p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="outline" className="font-mono">
                  {e.identificador}
                </Badge>
                <Badge variant="secondary" className="font-mono" title="Regla de negocio que formaliza">
                  {inv.origen_cim}
                </Badge>
              </div>
              <p className="mt-2">{inv.texto}</p>
              <CodigoOcl expresion={inv.ocl} className="mt-1" />
            </div>
          )),
        )}
      </div>
    </section>
  );
}

/** Lo que se edita según lo elegido en el diagrama; sin selección, nada. */
function PanelPim({
  pim,
  seleccion,
  onSeleccionar,
  onCambio,
}: {
  pim: Pim;
  seleccion: Seleccion;
  onSeleccionar: (seleccion: Seleccion) => void;
  onCambio: (pim: Pim) => void;
}) {
  const cerrar = () => onSeleccionar(null);
  if (seleccion?.tipo === "caja") {
    const entidad = pim.entidades.find((e) => e.identificador === seleccion.id);
    if (entidad) {
      return (
        <PanelEdicion titulo={entidad.identificador} subtitulo="Entidad" onCerrar={cerrar}>
          <EditorEntidad
            key={JSON.stringify(entidad)}
            entidad={entidad}
            onAplicar={(nueva) => onCambio(actualizarEntidad(pim, entidad.identificador, nueva))}
          />
        </PanelEdicion>
      );
    }
  }
  if (seleccion?.tipo === "linea") {
    const relacion = pim.relaciones.find((r) => r.identificador === seleccion.id);
    if (relacion) {
      return (
        <PanelEdicion titulo={relacion.identificador} subtitulo="Relación" onCerrar={cerrar}>
          <EditorRelacion
            key={JSON.stringify(relacion)}
            relacion={relacion}
            entidades={pim.entidades.map((e) => e.identificador)}
            onAplicar={(cambios) => onCambio(actualizarRelacion(pim, relacion.identificador, cambios))}
            onEliminar={() => {
              onCambio(eliminarRelacion(pim, relacion.identificador));
              cerrar();
            }}
          />
        </PanelEdicion>
      );
    }
  }
  return null;
}
