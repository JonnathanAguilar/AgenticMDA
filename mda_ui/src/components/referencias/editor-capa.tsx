"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ExploradorCodigo } from "@/components/pipeline/explorador-codigo";
import { VisorJson } from "@/components/pipeline/visor-json";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, type ReferenciaDetalle, type ValidacionCapa } from "@/lib/api";
import type { ArtefactoCodigo, ArtefactoJson } from "@/lib/artefactos";
import { analizar, comoTexto, type CapaReferencia } from "@/lib/referencias";

/** Una capa de la referencia, con el rechazo del Micro-QA tal como llega. */
export function EditorCapa({
  caso,
  version,
  capa,
  artefacto,
  validacion,
}: {
  caso: string;
  version: string;
  capa: CapaReferencia;
  artefacto: Record<string, unknown> | null;
  validacion: ValidacionCapa;
}) {
  const cliente = useQueryClient();
  const [texto, setTexto] = useState<string | null>(null);
  const [errorLocal, setErrorLocal] = useState<string | null>(null);

  const guardar = useMutation({
    mutationFn: (datos: Record<string, unknown>) =>
      api.guardarCapaReferencia(caso, version, capa, datos),
    onSuccess: (detalle) => {
      cliente.setQueryData(["referencia", caso, version], detalle);
      cliente.invalidateQueries({ queryKey: ["referencias"] });
      setTexto(null);
      setErrorLocal(null);
    },
  });

  const valor = texto ?? comoTexto(artefacto);
  const editando = texto !== null;

  const enviar = () => {
    const analisis = analizar(valor);
    if (!analisis.valido) {
      setErrorLocal(analisis.error);
      return;
    }
    setErrorLocal(null);
    guardar.mutate(analisis.artefacto);
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-baseline gap-3 text-base">
          {capa}
          {validacion.presente ? (
            <span
              className={
                validacion.valida
                  ? "text-sm font-normal text-emerald-700 dark:text-emerald-300"
                  : "text-sm font-normal text-destructive"
              }
            >
              {validacion.valida ? "pasa el Micro-QA" : "rechazada por el Micro-QA"}
            </span>
          ) : (
            <span className="text-sm font-normal text-muted-foreground">sin redactar</span>
          )}
        </CardTitle>
        <CardDescription>
          Se valida con la referencia anterior como contexto, igual que en el pipeline.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {validacion.error && (
          <pre className="max-h-48 overflow-auto rounded-lg border border-destructive/40 bg-destructive/10 p-3 font-mono text-xs whitespace-pre-wrap">
            {validacion.error}
          </pre>
        )}

        {artefacto &&
          (capa === "CODE" ? (
            <ExploradorCodigo codigo={artefacto as unknown as ArtefactoCodigo} />
          ) : (
            <VisorJson capa={capa} datos={artefacto as ArtefactoJson} />
          ))}

        <details open={editando}>
          <summary className="cursor-pointer text-sm font-medium">Editar JSON</summary>
          <div className="mt-3 flex flex-col gap-3">
            <textarea
              value={valor}
              onChange={(e) => setTexto(e.target.value)}
              spellCheck={false}
              className="min-h-96 w-full rounded-lg border bg-background p-3 font-mono text-xs"
            />
            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={enviar} disabled={!editando || guardar.isPending}>
                {guardar.isPending ? "Guardando…" : `Guardar ${capa}`}
              </Button>
              {editando && (
                <Button
                  variant="outline"
                  onClick={() => {
                    setTexto(null);
                    setErrorLocal(null);
                  }}
                >
                  Descartar cambios
                </Button>
              )}
              {errorLocal && <p className="text-sm text-destructive">{errorLocal}</p>}
              {guardar.error && (
                <pre className="max-h-40 w-full overflow-auto rounded-lg border border-destructive/40 bg-destructive/10 p-3 font-mono text-xs whitespace-pre-wrap">
                  {guardar.error.message}
                </pre>
              )}
            </div>
          </div>
        </details>
      </CardContent>
    </Card>
  );
}

export type { ReferenciaDetalle };
