"use client";

import { useQueries } from "@tanstack/react-query";
import { ArrowRight, CircleCheck, CircleDashed, CircleMinus, CircleX, Unlink } from "lucide-react";
import { useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { api, ErrorApi } from "@/lib/api";
import type { ArtefactoCodigo, InformeDocker } from "@/lib/artefactos";
import { estiloCapa, PRESENTACION_CAPAS } from "@/lib/capas";
import type { Cim } from "@/lib/cim";
import type { Capa, EstadoEjecucion } from "@/lib/eventos";
import { NATURALEZAS, type Pim, type Psm } from "@/lib/modelo-visual";
import {
  claveDeCriterio,
  condicion,
  conteoPorEstado,
  ESTADOS_TRAZA,
  estadoDeSonda,
  indexar,
  type CriterioTraza,
  type EstadoTraza,
  type IndiceTraza,
  type OperacionTraza,
  type RequisitoTraza,
} from "@/lib/trazabilidad";
import { cn } from "@/lib/utils";

import { ETIQUETA_CRITERIO, TONO_CRITERIO } from "./aceptacion-usuario";
import { Tonal } from "./etiquetas";
import { ETIQUETA_SONDA, TONO_SONDA } from "./informe-docker";

const CAPAS_TRAZA = ["CIM", "PIM", "PSM", "CODE", "DOCKER"] as const;

const ICONO_ESTADO: Record<EstadoTraza, { icono: React.ElementType; clase: string }> = {
  conforme: { icono: CircleCheck, clase: "text-estado-exito-texto" },
  parcial: { icono: CircleMinus, clase: "text-estado-aviso-texto" },
  falla: { icono: CircleX, clase: "text-estado-error-texto" },
  sin_probar: { icono: CircleDashed, clase: "text-muted-foreground" },
  incompleta: { icono: Unlink, clase: "text-estado-error-texto" },
};

const ORIGEN_CUERPO = {
  plantilla: "Plantilla (sin LLM)",
  ocl: "Derivado del OCL (sin LLM)",
  llm: "Escrito por el LLM",
} as const;

type Seleccion = { tipo: "requisito"; id: string } | { tipo: "criterio"; id: string };

/** Trazabilidad navegable entre requisitos, rutas, sondas y criterios. */
export function TrazabilidadEjecucion({
  runId,
  ejecucion,
  onIr,
}: {
  runId: string;
  ejecucion: EstadoEjecucion;
  onIr: (capa: Capa) => void;
}) {
  const consultas = useQueries({
    queries: CAPAS_TRAZA.map((capa) => {
      const estado = ejecucion.capas[capa].estado;
      return {
        // La misma clave que la vista de la capa: lo ya cargado no se vuelve a pedir.
        queryKey: ["artefacto", runId, capa, ejecucion.versionArtefacto[capa]],
        queryFn: () => api.artefacto<unknown>(runId, capa),
        enabled: estado === "aprobada" || estado === "en_revision" || estado === "heredada",
        staleTime: Infinity,
        retry: (intentos: number, error: Error) =>
          error instanceof ErrorApi && error.estado === 404 ? intentos < 6 : intentos < 1,
        retryDelay: 1000,
      };
    }),
  });
  const [cim, pim, psm, code, docker] = consultas.map((c) => c.data ?? null);
  const cargando = consultas.some((c) => c.isFetching && !c.data);
  const indice = useMemo(
    () =>
      indexar({
        cim: cim as Cim | null,
        pim: pim as Pim | null,
        psm: psm as Psm | null,
        code: code as ArtefactoCodigo | null,
        docker: docker as InformeDocker | null,
      }),
    [cim, pim, psm, code, docker],
  );
  const [seleccion, setSeleccion] = useState<Seleccion | null>(null);

  if (!cim) {
    return (
      <p className="text-sm text-muted-foreground">
        {cargando ? "Cargando los modelos…" : "La trazabilidad empieza en el CIM: aparecerá cuando esté aprobado."}
      </p>
    );
  }

  const elegido: Seleccion = seleccion ?? { tipo: "requisito", id: primerRequisito(indice) };
  const requisito = elegido.tipo === "requisito" ? indice.requisitos.find((r) => r.identificador === elegido.id) : null;
  const criterio = elegido.tipo === "criterio" ? indice.criterios.find((c) => c.clave === elegido.id) : null;

  return (
    <div className="@container">
      <div className="grid gap-4 @3xl:grid-cols-[17rem_minmax(0,1fr)]">
        <Lista indice={indice} elegido={elegido} onElegir={setSeleccion} />
        <div className="min-w-0">
          {cargando && <p className="mb-2 text-xs text-muted-foreground">Cargando las capas siguientes…</p>}
          {requisito && (
            <CadenaRequisito
              requisito={requisito}
              indice={indice}
              onIr={onIr}
              onCriterio={(id) => setSeleccion({ tipo: "criterio", id })}
            />
          )}
          {criterio && (
            <CadenaCriterio
              criterio={criterio}
              indice={indice}
              onIr={onIr}
              onRequisito={(id) => setSeleccion({ tipo: "requisito", id })}
            />
          )}
        </div>
      </div>
    </div>
  );
}

/** Por defecto, el primero cuya cadena se rompe o falla: es lo que el usuario querrá mirar. */
function primerRequisito(indice: IndiceTraza): string {
  const r = indice.requisitos.find((x) => x.estado === "incompleta" || x.estado === "falla") ?? indice.requisitos[0];
  return r?.identificador ?? "";
}

function Lista({
  indice,
  elegido,
  onElegir,
}: {
  indice: IndiceTraza;
  elegido: Seleccion;
  onElegir: (s: Seleccion) => void;
}) {
  const actual = elegido.tipo;
  const conteo = conteoPorEstado(indice.requisitos);
  return (
    <nav aria-label="Elementos trazables" className="flex flex-col gap-2">
      <div role="tablist" className="flex gap-1 rounded-lg bg-muted p-0.5 text-xs">
        <PestanaLista
          activa={actual === "requisito"}
          onClick={() => actual !== "requisito" && onElegir({ tipo: "requisito", id: primerRequisito(indice) })}
        >
          Requisitos ({indice.requisitos.length})
        </PestanaLista>
        {indice.criterios.length > 0 && (
          <PestanaLista
            activa={actual === "criterio"}
            onClick={() =>
              actual !== "criterio" &&
              onElegir({
                tipo: "criterio",
                id: (indice.criterios.find((c) => c.criterio.estado === "no_cumple") ?? indice.criterios[0]).clave,
              })
            }
          >
            {indice.criteriosDelDueno ? "Criterios del dueño" : "Criterios"} ({indice.criterios.length})
          </PestanaLista>
        )}
      </div>
      {actual === "requisito" && (
        <p className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-muted-foreground">
          {(Object.keys(conteo) as EstadoTraza[])
            .filter((e) => conteo[e] > 0)
            .map((e) => (
              <span key={e} className="flex items-center gap-1" title={ESTADOS_TRAZA[e].detalle}>
                <IconoEstado estado={e} /> {conteo[e]} {ESTADOS_TRAZA[e].etiqueta.toLowerCase()}
              </span>
            ))}
        </p>
      )}
      <ul className="flex max-h-[32rem] flex-col gap-1 overflow-y-auto pr-1">
        {actual === "requisito"
          ? indice.requisitos.map((r) => (
              <ElementoLista
                key={r.identificador}
                id={r.identificador}
                texto={r.enunciado}
                estado={<IconoEstado estado={r.estado} />}
                activo={elegido.tipo === "requisito" && elegido.id === r.identificador}
                onClick={() => onElegir({ tipo: "requisito", id: r.identificador })}
              />
            ))
          : indice.criterios.map((c) => (
              <ElementoLista
                key={c.clave}
                id={c.clave}
                texto={c.criterio.texto}
                estado={<Tonal tono={TONO_CRITERIO[c.criterio.estado]}>{ETIQUETA_CRITERIO[c.criterio.estado]}</Tonal>}
                activo={elegido.tipo === "criterio" && elegido.id === c.clave}
                onClick={() => onElegir({ tipo: "criterio", id: c.clave })}
              />
            ))}
      </ul>
    </nav>
  );
}

function PestanaLista({ activa, onClick, children }: { activa: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={activa}
      onClick={onClick}
      className={cn("flex-1 rounded-md px-2 py-1", activa ? "bg-background font-medium shadow-sm" : "text-muted-foreground")}
    >
      {children}
    </button>
  );
}

function ElementoLista({
  id,
  texto,
  estado,
  activo,
  onClick,
}: {
  id: string;
  texto: string;
  estado: React.ReactNode;
  activo: boolean;
  onClick: () => void;
}) {
  return (
    <li>
      <button
        type="button"
        aria-current={activo ? "true" : undefined}
        onClick={onClick}
        className={cn(
          "flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left text-sm",
          activo ? "bg-muted ring-1 ring-foreground/20" : "hover:bg-muted/60",
        )}
      >
        <span className="mt-0.5 shrink-0 font-mono text-xs">{id}</span>
        <span className="line-clamp-2 min-w-0 flex-1 text-xs text-muted-foreground">{texto}</span>
        <span className="shrink-0">{estado}</span>
      </button>
    </li>
  );
}

function IconoEstado({ estado }: { estado: EstadoTraza }) {
  const { icono: Icono, clase } = ICONO_ESTADO[estado];
  return <Icono className={cn("size-4", clase)} aria-label={ESTADOS_TRAZA[estado].etiqueta} />;
}

/** Un eslabón de la cadena: la capa (con su color y un enlace a su vista) y lo que aporta. */
function Eslabon({
  capa,
  titulo,
  onIr,
  ultimo = false,
  children,
}: {
  capa: Capa;
  titulo: string;
  onIr: (capa: Capa) => void;
  ultimo?: boolean;
  children: React.ReactNode;
}) {
  return (
    <li style={estiloCapa(capa)} className="relative flex gap-3">
      <span aria-hidden className="flex flex-col items-center">
        <span className="mt-1.5 size-3 shrink-0 rounded-full bg-(--capa)" />
        {!ultimo && <span className="w-0.5 flex-1 bg-(--capa)/30" />}
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-2 pb-5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
            {PRESENTACION_CAPAS[capa].corto} · {titulo}
          </span>
          <Button variant="ghost" size="xs" className="ml-auto" onClick={() => onIr(capa)}>
            Ver en {PRESENTACION_CAPAS[capa].corto} <ArrowRight />
          </Button>
        </div>
        {children}
      </div>
    </li>
  );
}

function CadenaRequisito({
  requisito,
  indice,
  onIr,
  onCriterio,
}: {
  requisito: RequisitoTraza;
  indice: IndiceTraza;
  onIr: (capa: Capa) => void;
  onCriterio: (clave: string) => void;
}) {
  return (
    <section aria-label={`Cadena de ${requisito.identificador}`} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2 rounded-lg border bg-muted/30 px-3 py-2 text-sm">
        <IconoEstado estado={requisito.estado} />
        <strong>{ESTADOS_TRAZA[requisito.estado].etiqueta}:</strong>
        <span className="text-muted-foreground">{ESTADOS_TRAZA[requisito.estado].detalle}.</span>
      </div>
      <ol>
        <Eslabon capa="CIM" titulo="requisito funcional" onIr={onIr}>
          <p className="text-sm">
            <span className="mr-2 font-mono text-xs">{requisito.identificador}</span>
            {requisito.enunciado}
          </p>
          {requisito.criterios.length > 0 && (
            <ul className="list-disc pl-5 text-xs text-muted-foreground">
              {requisito.criterios.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          )}
        </Eslabon>
        <Eslabon capa="CIM" titulo="historias que lo realizan" onIr={onIr} ultimo={!indice.hasta.pim}>
          {requisito.historias.length === 0 && (
            <Rotura texto="Ninguna historia del CIM realiza este requisito." />
          )}
          {requisito.historiasPerdidas.length > 0 && (
            <Rotura texto={`Cita historias que el CIM no tiene: ${requisito.historiasPerdidas.join(", ")}.`} />
          )}
          {requisito.historias.map((h) => (
            <p key={h.identificador} className="text-sm">
              <span className="mr-2 font-mono text-xs">{h.identificador}</span>
              <span className="text-muted-foreground">Como {h.actor}:</span> {h.necesidad}
            </p>
          ))}
        </Eslabon>
        {indice.hasta.pim && (
          <Eslabon
            capa="PIM"
            titulo="operaciones que lo formalizan"
            onIr={onIr}
            ultimo={!indice.hasta.docker || requisito.comprobaciones.length === 0}
          >
            {requisito.historias
              .filter((h) => !requisito.operaciones.some((o) => o.historias.includes(h.identificador)))
              .map((h) => (
                <Rotura key={h.identificador} texto={`${h.identificador} no tiene ninguna operación en el PIM.`} />
              ))}
            {requisito.operaciones.map((o) => (
              <RamaOperacion key={o.operacion.identificador} traza={o} indice={indice} onIr={onIr} />
            ))}
          </Eslabon>
        )}
        {indice.hasta.docker && requisito.comprobaciones.length > 0 && (
          <Eslabon
            capa="DOCKER"
            titulo={indice.criteriosDelDueno ? "criterios del dueño que lo comprueban" : "criterios que lo comprueban"}
            onIr={onIr}
            ultimo
          >
            <ul className="flex flex-col gap-1 text-xs">
              {requisito.comprobaciones.map((c) => {
                const clave = claveDeCriterio(c);
                return (
                  <li key={clave}>
                    <button
                      type="button"
                      onClick={() => onCriterio(clave)}
                      className="flex w-full items-start gap-2 text-left hover:underline"
                    >
                      <span className="w-20 shrink-0 font-mono whitespace-nowrap">{clave}</span>
                      <Tonal tono={TONO_CRITERIO[c.estado]}>{ETIQUETA_CRITERIO[c.estado]}</Tonal>
                      <span className="line-clamp-1 text-muted-foreground">{c.texto}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </Eslabon>
        )}
      </ol>
    </section>
  );
}

/**
 * Una operación del PIM y lo que sale de ella en las capas siguientes: su ruta en el PSM,
 * el origen de su cuerpo y lo que encontró la Macro-QA.
 */
function RamaOperacion({
  traza,
  indice,
  onIr,
}: {
  traza: OperacionTraza;
  indice: IndiceTraza;
  onIr: (capa: Capa) => void;
}) {
  const { operacion } = traza;
  const condiciones = [
    ...operacion.precondiciones.map((c) => ({ tipo: "pre", ...condicion(c) })),
    ...operacion.postcondiciones.map((c) => ({ tipo: "post", ...condicion(c) })),
  ];
  return (
    <article className="flex flex-col gap-3 rounded-lg border bg-card p-3">
      <header className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-xs">{operacion.identificador}</span>
        <span className="font-mono text-sm font-medium">{operacion.nombre}</span>
        {operacion.naturaleza && (
          <span className="rounded bg-muted px-1.5 text-[11px] text-muted-foreground">{NATURALEZAS[operacion.naturaleza]}</span>
        )}
        <span className="ml-auto">
          <IconoEstado estado={traza.estado} />
        </span>
      </header>
      {operacion.descripcion && <p className="-mt-1 text-xs text-muted-foreground">{operacion.descripcion}</p>}

      {(condiciones.length > 0 || traza.invariantes.length > 0) && (
        <details className="text-xs">
          <summary className="cursor-pointer text-muted-foreground">
            Contrato OCL: {operacion.precondiciones.length} pre, {operacion.postcondiciones.length} post
            {traza.invariantes.length > 0 && `, ${traza.invariantes.length} invariantes de ${operacion.entidad_propietaria}`}
          </summary>
          <ul className="mt-2 flex flex-col gap-1.5">
            {condiciones.map((c, i) => (
              <li key={i}>
                <span className="mr-1 rounded bg-muted px-1 font-mono text-[10px] uppercase">{c.tipo}</span>
                {c.texto}
                {c.ocl && <code className="mt-0.5 block font-mono text-[11px] break-all text-muted-foreground">{c.ocl}</code>}
              </li>
            ))}
            {traza.invariantes.map((inv, i) => (
              <li key={`inv-${i}`}>
                <span className="mr-1 rounded bg-muted px-1 font-mono text-[10px]">{inv.origen_cim}</span>
                {inv.texto}
                <code className="mt-0.5 block font-mono text-[11px] break-all text-muted-foreground">{inv.ocl}</code>
              </li>
            ))}
          </ul>
        </details>
      )}

      <dl className="grid gap-2 text-xs @lg:grid-cols-[7rem_minmax(0,1fr)]">
        {indice.hasta.psm && (
          <Paso capa="PSM" etiqueta="Ruta" onIr={onIr}>
            {traza.rutas.length ? (
              traza.rutas.map((r) => (
                <span key={`${r.metodo} ${r.ruta}`} className="block font-mono">
                  {r.metodo} {r.ruta} <span className="text-muted-foreground">→ {r.codigo_exito}</span>
                </span>
              ))
            ) : (
              <span className="text-estado-error-texto">sin ruta en el PSM</span>
            )}
          </Paso>
        )}
        {indice.hasta.code && (
          <Paso capa="CODE" etiqueta="Cuerpo" onIr={onIr}>
            {traza.cuerpo ? ORIGEN_CUERPO[traza.cuerpo] : <span className="text-muted-foreground">sin registro de origen</span>}
          </Paso>
        )}
        {indice.hasta.docker && (
          <Paso capa="DOCKER" etiqueta="Sondas" onIr={onIr}>
            {traza.sondas.length === 0 && <span className="text-muted-foreground">ninguna sonda la probó</span>}
            {traza.sondas.map((s, i) => (
              <span key={i} className="flex flex-wrap items-center gap-1.5">
                <span className="font-mono">
                  {s.metodo} {s.ruta_invocada || s.ruta}
                </span>
                <span className="text-muted-foreground tabular-nums">
                  {s.codigo_obtenido ?? "—"}/{s.codigo_esperado}
                </span>
                <Tonal tono={TONO_SONDA[s.clasificacion]}>{ETIQUETA_SONDA[s.clasificacion]}</Tonal>
                {estadoDeSonda(s) !== "conforme" && (s.traza_regla || s.regla || s.excepcion) && (
                  <span className="basis-full text-muted-foreground">
                    {s.traza_regla ?? s.regla ?? s.excepcion?.slice(0, 200)}
                  </span>
                )}
              </span>
            ))}
          </Paso>
        )}
      </dl>
    </article>
  );
}

function Paso({
  capa,
  etiqueta,
  onIr,
  children,
}: {
  capa: Capa;
  etiqueta: string;
  onIr: (capa: Capa) => void;
  children: React.ReactNode;
}) {
  return (
    <>
      <dt style={estiloCapa(capa)} className="flex items-start">
        <button
          type="button"
          onClick={() => onIr(capa)}
          title={`Ver en ${PRESENTACION_CAPAS[capa].corto}`}
          className="flex items-center gap-1.5 text-muted-foreground hover:text-foreground"
        >
          <span aria-hidden className="size-2 rounded-full bg-(--capa)" />
          {etiqueta} <span className="text-[10px]">· {PRESENTACION_CAPAS[capa].corto}</span>
        </button>
      </dt>
      <dd className="flex min-w-0 flex-col gap-1">{children}</dd>
    </>
  );
}

function Rotura({ texto }: { texto: string }) {
  return (
    <p className="flex items-center gap-1.5 text-sm text-estado-error-texto">
      <Unlink className="size-4 shrink-0" aria-hidden /> {texto}
    </p>
  );
}

function CadenaCriterio({
  criterio,
  indice,
  onIr,
  onRequisito,
}: {
  criterio: CriterioTraza;
  indice: IndiceTraza;
  onIr: (capa: Capa) => void;
  onRequisito: (id: string) => void;
}) {
  const c = criterio.criterio;
  return (
    <section aria-label={`Cadena de ${criterio.clave}`} className="flex flex-col gap-3">
      <ol>
        <Eslabon capa="DOCKER" titulo={indice.criteriosDelDueno ? "criterio del dueño" : "criterio de aceptación"} onIr={onIr}>
          <p className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-mono text-xs">{criterio.clave}</span>
            <Tonal tono={TONO_CRITERIO[c.estado]}>{ETIQUETA_CRITERIO[c.estado]}</Tonal>
            {c.texto}
          </p>
          {(c.dado || c.cuando || c.entonces) && (
            <dl className="grid grid-cols-[5rem_minmax(0,1fr)] gap-x-2 gap-y-0.5 text-xs">
              {c.dado && (
                <>
                  <dt className="text-muted-foreground">Dado</dt>
                  <dd>{c.dado}</dd>
                </>
              )}
              {c.cuando && (
                <>
                  <dt className="text-muted-foreground">Cuando</dt>
                  <dd>{c.cuando}</dd>
                </>
              )}
              {c.entonces && (
                <>
                  <dt className="text-muted-foreground">Entonces</dt>
                  <dd>{c.entonces}</dd>
                </>
              )}
            </dl>
          )}
          {c.motivo && <p className="text-xs text-estado-error-texto">{c.motivo}</p>}
          {c.pasos?.length > 0 && (
            <ol className="flex flex-col gap-0.5 text-xs">
              {c.pasos.map((p, i) => (
                <li key={i} className="flex flex-wrap items-center gap-1.5">
                  <span className="w-4 text-muted-foreground tabular-nums">{i + 1}</span>
                  <span className="font-mono">{p.operacion}</span>
                  <span className="font-mono text-muted-foreground">
                    {p.metodo} {p.ruta}
                  </span>
                  <span className="tabular-nums">{p.codigo ?? "—"}</span>
                  {p.correcto ? (
                    <CircleCheck className="size-3.5 text-estado-exito-texto" aria-label="correcto" />
                  ) : (
                    <CircleX className="size-3.5 text-estado-error-texto" aria-label="incorrecto" />
                  )}
                  {p.detalle && <span className="basis-full pl-5 text-muted-foreground">{p.detalle}</span>}
                </li>
              ))}
            </ol>
          )}
        </Eslabon>
        <Eslabon capa="PIM" titulo="operaciones que recorre" onIr={onIr}>
          {criterio.operaciones.length === 0 && <Rotura texto="El plan no ejecutó ninguna operación del PIM." />}
          {criterio.operaciones.map((o) => (
            <RamaOperacion key={o.operacion.identificador} traza={o} indice={indice} onIr={onIr} />
          ))}
        </Eslabon>
        <Eslabon capa="CIM" titulo="requisitos que comprueba" onIr={onIr} ultimo>
          {criterio.requisitos.length === 0 && (
            <p className="text-sm text-muted-foreground">No comprueba ningún requisito funcional de esta ejecución.</p>
          )}
          <div className="flex flex-wrap gap-1.5">
            {criterio.requisitos.map((id) => {
              const rf = indice.requisitos.find((r) => r.identificador === id);
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => onRequisito(id)}
                  title={rf?.enunciado}
                  className="flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs hover:bg-muted"
                >
                  {rf && <IconoEstado estado={rf.estado} />}
                  <span className="font-mono">{id}</span>
                </button>
              );
            })}
          </div>
        </Eslabon>
      </ol>
    </section>
  );
}
