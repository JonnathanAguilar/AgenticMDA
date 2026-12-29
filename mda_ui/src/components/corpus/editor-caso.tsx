"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GitCompare, History } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { formatearFecha } from "@/components/pipeline/etiquetas";
import { DiffPrompts } from "@/components/prompts/diff-prompts";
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
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { api, type CasoDetalle, ErrorApi } from "@/lib/api";
import { contarCambios, notaDeVersion, resumirCambios, type Cambios } from "@/lib/cambios";
import { estaEditado } from "@/lib/corpus";
import { cn } from "@/lib/utils";

/** Editor de un caso: la versión vigente se edita; restaurar crea una versión nueva (ADR-015). */
export function EditorCaso({ nombre, onEliminado }: { nombre: string; onEliminado: () => void }) {
  const [versionVista, setVersionVista] = useState<number | null>(null);
  const vigente = useQuery({ queryKey: ["caso", nombre], queryFn: () => api.caso(nombre) });
  const historial = useQuery({
    queryKey: ["versiones", nombre],
    queryFn: () => api.versiones(nombre),
  });

  if (vigente.error) {
    return <p className="text-sm text-destructive">{vigente.error.message}</p>;
  }
  if (!vigente.data) {
    return <p className="text-sm text-muted-foreground">Cargando…</p>;
  }

  const caso = vigente.data;
  const anterior = versionVista !== null && versionVista !== caso.version ? versionVista : null;

  return (
    <div className="flex flex-col gap-4">
      {anterior === null ? (
        <FormularioCaso
          // Una versión o un título nuevos reinician el formulario con lo guardado.
          key={`${caso.nombre}-${caso.version}-${caso.titulo}-${caso.descripcion}`}
          caso={caso}
          onEliminado={onEliminado}
        />
      ) : (
        <VersionAnterior
          nombre={nombre}
          version={anterior}
          vigente={caso}
          onVolver={() => setVersionVista(null)}
        />
      )}

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <History className="size-4" aria-hidden /> Versiones
          </CardTitle>
          <CardDescription>
            Inmutables. Cada ejecución registra la versión con la que corrió. Pulsa una para ver qué
            cambió en ella.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ol className="flex flex-col divide-y">
            {(historial.data ?? []).map((v) => (
              <li key={v.version}>
                <button
                  type="button"
                  onClick={() => setVersionVista(v.version)}
                  aria-current={(anterior ?? caso.version) === v.version ? "true" : undefined}
                  className={cn(
                    "flex w-full flex-wrap items-baseline gap-x-3 gap-y-1 px-1 py-2 text-left text-sm hover:bg-muted",
                    (anterior ?? caso.version) === v.version && "bg-muted",
                  )}
                >
                  <span className="font-mono font-medium">v{v.version}</span>
                  {v.version === caso.version && (
                    <span className="text-xs text-estado-exito-texto">vigente</span>
                  )}
                  <span className="text-muted-foreground">{formatearFecha(v.creado)}</span>
                  <span className="font-mono text-xs text-muted-foreground">{v.hash.slice(0, 12)}</span>
                  <span className={cn("w-full", v.nota ? "" : "text-muted-foreground italic")}>
                    {v.nota || (v.version === 1 ? "Versión inicial" : "Sin nota")}
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>
    </div>
  );
}

/** «+3 −1», con su resumen en palabras como título. */
function Contador({ cambios }: { cambios: Cambios }) {
  return (
    <span title={resumirCambios(cambios)} className="flex items-center gap-1.5 font-mono text-xs tabular-nums">
      <span className="text-estado-exito-texto">+{cambios.anadidas}</span>
      <span className="text-estado-error-texto">−{cambios.eliminadas}</span>
      <span className="font-sans text-muted-foreground">líneas</span>
    </span>
  );
}

function FormularioCaso({ caso, onEliminado }: { caso: CasoDetalle; onEliminado: () => void }) {
  const cliente = useQueryClient();
  const [titulo, setTitulo] = useState(caso.titulo);
  const [descripcion, setDescripcion] = useState(caso.descripcion ?? "");
  const [requisitos, setRequisitos] = useState(caso.requisitos);
  const [conNota, setConNota] = useState(false);
  const [nota, setNota] = useState("");
  const [verCambios, setVerCambios] = useState(false);

  const textoCambiado = estaEditado(caso.requisitos, requisitos);
  const cambios = useMemo(() => contarCambios(caso.requisitos, requisitos), [caso.requisitos, requisitos]);
  const datosCambiados =
    titulo.trim() !== caso.titulo || descripcion.trim() !== (caso.descripcion ?? "");

  const guardar = useMutation({
    mutationFn: () =>
      api.guardarCaso(caso.nombre, {
        requisitos,
        version_base: caso.version,
        // Sin nota del autor, el historial guarda el resumen del cambio: nunca queda mudo.
        nota: textoCambiado ? notaDeVersion(conNota ? nota : "", cambios) : "",
        titulo,
        descripcion,
      }),
    onSuccess: (actualizado) => {
      cliente.setQueryData(["caso", caso.nombre], actualizado);
      cliente.invalidateQueries({ queryKey: ["corpus"] });
      cliente.invalidateQueries({ queryKey: ["versiones", caso.nombre] });
    },
  });

  const eliminar = useMutation({
    mutationFn: () => api.eliminarCaso(caso.nombre),
    onSuccess: () => {
      cliente.removeQueries({ queryKey: ["caso", caso.nombre] });
      cliente.invalidateQueries({ queryKey: ["corpus"] });
      onEliminado();
    },
  });

  const conflicto = guardar.error instanceof ErrorApi && guardar.error.estado === 409;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-baseline gap-x-3">
          {caso.titulo}
          <span className="font-mono text-sm font-normal text-muted-foreground">
            {caso.nombre} · v{caso.version}
          </span>
        </CardTitle>
        <CardDescription>
          Guardar un texto distinto crea la versión {caso.version + 1}; la v{caso.version} no se
          modifica. Título y descripción se editan sin versión: no son entrada del pipeline.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="titulo">Título</Label>
            <Input id="titulo" value={titulo} onChange={(e) => setTitulo(e.target.value)} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="descripcion">Descripción</Label>
            <Input
              id="descripcion"
              value={descripcion}
              onChange={(e) => setDescripcion(e.target.value)}
            />
          </div>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="requisitos">Requisitos</Label>
          <Textarea
            id="requisitos"
            value={requisitos}
            onChange={(e) => setRequisitos(e.target.value)}
            className="min-h-80 leading-relaxed"
          />
        </div>

        {textoCambiado && (
          <div className="flex flex-col gap-3 rounded-lg border border-estado-aviso/50 bg-estado-aviso/5 p-3">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm">
              <span className="font-medium">Cambios de la versión {caso.version + 1}</span>
              <Contador cambios={cambios} />
              <Button
                variant="ghost"
                size="sm"
                aria-expanded={verCambios}
                onClick={() => setVerCambios((v) => !v)}
              >
                <GitCompare className="size-4" /> {verCambios ? "Ocultar los cambios" : "Ver los cambios"}
              </Button>
              {!conNota && (
                <Button variant="ghost" size="sm" className="ml-auto" onClick={() => setConNota(true)}>
                  Añadir una nota (opcional)
                </Button>
              )}
            </div>
            {verCambios && <DiffPrompts antes={caso.requisitos} despues={requisitos} />}
            {conNota ? (
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="nota">Por qué cambia</Label>
                <Input
                  id="nota"
                  autoFocus
                  value={nota}
                  onChange={(e) => setNota(e.target.value)}
                  placeholder="Por ejemplo: aclara que el descuento se aplica antes del IVA"
                />
              </div>
            ) : (
              <p className="text-xs text-muted-foreground">
                Sin nota, el historial registrará «{notaDeVersion("", cambios)}».
              </p>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-3">
          <Button
            onClick={() => guardar.mutate()}
            disabled={(!textoCambiado && !datosCambiados) || !requisitos.trim() || guardar.isPending}
          >
            {guardar.isPending
              ? "Guardando…"
              : textoCambiado
                ? `Guardar como versión ${caso.version + 1}`
                : "Guardar cambios"}
          </Button>
          {textoCambiado && (
            <Button variant="ghost" onClick={() => setRequisitos(caso.requisitos)}>
              Descartar los cambios del texto
            </Button>
          )}
          <Link href={`/?caso=${encodeURIComponent(caso.nombre)}`} className={buttonVariants({ variant: "outline" })}>
            Ejecutar este caso
          </Link>
          <div className="flex-1" />
          <AlertDialog>
            <AlertDialogTrigger render={<Button variant="destructive" />}>Eliminar</AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>¿Eliminar «{caso.titulo}»?</AlertDialogTitle>
                <AlertDialogDescription>
                  Se borran el caso y sus {caso.version} versiones. Las ejecuciones pasadas conservan
                  el texto con el que corrieron, pero ningún experimento podrá volver a usarlo.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>Cancelar</AlertDialogCancel>
                <AlertDialogAction variant="destructive" onClick={() => eliminar.mutate()}>
                  Eliminar definitivamente
                </AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </div>

        {conflicto && (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-estado-aviso/50 bg-estado-aviso/10 p-3 text-sm">
            <span>{guardar.error?.message} Otra pestaña o persona guardó antes que tú.</span>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                cliente.invalidateQueries({ queryKey: ["caso", caso.nombre] });
                cliente.invalidateQueries({ queryKey: ["versiones", caso.nombre] });
              }}
            >
              Descartar mis cambios y recargar
            </Button>
          </div>
        )}
        {guardar.error && !conflicto && (
          <p className="text-sm text-destructive">{guardar.error.message}</p>
        )}
        {eliminar.error && <p className="text-sm text-destructive">{eliminar.error.message}</p>}

        {/* Lo que trajo la versión vigente, sin tener que ir a buscarlo al historial. */}
        {caso.version > 1 && !textoCambiado && (
          <details className="text-sm">
            <summary className="cursor-pointer text-muted-foreground">
              Qué cambió en la v{caso.version} respecto a la v{caso.version - 1}
            </summary>
            <div className="mt-2">
              <DiffEntreVersiones nombre={caso.nombre} antes={caso.version - 1} despues={caso.requisitos} />
            </div>
          </details>
        )}
      </CardContent>
    </Card>
  );
}

/** Diff del texto de una versión guardada (`antes`) contra otro texto. */
function DiffEntreVersiones({ nombre, antes, despues }: { nombre: string; antes: number; despues: string }) {
  const consulta = useVersion(nombre, antes);
  if (consulta.error) return <p className="text-sm text-destructive">{consulta.error.message}</p>;
  if (!consulta.data) return <p className="text-sm text-muted-foreground">Cargando la v{antes}…</p>;
  return (
    <div className="flex flex-col gap-2">
      <Contador cambios={contarCambios(consulta.data.requisitos, despues)} />
      <DiffPrompts antes={consulta.data.requisitos} despues={despues} />
    </div>
  );
}

/** Una versión es inmutable: nunca se queda obsoleta. */
function useVersion(nombre: string, version: number) {
  return useQuery({
    queryKey: ["caso", nombre, version],
    queryFn: () => api.caso(nombre, version),
    staleTime: Infinity,
  });
}

function VersionAnterior({
  nombre,
  version,
  vigente,
  onVolver,
}: {
  nombre: string;
  version: number;
  vigente: CasoDetalle;
  onVolver: () => void;
}) {
  const cliente = useQueryClient();
  const consulta = useVersion(nombre, version);

  const restaurar = useMutation({
    mutationFn: () =>
      api.guardarCaso(nombre, {
        requisitos: consulta.data!.requisitos,
        version_base: vigente.version,
        nota: `Restaura el texto de la v${version}`,
      }),
    onSuccess: (actualizado) => {
      cliente.setQueryData(["caso", nombre], actualizado);
      cliente.invalidateQueries({ queryKey: ["corpus"] });
      cliente.invalidateQueries({ queryKey: ["versiones", nombre] });
      onVolver();
    },
  });

  const texto = consulta.data?.requisitos;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-baseline gap-x-3">
          Versión {version}
          <span className="text-sm font-normal text-muted-foreground">solo lectura</span>
        </CardTitle>
        <CardDescription>{consulta.data?.nota || (version === 1 ? "Versión inicial." : "Sin nota.")}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {consulta.error && <p className="text-sm text-destructive">{consulta.error.message}</p>}
        {texto === undefined ? (
          <p className="text-sm text-muted-foreground">Cargando…</p>
        ) : (
          <Tabs defaultValue={version > 1 ? "previa" : "texto"}>
            <TabsList className="h-auto flex-wrap">
              {version > 1 && <TabsTrigger value="previa">Qué cambió en la v{version}</TabsTrigger>}
              <TabsTrigger value="vigente">Frente a la vigente (v{vigente.version})</TabsTrigger>
              <TabsTrigger value="texto">Texto completo</TabsTrigger>
            </TabsList>
            {version > 1 && (
              <TabsContent value="previa" className="pt-2">
                <p className="mb-2 text-xs text-muted-foreground">
                  Izquierda: v{version - 1}. Derecha: v{version}.
                </p>
                <DiffEntreVersiones nombre={nombre} antes={version - 1} despues={texto} />
              </TabsContent>
            )}
            <TabsContent value="vigente" className="flex flex-col gap-2 pt-2">
              <p className="text-xs text-muted-foreground">
                Izquierda: esta v{version}. Derecha: la vigente v{vigente.version}. Es lo que cambiaría
                al restaurarla, al revés.
              </p>
              <Contador cambios={contarCambios(texto, vigente.requisitos)} />
              <DiffPrompts antes={texto} despues={vigente.requisitos} />
            </TabsContent>
            <TabsContent value="texto" className="pt-2">
              <Textarea readOnly value={texto} className="min-h-80 leading-relaxed text-muted-foreground" />
            </TabsContent>
          </Tabs>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={() => restaurar.mutate()} disabled={!consulta.data || restaurar.isPending}>
            {restaurar.isPending ? "Restaurando…" : `Restaurar como versión ${vigente.version + 1}`}
          </Button>
          <Button variant="outline" onClick={onVolver}>
            Volver a la vigente (v{vigente.version})
          </Button>
          {restaurar.error && <p className="text-sm text-destructive">{restaurar.error.message}</p>}
        </div>
      </CardContent>
    </Card>
  );
}
