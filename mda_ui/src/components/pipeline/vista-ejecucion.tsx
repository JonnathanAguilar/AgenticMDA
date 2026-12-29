"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Ban, ChevronDown, GitBranchPlus, LoaderCircle, LocateFixed, UserRoundCheck } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";

import { Button } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, ErrorApi, ESTADOS_TERMINALES } from "@/lib/api";
import type { ArtefactoCodigo, ArtefactoJson, InformeDocker as Informe } from "@/lib/artefactos";
import { esDecision, estiloCapa, PRESENTACION_CAPAS } from "@/lib/capas";
import { puedeLanzarDesdeCim, puedeLanzarDesdePim } from "@/lib/chat";
import type { Capa, EstadoEjecucion } from "@/lib/eventos";
import { usePreferencia } from "@/lib/preferencias";
import { estaSincronizada } from "@/lib/sincronia";
import { cn } from "@/lib/utils";
import { useRunStream } from "@/lib/useRunStream";
import { conHeredadas, esVista, vistaQueSigue, type Vista } from "@/lib/vista-ejecucion";

import { Bitacora } from "./bitacora";
import { CabeceraEjecucion } from "./cabecera-ejecucion";
import { ChatUnico, claveChatUnico } from "./chat-unico";
import { ProveedorRevision } from "./contexto-revision";
import { EdicionDesdePim } from "./edicion-desde-pim";
import { ExploradorCodigo } from "./explorador-codigo";
import { GrafoPipeline } from "./grafo-pipeline";
import { NavegacionEjecucion } from "./navegacion-ejecucion";
import { InformeDocker } from "./informe-docker";
import { PanelFallos } from "./panel-fallos";
import { TextoNegocio } from "./texto-negocio";
import { LogsDocker } from "./logs-docker";
import { PanelRevision } from "./panel-revision";
import { TarjetaAplicacion } from "./tarjeta-aplicacion";
import { TrazabilidadEjecucion } from "./trazabilidad-ejecucion";
import { VistaCapa } from "./vista-capa";

/** Una ejecución en vivo o reproducida; la vista elegida va en la URL (`?vista=PIM`). */
export function VistaEjecucion({ runId }: { runId: string }) {
  const { ejecucion: delStream, conexion } = useRunStream(runId);
  const clienteConsultas = useQueryClient();
  const router = useRouter();
  const ruta = usePathname();
  const parametros = useSearchParams();

  const resumen = useQuery({
    queryKey: ["ejecucion", runId],
    queryFn: () => api.obtenerEjecucion(runId),
  });
  // Desde el CIM o el PIM de otra: las capas copiadas no tienen eventos y se marcan heredadas.
  const desde = resumen.data?.metadata?.desde;
  const ejecucion = conHeredadas(delStream, resumen.data?.capas, typeof desde === "string" ? desde : null);

  // Al terminar, al suspenderse para revisión y al reanudarse, el resumen cambia
  // (estado, métricas): se vuelve a pedir.
  const terminal = ejecucion.terminal?.type;
  const enRevision = ejecucion.revision?.capa;
  useEffect(() => {
    clienteConsultas.invalidateQueries({ queryKey: ["ejecucion", runId] });
    // M6f: el chat único cambia de capa con la revisión y narra cada decisión.
    clienteConsultas.invalidateQueries({ queryKey: claveChatUnico(runId) });
    if (terminal) clienteConsultas.invalidateQueries({ queryKey: ["ejecuciones"] });
  }, [terminal, enRevision, runId, clienteConsultas]);

  // El chat se puede plegar en pantallas anchas; el navegador recuerda la elección.
  const [chatOculto, setChatOculto] = usePreferencia("mda-chat-oculto");

  const cancelar = useMutation({ mutationFn: () => api.cancelar(runId) });
  // C4: otra ejecucion que parte de este CIM aprobado, sin regenerar REQUISITOS ni el CIM.
  const desdeCim = useMutation({
    // La nueva conserva el modo de revisión de esta: si fue humana, el PIM espera al revisor.
    mutationFn: () => api.lanzarDesdeCim(runId, resumen.data?.metadata?.modo_revision === "humana"),
    onSuccess: (datos) => router.push(`/runs/${datos.run_id}`),
  });
  // M6e: otra que arranca en el PSM con este PIM, y reutiliza los cuerpos de contrato intacto.
  const desdePim = useMutation({
    mutationFn: () => api.lanzarDesdePim(runId, null, resumen.data?.metadata?.modo_revision === "humana"),
    onSuccess: (datos) => router.push(`/runs/${datos.run_id}`),
  });

  if (resumen.error instanceof ErrorApi && resumen.error.estado === 404) {
    return (
      <p className="text-sm">
        No existe la ejecución <code>{runId}</code>.{" "}
        <Link href="/runs" className="text-primary hover:underline">
          Volver al historial
        </Link>
      </p>
    );
  }

  const estadoResumen = resumen.data?.status;
  const sincronizada = estaSincronizada({
    estadoResumen,
    resumenTerminal: estadoResumen !== undefined && ESTADOS_TERMINALES.has(estadoResumen),
    terminalRecibido: Boolean(ejecucion.terminal),
    eventosRecibidos: ejecucion.bitacora.length,
    conexion,
  });
  const estado = estadoResumen ?? "pendiente";
  const enCurso = !ejecucion.terminal && !ESTADOS_TERMINALES.has(estado);
  // Una ejecución en espera no ocupa hilo (`activa` es falso), pero se puede cancelar.
  const cancelable = enCurso && (resumen.data?.activa || estado === "esperando_revision");
  const humana = resumen.data?.metadata?.modo_revision === "humana";
  const revision = ejecucion.revision && !ejecucion.terminal ? ejecucion.revision : null;

  const elegida = parametros.get("vista");
  const manual = esVista(elegida);
  const vista: Vista = manual ? elegida : vistaQueSigue(ejecucion);
  const irA = (destino: Vista | null) =>
    router.replace(destino ? `${ruta}?vista=${destino}` : ruta, { scroll: false });

  return (
    // M6f: el chat único y el panel de revisión comparten el borrador y las decisiones.
    <ProveedorRevision>
      {/* `data-ancho`: el layout ensancha su contenedor para esta página (ver layout.tsx). */}
      <div
        data-ancho="completo"
        className={cn(
          "grid gap-5 lg:items-start",
          !chatOculto && "lg:grid-cols-[minmax(0,1fr)_minmax(20rem,24rem)]",
        )}
      >
        <div className="flex min-w-0 flex-col gap-5">
          <CabeceraEjecucion
            runId={runId}
            resumen={resumen.data}
            ejecucion={ejecucion}
            sincronizada={sincronizada}
            enVivo={sincronizada && enCurso && conexion === "abierta"}
            acciones={
              <>
                {manual && enCurso && (
                  <Button variant="ghost" size="sm" onClick={() => irA(null)} title="Volver a mostrar lo que está pasando">
                    <LocateFixed className="size-4" /> Seguir la ejecución
                  </Button>
                )}
                {cancelar.isSuccess && (
                  <span className="text-xs text-muted-foreground">Cancelando al terminar el nodo…</span>
                )}
                <MenuAcciones
                  desdePim={puedeLanzarDesdePim(resumen.data?.capas, revision?.capa) ? () => desdePim.mutate() : null}
                  desdeCim={puedeLanzarDesdeCim(resumen.data?.capas, revision?.capa) ? () => desdeCim.mutate() : null}
                  cancelar={cancelable && !cancelar.isSuccess ? () => cancelar.mutate() : null}
                  ocupado={desdePim.isPending || desdeCim.isPending || cancelar.isPending}
                />
              </>
            }
          />
          {cancelar.error && <p className="text-sm text-destructive">{cancelar.error.message}</p>}
          {desdeCim.error && <p className="text-sm text-destructive">{desdeCim.error.message}</p>}
          {desdePim.error && <p className="text-sm text-destructive">{desdePim.error.message}</p>}
          <TextoNegocio runId={runId} texto={resumen.data?.nl_requirements} />

          {/* Hasta que la bitácora se reconstruye, nada de estados de capa: serían falsos. */}
          {!sincronizada ? (
            <EsqueletoEjecucion />
          ) : (
            <>
              <NavegacionEjecucion
                grafo={
                  <GrafoPipeline
                    compacto
                    nodoActivo={ejecucion.nodoActivo}
                    capas={ejecucion.capas}
                    humana={humana}
                    seleccionada={vista}
                    onElegir={irA}
                  />
                }
                capas={ejecucion.capas}
                vista={vista}
                eventos={ejecucion.bitacora.length}
                onElegir={irA}
              />

              {revision && vista !== revision.capa && (
                <div className="flex flex-wrap items-center gap-3 rounded-lg border border-estado-aviso/60 bg-estado-aviso/10 px-4 py-3 text-sm">
                  <UserRoundCheck className="size-4 shrink-0 text-estado-aviso-texto" aria-hidden />
                  <span>
                    <strong>{PRESENTACION_CAPAS[revision.capa].nombre}</strong> espera tu revisión: el pipeline
                    no sigue hasta que decidas.
                  </span>
                  <Button size="sm" className="ml-auto" onClick={() => irA(revision.capa)}>
                    Revisar ahora <ArrowRight className="size-4" />
                  </Button>
                </div>
              )}

              <section aria-label="Contenido de la vista elegida">
                {vista === "bitacora" ? (
                  <Card>
                    <CardHeader>
                      <CardTitle className="text-base">Bitácora</CardTitle>
                      <CardDescription>Cada evento del pipeline, en orden.</CardDescription>
                    </CardHeader>
                    <CardContent>
                      <Bitacora eventos={ejecucion.bitacora} />
                    </CardContent>
                  </Card>
                ) : vista === "trazabilidad" ? (
                  <Card>
                    <CardHeader>
                      <CardTitle className="text-base">Trazabilidad</CardTitle>
                      <CardDescription>
                        Cada requisito, de la historia que lo realiza a la ruta que lo implementa y la sonda que lo
                        probó; o cada criterio de aceptación, de vuelta a los requisitos que comprueba.
                      </CardDescription>
                    </CardHeader>
                    <CardContent>
                      <TrazabilidadEjecucion runId={runId} ejecucion={ejecucion} onIr={irA} />
                    </CardContent>
                  </Card>
                ) : revision && vista === revision.capa ? (
                  <PanelRevision
                    // Una revisión nueva (otra capa u otro intento tras regenerar) empieza con el
                    // editor y el comentario limpios; una edición rechazada conserva lo escrito.
                    key={`${revision.capa}-${revision.intento}`}
                    runId={runId}
                    revision={revision}
                  />
                ) : (
                  <div className="flex flex-col gap-4">
                    {(vista === "CODE" || vista === "DOCKER") &&
                      (resumen.data?.capas ?? []).includes("CODE") && <TarjetaAplicacion runId={runId} />}
                    <ArtefactoDeCapa
                      runId={runId}
                      capa={vista}
                      ejecucion={ejecucion}
                      editarPim={puedeLanzarDesdePim(resumen.data?.capas, revision?.capa)}
                    />
                  </div>
                )}
              </section>
            </>
          )}
        </div>
        {/* El chat del proyecto, fijo a la derecha (en el móvil, una hoja que se abre con un botón). */}
        <ChatUnico
          runId={runId}
          humana={humana}
          enCurso={enCurso}
          oculto={chatOculto}
          onOcultar={setChatOculto}
          aviso={Boolean(revision)}
        />
      </div>
    </ProveedorRevision>
  );
}

function ArtefactoDeCapa({
  runId,
  capa,
  ejecucion,
  editarPim = false,
}: {
  runId: string;
  capa: Capa;
  ejecucion: EstadoEjecucion;
  /** M6e: el PIM está aprobado y se puede editar una copia para lanzar desde él. */
  editarPim?: boolean;
}) {
  if (capa === "PIM" && editarPim)
    return (
      <PestanaArtefacto<ArtefactoJson> runId={runId} capa="PIM" ejecucion={ejecucion}>
        {(datos) => <EdicionDesdePim runId={runId} pim={datos as Record<string, unknown>} />}
      </PestanaArtefacto>
    );
  if (capa === "CODE")
    return (
      <PestanaArtefacto<ArtefactoCodigo> runId={runId} capa="CODE" ejecucion={ejecucion}>
        {(datos) => <ExploradorCodigo codigo={datos} />}
      </PestanaArtefacto>
    );
  if (capa === "DOCKER")
    return (
      <PestanaArtefacto<Informe>
        runId={runId}
        capa="DOCKER"
        ejecucion={ejecucion}
        mientrasTanto={<LogsDocker logs={ejecucion.logs} etapas={ejecucion.etapasDocker} />}
      >
        {(informe) => (
          <div className="flex flex-col gap-6">
            <PanelFallos runId={runId} informe={informe} ejecucion={ejecucion} />
            <InformeDocker informe={informe} />
            {ejecucion.logs.length > 0 && (
              <details>
                <summary className="cursor-pointer text-sm font-medium">Logs de Docker</summary>
                <div className="mt-3">
                  <LogsDocker logs={ejecucion.logs} etapas={[]} />
                </div>
              </details>
            )}
          </div>
        )}
      </PestanaArtefacto>
    );
  return (
    <PestanaArtefacto<ArtefactoJson> runId={runId} capa={capa} ejecucion={ejecucion}>
      {(datos) => <VistaCapa capa={capa} datos={datos} runId={runId} />}
    </PestanaArtefacto>
  );
}

/**
 * Las acciones sobre la ejecución en un menú, arriba a la derecha: en una pantalla
 * estrecha, tres botones largos se cortaban. Sin acciones disponibles, no se muestra.
 */
function MenuAcciones({
  desdePim,
  desdeCim,
  cancelar,
  ocupado,
}: {
  desdePim: (() => void) | null;
  desdeCim: (() => void) | null;
  cancelar: (() => void) | null;
  ocupado: boolean;
}) {
  if (!desdePim && !desdeCim && !cancelar) return null;
  return (
    <Menu>
      <MenuTrigger render={<Button variant="outline" size="sm" disabled={ocupado} />}>
        {ocupado ? "Lanzando…" : "Acciones"} <ChevronDown className="size-4" />
      </MenuTrigger>
      <MenuContent>
        {desdePim && (
          <MenuItem onClick={desdePim}>
            <GitBranchPlus />
            <span className="flex flex-col">
              Nueva ejecución desde este PIM
              <span className="text-xs text-muted-foreground">Arranca en el PSM; reutiliza lo que no cambió</span>
            </span>
          </MenuItem>
        )}
        {desdeCim && (
          <MenuItem onClick={desdeCim}>
            <GitBranchPlus />
            <span className="flex flex-col">
              Nueva ejecución desde este CIM
              <span className="text-xs text-muted-foreground">Arranca en el PIM con este mismo CIM</span>
            </span>
          </MenuItem>
        )}
        {cancelar && (desdePim || desdeCim) && <MenuSeparator />}
        {cancelar && (
          <MenuItem variant="destructive" onClick={cancelar}>
            <Ban /> Cancelar la ejecución
          </MenuItem>
        )}
      </MenuContent>
    </Menu>
  );
}

/** Silueta de la franja y el contenido mientras se reconstruye la ejecución. */
function EsqueletoEjecucion() {
  return (
    <div aria-busy="true" aria-live="polite" className="flex flex-col gap-3">
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <LoaderCircle className="size-4 motion-safe:animate-spin" aria-hidden />
        Reconstruyendo la ejecución desde su bitácora…
      </p>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4 lg:grid-cols-6">
        {Array.from({ length: 6 }, (_, i) => (
          <div key={i} className="h-20 rounded-lg border bg-muted/40 motion-safe:animate-pulse" />
        ))}
      </div>
      <div className="h-64 rounded-xl border bg-muted/20" />
    </div>
  );
}

function PestanaArtefacto<T>({
  runId,
  capa,
  ejecucion,
  mientrasTanto,
  children,
}: {
  runId: string;
  capa: Capa;
  ejecucion: EstadoEjecucion;
  mientrasTanto?: React.ReactNode;
  children: (datos: T) => React.ReactNode;
}) {
  const estadoCapa = ejecucion.capas[capa].estado;
  const aprobada = estadoCapa === "aprobada" || estadoCapa === "en_revision" || estadoCapa === "heredada";
  const artefacto = useQuery({
    // La versión cambia al regenerarse o editarse la capa: se pide el artefacto nuevo.
    queryKey: ["artefacto", runId, capa, ejecucion.versionArtefacto[capa]],
    queryFn: () => api.artefacto<T>(runId, capa),
    enabled: aprobada,
    staleTime: Infinity,
    // El evento de la capa aprobada puede llegar antes de que el artefacto quede guardado:
    // un 404 justo entonces se reintenta en vez de quedarse como error.
    retry: (intentos, error) => (error instanceof ErrorApi && error.estado === 404 ? intentos < 6 : intentos < 1),
    retryDelay: 1000,
  });

  let contenido: React.ReactNode;
  if (!aprobada) {
    const info = ejecucion.capas[capa];
    contenido = mientrasTanto ?? (
      <p className="text-sm text-muted-foreground">
        {info.estado === "pendiente"
          ? "La capa aún no ha empezado."
          : info.estado === "abortada" || info.estado === "cancelada"
            ? `La capa terminó sin artefacto (${info.estado}).`
            : "La capa está trabajando; el artefacto aparecerá al aprobarse."}
        {info.ultimoError && (
          <span className="mt-2 block whitespace-pre-wrap font-mono text-xs text-estado-aviso-texto">
            Último rechazo: {info.ultimoError.slice(0, 1500)}
          </span>
        )}
      </p>
    );
  } else if (artefacto.isPending) {
    contenido = <p className="text-sm text-muted-foreground">Cargando artefacto…</p>;
  } else if (artefacto.error) {
    contenido = <p className="text-sm text-destructive">{artefacto.error.message}</p>;
  } else {
    contenido = children(artefacto.data as T);
  }

  return (
    <Card
      style={estiloCapa(capa)}
      className={
        esDecision(capa)
          ? "border border-dashed border-decision/50 ring-0"
          : "border-t-4 border-t-(--capa)"
      }
    >
      <CardHeader>
        <CardTitle className="text-base">{PRESENTACION_CAPAS[capa].titulo}</CardTitle>
        <CardDescription className="flex flex-wrap items-center gap-2">
          <FamiliaCapa capa={capa} />
          {PRESENTACION_CAPAS[capa].transformacion}
        </CardDescription>
      </CardHeader>
      <CardContent>{contenido}</CardContent>
    </Card>
  );
}

/** Etiqueta de la familia: el lector distingue de un vistazo modelo y decisión. */
export function FamiliaCapa({ capa }: { capa: Capa }) {
  return esDecision(capa) ? (
    <span className="rounded-sm bg-decision/15 px-1.5 text-[11px] font-medium text-decision-texto">
      Agente de decisión · no transforma el modelo, lo usa {PRESENTACION_CAPAS[PRESENTACION_CAPAS[capa].alimenta!].corto}
    </span>
  ) : (
    <span className="rounded-sm bg-(--capa)/15 px-1.5 text-[11px] font-medium text-foreground">
      Capa MDA · paso {PRESENTACION_CAPAS[capa].paso}
    </span>
  );
}
