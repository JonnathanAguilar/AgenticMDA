"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { formatearFecha } from "@/components/pipeline/etiquetas";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  api,
  ErrorApi,
  type PromptDetalle,
  type PromptResumen,
  type VersionPrompt,
} from "@/lib/api";
import { notaDePublicacion } from "@/lib/cambios";
import { PIEZAS, piezasCambiadas, revisarVariables } from "@/lib/prompts";
import { cn } from "@/lib/utils";

import { Comparador } from "./comparador";
import { EditorCodigo } from "./editor-codigo";
import { VistaPrevia } from "./vista-previa";

type Piezas = Record<string, string>;

/** Un agente: su version activa, su borrador si lo hay y su historial. */
export function EditorAgente({ resumen }: { resumen: PromptResumen }) {
  const agente = resumen.agente;
  const [pieza, setPieza] = useState("system");

  const activa = useQuery({
    queryKey: ["prompt", agente, "activa", resumen.version_activa],
    queryFn: () => api.prompt(agente),
  });
  const borrador = useQuery({
    queryKey: ["prompt", agente, "borrador"],
    queryFn: () => api.prompt(agente, "borrador"),
    enabled: resumen.borrador != null,
  });
  const historial = useQuery({
    queryKey: ["historial-prompts", agente],
    queryFn: () => api.historialPrompts(agente),
  });

  const error = activa.error ?? borrador.error ?? historial.error;
  const versiones = historial.data?.versiones ?? [];

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="flex min-w-0 flex-col gap-4">
        {error && <p className="text-sm text-destructive">{error.message}</p>}
        {resumen.borrador != null
          ? borrador.data && (
              <FormularioBorrador
                key={borrador.data.version}
                borrador={borrador.data}
                catalogo={resumen.piezas}
                pieza={pieza}
                onPieza={setPieza}
                versiones={versiones}
              />
            )
          : activa.data && (
              <VersionActiva
                version={activa.data}
                catalogo={resumen.piezas}
                pieza={pieza}
                onPieza={setPieza}
                versiones={versiones}
              />
            )}
      </div>
      <Historial
        agente={agente}
        versiones={versiones}
        hayBorrador={resumen.borrador != null}
      />
    </div>
  );
}

// --------------------------------------------------------------------------
// Selector de piezas
// --------------------------------------------------------------------------

function PestanasPiezas({
  pieza,
  onPieza,
  cambiadas = [],
  conErrores = [],
}: {
  pieza: string;
  onPieza: (nombre: string) => void;
  cambiadas?: string[];
  conErrores?: string[];
}) {
  return (
    <div
      role="tablist"
      aria-label="Piezas del paquete"
      className="flex flex-wrap gap-1"
    >
      {PIEZAS.map((p) => (
        <button
          key={p.nombre}
          type="button"
          role="tab"
          aria-selected={pieza === p.nombre}
          onClick={() => onPieza(p.nombre)}
          title={p.ayuda}
          className={cn(
            "flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs",
            pieza === p.nombre
              ? "border-foreground bg-muted font-medium"
              : "text-muted-foreground hover:text-foreground",
            conErrores.includes(p.nombre) &&
              "border-destructive text-destructive",
          )}
        >
          {p.etiqueta}
          {cambiadas.includes(p.nombre) && (
            <span
              aria-label="modificada"
              className="size-1.5 rounded-full bg-estado-aviso"
            />
          )}
        </button>
      ))}
    </div>
  );
}

function AyudaVariables({
  catalogo,
  pieza,
  texto,
  errorServidor,
}: {
  catalogo: PromptResumen["piezas"];
  pieza: string;
  texto: string;
  errorServidor?: string;
}) {
  const entrada = catalogo.find((c) => c.nombre === pieza);
  const { faltan, sobran } = revisarVariables(texto, entrada);
  const ayuda = PIEZAS.find((p) => p.nombre === pieza)?.ayuda;
  const variables = [
    ...(entrada?.obligatorias ?? []),
    ...(entrada?.opcionales ?? []),
  ];

  return (
    <div className="flex flex-col gap-1 text-xs">
      <p className="text-muted-foreground">
        {ayuda}{" "}
        {variables.length > 0 ? (
          <>
            Variables:{" "}
            {variables.map((v) => (
              <code key={v} className="mr-1 font-mono">
                {`{{ ${v} }}`}
                {entrada?.opcionales.includes(v) && " (opcional)"}
              </code>
            ))}
          </>
        ) : (
          "No admite variables."
        )}
      </p>
      {faltan.length > 0 && (
        <p className="text-destructive">
          Falta: {faltan.map((v) => `{{ ${v} }}`).join(", ")}
        </p>
      )}
      {sobran.length > 0 && (
        <p className="text-destructive">
          Desconocida: {sobran.map((v) => `{{ ${v} }}`).join(", ")}
        </p>
      )}
      {errorServidor && <p className="text-destructive">{errorServidor}</p>}
    </div>
  );
}

// --------------------------------------------------------------------------
// Sin borrador: la version activa en solo lectura
// --------------------------------------------------------------------------

function VersionActiva({
  version,
  catalogo,
  pieza,
  onPieza,
  versiones,
}: {
  version: PromptDetalle;
  catalogo: PromptResumen["piezas"];
  pieza: string;
  onPieza: (nombre: string) => void;
  versiones: VersionPrompt[];
}) {
  const cliente = useQueryClient();
  const abrir = useMutation({
    mutationFn: () => api.crearBorrador(version.agente),
    onSuccess: (borrador) => {
      cliente.setQueryData(["prompt", version.agente, "borrador"], borrador);
      cliente.invalidateQueries({ queryKey: ["prompts"] });
      cliente.invalidateQueries({
        queryKey: ["historial-prompts", version.agente],
      });
    },
  });

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-baseline gap-x-3">
            {version.agente} · v{version.version}
            <span className="text-sm font-normal text-estado-exito-texto">
              activa
            </span>
            <span className="font-mono text-xs font-normal text-muted-foreground">
              {version.hash.slice(0, 12)}
            </span>
          </CardTitle>
          <CardDescription>
            {version.nota || "Sin nota."} Las versiones publicadas no se editan.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <PestanasPiezas pieza={pieza} onPieza={onPieza} />
          <AyudaVariables
            catalogo={catalogo}
            pieza={pieza}
            texto={version.piezas[pieza] ?? ""}
          />
          <EditorCodigo
            valor={version.piezas[pieza] ?? ""}
            soloLectura
            etiqueta={`Pieza ${pieza}, solo lectura`}
            className="max-h-[32rem] min-h-64"
          />
          <div className="flex flex-wrap items-center gap-3">
            <Button onClick={() => abrir.mutate()} disabled={abrir.isPending}>
              {abrir.isPending
                ? "Abriendo…"
                : `Abrir borrador desde v${version.version}`}
            </Button>
            {abrir.error && (
              <p className="text-sm text-destructive">{abrir.error.message}</p>
            )}
          </div>
        </CardContent>
      </Card>
      <VistaPrevia agente={version.agente} piezas={version.piezas} />
      <Comparador agente={version.agente} pieza={pieza} versiones={versiones} />
    </>
  );
}

// --------------------------------------------------------------------------
// Borrador: edicion, guardado, publicacion
// --------------------------------------------------------------------------

function FormularioBorrador({
  borrador,
  catalogo,
  pieza,
  onPieza,
  versiones,
}: {
  borrador: PromptDetalle;
  catalogo: PromptResumen["piezas"];
  pieza: string;
  onPieza: (nombre: string) => void;
  versiones: VersionPrompt[];
}) {
  const cliente = useQueryClient();
  const agente = borrador.agente;
  const [piezas, setPiezas] = useState<Piezas>(borrador.piezas);
  const [nota, setNota] = useState(borrador.nota ?? "");
  const [erroresServidor, setErroresServidor] = useState<
    Record<string, string>
  >({});

  const base = useQuery({
    queryKey: ["prompt", agente, borrador.base],
    queryFn: () => api.prompt(agente, borrador.base ?? undefined),
    enabled: borrador.base != null,
    staleTime: Infinity,
  });

  const sinGuardar = piezasCambiadas(borrador.piezas, piezas);
  const notaCambiada = nota.trim() !== (borrador.nota ?? "").trim();
  const cambiadasFrenteABase = piezasCambiadas(base.data?.piezas, piezas);
  const etiquetasCambiadas = cambiadasFrenteABase.map(
    (n) => PIEZAS.find((p) => p.nombre === n)?.etiqueta ?? n,
  );
  const conErrores = PIEZAS.map((p) => p.nombre).filter((nombre) => {
    const entrada = catalogo.find((c) => c.nombre === nombre);
    const { faltan, sobran } = revisarVariables(piezas[nombre] ?? "", entrada);
    return (
      faltan.length > 0 ||
      sobran.length > 0 ||
      !(piezas[nombre] ?? "").trim() ||
      erroresServidor[nombre]
    );
  });

  const refrescar = () => {
    cliente.invalidateQueries({ queryKey: ["prompts"] });
    cliente.invalidateQueries({ queryKey: ["prompt", agente] });
    cliente.invalidateQueries({ queryKey: ["historial-prompts", agente] });
  };

  const guardar = useMutation({
    mutationFn: () =>
      api.guardarBorrador(agente, { piezas, hash_base: borrador.hash, nota }),
    onSuccess: (actualizado) => {
      cliente.setQueryData(["prompt", agente, "borrador"], actualizado);
      cliente.invalidateQueries({ queryKey: ["historial-prompts", agente] });
    },
  });

  const publicar = useMutation({
    // La nota publicada lleva delante las piezas que cambian: el autor solo escribe el porqué.
    mutationFn: () =>
      api.publicarPrompt(agente, notaDePublicacion(etiquetasCambiadas, nota)),
    onSuccess: () => {
      cliente.removeQueries({ queryKey: ["prompt", agente, "borrador"] });
      refrescar();
    },
  });

  const descartar = useMutation({
    mutationFn: () => api.descartarBorrador(agente),
    onSuccess: () => {
      cliente.removeQueries({ queryKey: ["prompt", agente, "borrador"] });
      refrescar();
    },
  });

  const conflicto =
    guardar.error instanceof ErrorApi && guardar.error.estado === 409;
  const sinCambios = cambiadasFrenteABase.length === 0 && base.data != null;

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-baseline gap-x-3">
            {agente} · v{borrador.version}
            <span className="text-sm font-normal text-estado-aviso-texto">
              borrador
            </span>
            {borrador.base != null && (
              <span className="text-sm font-normal text-muted-foreground">
                desde v{borrador.base}
              </span>
            )}
          </CardTitle>
          <CardDescription>
            El pipeline no lo usa salvo que lo elijas al lanzar una ejecución.
            Al publicarlo queda activo y ya no se puede editar.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <PestanasPiezas
            pieza={pieza}
            onPieza={onPieza}
            cambiadas={cambiadasFrenteABase}
            conErrores={conErrores}
          />
          <AyudaVariables
            catalogo={catalogo}
            pieza={pieza}
            texto={piezas[pieza] ?? ""}
            errorServidor={erroresServidor[pieza]}
          />
          <EditorCodigo
            key={pieza}
            valor={piezas[pieza] ?? ""}
            onCambio={(texto) =>
              setPiezas((previas) => ({ ...previas, [pieza]: texto }))
            }
            invalido={conErrores.includes(pieza)}
            etiqueta={`Pieza ${pieza}`}
            className="max-h-[32rem] min-h-64"
          />

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="nota-prompt">
              Por qué cambia la v{borrador.version}
            </Label>
            <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
              <span>Qué cambia, frente a la v{borrador.base ?? "—"}:</span>
              {etiquetasCambiadas.length ? (
                etiquetasCambiadas.map((e) => (
                  <span
                    key={e}
                    className="rounded-md bg-estado-aviso/15 px-1.5 py-0.5 text-estado-aviso-texto"
                  >
                    {e}
                  </span>
                ))
              ) : (
                <span>ninguna pieza todavía</span>
              )}
            </div>
            <Input
              id="nota-prompt"
              value={nota}
              onChange={(e) => setNota(e.target.value)}
              placeholder="El porqué: por ejemplo, «el agente omitía las reglas de cálculo en el PIM» (obligatorio para publicar)"
            />
            {nota.trim() && etiquetasCambiadas.length > 0 && (
              <p className="text-xs text-muted-foreground">
                Se publicará con la nota «
                {notaDePublicacion(etiquetasCambiadas, nota)}».
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <Button
              onClick={() => guardar.mutate()}
              disabled={
                (sinGuardar.length === 0 && !notaCambiada) || guardar.isPending
              }
            >
              {guardar.isPending ? "Guardando…" : "Guardar borrador"}
            </Button>
            <AlertDialog>
              <AlertDialogTrigger
                render={<Button variant="outline" />}
                disabled={
                  sinGuardar.length > 0 ||
                  !nota.trim() ||
                  sinCambios ||
                  publicar.isPending
                }
              >
                Publicar v{borrador.version}
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>
                    ¿Publicar {agente} v{borrador.version}?
                  </AlertDialogTitle>
                  <AlertDialogDescription>
                    Pasa a ser la versión activa: las ejecuciones y los
                    experimentos nuevos la usarán. Queda congelada; para volver
                    atrás se reactiva otra versión desde el historial.
                  </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>Cancelar</AlertDialogCancel>
                  <AlertDialogAction onClick={() => publicar.mutate()}>
                    Publicar
                  </AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
            <Link
              href={`/?prompts=${encodeURIComponent(`${agente}:borrador`)}`}
              className={cn(
                buttonVariants({ variant: "ghost" }),
                sinGuardar.length > 0 && "pointer-events-none opacity-50",
              )}
              aria-disabled={sinGuardar.length > 0}
            >
              Probar en una ejecución
            </Link>
            <div className="flex-1" />
            <AlertDialog>
              <AlertDialogTrigger render={<Button variant="destructive" />}>
                Descartar
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>
                    ¿Descartar el borrador v{borrador.version}?
                  </AlertDialogTitle>
                  <AlertDialogDescription>
                    Se pierde su texto. Las ejecuciones que ya corrieron con él
                    conservan su copia.
                  </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>Cancelar</AlertDialogCancel>
                  <AlertDialogAction
                    variant="destructive"
                    onClick={() => descartar.mutate()}
                  >
                    Descartar
                  </AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
          </div>

          {sinGuardar.length > 0 && (
            <p className="text-xs text-muted-foreground">
              Cambios sin guardar en:{" "}
              {sinGuardar
                .map((n) => PIEZAS.find((p) => p.nombre === n)?.etiqueta)
                .join(", ")}
              . Guarda antes de publicar o de probarlo en una ejecución.
            </p>
          )}
          {sinCambios && (
            <p className="text-xs text-muted-foreground">
              Idéntico a la v{borrador.base}: no hay nada que publicar.
            </p>
          )}
          {conflicto && (
            <div className="flex flex-wrap items-center gap-3 rounded-lg border border-estado-aviso/50 bg-estado-aviso/10 p-3 text-sm">
              <span>{guardar.error?.message}</span>
              <Button size="sm" variant="outline" onClick={refrescar}>
                Descartar mis cambios y recargar
              </Button>
            </div>
          )}
          {guardar.error && !conflicto && (
            <p className="text-sm text-destructive">{guardar.error.message}</p>
          )}
          {publicar.error && (
            <p className="text-sm text-destructive">{publicar.error.message}</p>
          )}
          {descartar.error && (
            <p className="text-sm text-destructive">
              {descartar.error.message}
            </p>
          )}
        </CardContent>
      </Card>
      <VistaPrevia
        agente={agente}
        piezas={piezas}
        onErrores={setErroresServidor}
      />
      <Comparador
        agente={agente}
        pieza={pieza}
        versiones={versiones}
        actual={piezas}
      />
    </>
  );
}

// --------------------------------------------------------------------------
// Historial
// --------------------------------------------------------------------------

function Historial({
  agente,
  versiones,
  hayBorrador,
}: {
  agente: string;
  versiones: VersionPrompt[];
  hayBorrador: boolean;
}) {
  const cliente = useQueryClient();
  const refrescar = () => {
    cliente.invalidateQueries({ queryKey: ["prompts"] });
    cliente.invalidateQueries({ queryKey: ["prompt", agente] });
    cliente.invalidateQueries({ queryKey: ["historial-prompts", agente] });
  };
  const activar = useMutation({
    mutationFn: (version: number) => api.activarPrompt(agente, version),
    onSuccess: refrescar,
  });
  const abrir = useMutation({
    mutationFn: (desde: number) => api.crearBorrador(agente, desde),
    onSuccess: refrescar,
  });

  return (
    <Card className="h-fit">
      <CardHeader>
        <CardTitle className="text-base">Versiones</CardTitle>
        <CardDescription>
          Las publicadas son inmutables. Reactivar una no crea versión.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
        <ol className="flex flex-col divide-y">
          {versiones.map((v) => (
            <li key={v.version} className="flex flex-col gap-1 py-2 text-sm">
              <div className="flex flex-wrap items-baseline gap-x-2">
                <span className="font-mono font-medium">v{v.version}</span>
                {v.activa && (
                  <span className="text-xs text-estado-exito-texto">
                    activa
                  </span>
                )}
                {v.estado === "borrador" && (
                  <span className="text-xs text-estado-aviso-texto">
                    borrador
                  </span>
                )}
                <span className="font-mono text-xs text-muted-foreground">
                  {v.hash.slice(0, 8)}
                </span>
              </div>
              <span className="text-xs text-muted-foreground">
                {formatearFecha(v.publicado ?? v.actualizado ?? v.creado)}
              </span>
              {v.nota && <span className="text-xs">{v.nota}</span>}
              {v.estado === "publicada" && (
                <div className="flex flex-wrap gap-2">
                  {!v.activa && (
                    <AlertDialog>
                      <AlertDialogTrigger
                        render={<Button size="xs" variant="outline" />}
                      >
                        Reactivar
                      </AlertDialogTrigger>
                      <AlertDialogContent>
                        <AlertDialogHeader>
                          <AlertDialogTitle>
                            ¿Reactivar {agente} v{v.version}?
                          </AlertDialogTitle>
                          <AlertDialogDescription>
                            Las ejecuciones nuevas usarán la v{v.version}. No se
                            crea ninguna versión y el cambio queda en el
                            historial de activaciones.
                          </AlertDialogDescription>
                        </AlertDialogHeader>
                        <AlertDialogFooter>
                          <AlertDialogCancel>Cancelar</AlertDialogCancel>
                          <AlertDialogAction
                            onClick={() => activar.mutate(v.version)}
                          >
                            Reactivar
                          </AlertDialogAction>
                        </AlertDialogFooter>
                      </AlertDialogContent>
                    </AlertDialog>
                  )}
                  {!hayBorrador && (
                    <Button
                      size="xs"
                      variant="ghost"
                      onClick={() => abrir.mutate(v.version)}
                    >
                      Borrador desde aquí
                    </Button>
                  )}
                </div>
              )}
            </li>
          ))}
        </ol>
        {activar.error && (
          <p className="text-sm text-destructive">{activar.error.message}</p>
        )}
        {abrir.error && (
          <p className="text-sm text-destructive">{abrir.error.message}</p>
        )}
      </CardContent>
    </Card>
  );
}
