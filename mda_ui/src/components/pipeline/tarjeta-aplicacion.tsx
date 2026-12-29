"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  ExternalLink,
  LoaderCircle,
  Play,
  Power,
  Rocket,
  Trash2,
} from "lucide-react";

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
import { api } from "@/lib/api";

const EN_CURSO: Record<string, string> = {
  levantando: "Levantando…",
  apagando: "Apagando…",
  eliminando: "Eliminando…",
};

/** Levanta la aplicación generada con Docker. Apagar conserva la base; eliminar la borra. */
export function TarjetaAplicacion({ runId }: { runId: string }) {
  const clienteConsultas = useQueryClient();
  const estado = useQuery({
    queryKey: ["aplicacion", runId],
    queryFn: () => api.aplicacion(runId),
    refetchInterval: (consulta) =>
      EN_CURSO[consulta.state.data?.estado ?? ""] ? 2000 : false,
  });
  const alTerminar = () =>
    clienteConsultas.invalidateQueries({ queryKey: ["aplicacion", runId] });
  const [demostracion, setDemostracion] = useState(false);
  const levantar = useMutation({
    mutationFn: () => api.levantarAplicacion(runId, demostracion),
    onSuccess: alTerminar,
  });
  const apagar = useMutation({
    mutationFn: () => api.apagarAplicacion(runId),
    onSuccess: alTerminar,
  });
  const eliminar = useMutation({
    mutationFn: () => api.eliminarAplicacion(runId),
    onSuccess: alTerminar,
  });

  const actual = estado.data?.estado ?? "detenida";
  const trabajando = EN_CURSO[actual];
  const pidiendo = levantar.isPending || apagar.isPending || eliminar.isPending;
  const error = levantar.error ?? apagar.error ?? eliminar.error;

  return (
    <Card className="border-indigo-500/30">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <Rocket className="size-4" /> Aplicación generada
          {actual === "lista" && <Insignia tono="exito">encendida</Insignia>}
          {actual === "apagada" && <Insignia tono="neutro">apagada</Insignia>}
        </CardTitle>
        <CardDescription>
          El sistema completo corriendo en Docker con PostgreSQL. Arranca
          vacío: en la primera visita creas la cuenta del administrador.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap items-center gap-3">
        {trabajando ? (
          <Button disabled>
            <LoaderCircle className="size-4 motion-safe:animate-spin" />{" "}
            {trabajando}
          </Button>
        ) : actual === "lista" && estado.data?.url ? (
          <>
            <a
              href={estado.data.url}
              target="_blank"
              rel="noreferrer"
              className={buttonVariants()}
            >
              <ExternalLink className="size-4" /> Abrir la aplicación
            </a>
            <code className="text-xs text-muted-foreground">
              {estado.data.url}
            </code>
            <Button
              variant="outline"
              disabled={pidiendo}
              onClick={() => apagar.mutate()}
              title="Para los contenedores. La base y sus datos se conservan."
            >
              <Power className="size-4" /> Apagar
            </Button>
          </>
        ) : (
          <>
            <Button disabled={pidiendo} onClick={() => levantar.mutate()}>
              <Play className="size-4" />
              {actual === "apagada"
                ? "Encender"
                : actual === "error"
                  ? "Reintentar"
                  : "Levantar la aplicación"}
            </Button>
            {/* Encender una apagada conserva su base: la opción solo cuenta al crearla. */}
            {actual !== "apagada" && (
              <label className="flex items-center gap-2 text-sm text-muted-foreground">
                <input
                  type="checkbox"
                  checked={demostracion}
                  onChange={(e) => setDemostracion(e.target.checked)}
                />
                Con datos de demostración
              </label>
            )}
          </>
        )}

        {/* Solo hay algo que eliminar si existe en Docker (encendida, apagada o a medias). */}
        {!trabajando && ["lista", "apagada", "error"].includes(actual) && (
          <BotonEliminar
            disabled={pidiendo}
            onEliminar={() => eliminar.mutate()}
          />
        )}

        {estado.data?.detalle && actual === "error" && (
          <ErrorDespliegue detalle={estado.data.detalle} />
        )}
        {estado.data?.detalle && actual !== "error" && (
          <span className="text-sm text-muted-foreground">
            {estado.data.detalle}
          </span>
        )}
        {error && (
          <span className="text-sm text-destructive">{error.message}</span>
        )}
      </CardContent>
    </Card>
  );
}

function Insignia({
  tono,
  children,
}: {
  tono: "exito" | "neutro";
  children: React.ReactNode;
}) {
  return (
    <span
      className={
        tono === "exito"
          ? "rounded-md bg-estado-exito/15 px-1.5 text-xs font-medium text-estado-exito-texto"
          : "rounded-md bg-muted px-1.5 text-xs font-medium text-muted-foreground"
      }
    >
      {children}
    </span>
  );
}

function BotonEliminar({
  disabled,
  onEliminar,
}: {
  disabled: boolean;
  onEliminar: () => void;
}) {
  return (
    <AlertDialog>
      <AlertDialogTrigger
        render={
          <Button
            variant="ghost"
            className="text-destructive hover:text-destructive"
            disabled={disabled}
          />
        }
      >
        <Trash2 className="size-4" /> Eliminar
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>
            ¿Eliminar la aplicación por completo?
          </AlertDialogTitle>
          <AlertDialogDescription>
            Se borran sus contenedores, sus imágenes y la base de datos con todo
            lo que hayas registrado en ella. El código generado no se toca:
            puedes volver a levantarla, pero empezará vacía otra vez.
            Si solo quieres liberar recursos, usa «Apagar».
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancelar</AlertDialogCancel>
          <AlertDialogAction variant="destructive" onClick={onEliminar}>
            Eliminar con sus datos
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

/**
 * El error de un despliegue en una línea («Creando las tablas… falló»), con la salida
 * de Docker o de PostgreSQL plegada: puede ocupar media pantalla.
 */
function ErrorDespliegue({ detalle }: { detalle: string }) {
  const corte = detalle.indexOf(": ");
  const titulo =
    corte > 0 && corte < 120
      ? detalle.slice(0, corte)
      : "No se pudo levantar la aplicación";
  const resto = corte > 0 && corte < 120 ? detalle.slice(corte + 2) : detalle;
  return (
    <details className="w-full text-sm">
      <summary className="cursor-pointer font-medium text-destructive">
        {titulo}. Ver el detalle
      </summary>
      <pre className="mt-2 max-h-48 overflow-auto rounded-md bg-muted/50 p-2 font-mono text-xs whitespace-pre-wrap">
        {resto}
      </pre>
    </details>
  );
}
