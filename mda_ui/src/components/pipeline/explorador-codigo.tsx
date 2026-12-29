"use client";

import { useEffect, useMemo, useState } from "react";

import {
  type ArtefactoCodigo,
  type DecisionCuerpo,
  ETIQUETA_ORIGEN_CUERPO,
  archivoDeOperacion,
  resumirCuerpos,
} from "@/lib/artefactos";
import type { Tono } from "@/lib/api";
import { cn } from "@/lib/utils";

import { Tonal } from "./etiquetas";

const LENGUAJES: Record<string, string> = {
  py: "python",
  sql: "sql",
  txt: "text",
  md: "markdown",
  yml: "yaml",
  yaml: "yaml",
  toml: "toml",
  json: "json",
};

function lenguajeDe(ruta: string): string {
  if (ruta.endsWith(".env.example")) return "ini";
  return LENGUAJES[ruta.split(".").pop() ?? ""] ?? "text";
}

const TONO_ORIGEN: Record<DecisionCuerpo["origen"], Tono> = {
  plantilla: "exito",
  ocl: "exito",
  llm: "activo",
};

/**
 * Origen del cuerpo de cada operación (R2-F3): derivado del PIM o escrito por el
 * modelo, con el motivo. Un clic abre el archivo de la operación.
 */
function OrigenesDeCuerpos({
  cuerpos,
  alElegir,
}: {
  cuerpos: (DecisionCuerpo & { ruta?: string })[];
  alElegir: (ruta: string) => void;
}) {
  const resumen = resumirCuerpos(cuerpos);
  return (
    <details className="rounded-lg border p-2 text-sm" open={resumen.llm > 0}>
      <summary className="cursor-pointer select-none">
        Cuerpos de las operaciones: {resumen.derivadas} de {resumen.total} derivados del PIM (
        {resumen.plantilla} por plantilla, {resumen.ocl} compilados del OCL) · {resumen.llm} del
        modelo
      </summary>
      <ul className="mt-2 flex flex-col gap-1">
        {cuerpos.map((decision) => (
          <li key={decision.operacion} className="flex flex-wrap items-baseline gap-2">
            <button
              type="button"
              disabled={!decision.ruta}
              onClick={() => decision.ruta && alElegir(decision.ruta)}
              className="font-mono text-xs hover:underline disabled:no-underline"
            >
              {decision.operacion} {decision.nombre}
            </button>
            <Tonal tono={TONO_ORIGEN[decision.origen]}>{ETIQUETA_ORIGEN_CUERPO[decision.origen]}</Tonal>
            {decision.motivo && <span className="text-xs text-muted-foreground">{decision.motivo}</span>}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Árbol del proyecto generado con el origen de cada archivo (ADR-010). */
export function ExploradorCodigo({ codigo }: { codigo: ArtefactoCodigo }) {
  const archivos = useMemo(
    () => [...codigo.archivos].sort((a, b) => a.ruta.localeCompare(b.ruta)),
    [codigo.archivos],
  );
  const primero = archivos.find((a) => a.origen === "mixto") ?? archivos[0];
  const [seleccion, setSeleccion] = useState(primero?.ruta ?? "");
  const [html, setHtml] = useState<{ ruta: string; html: string } | null>(null);

  const actual = archivos.find((a) => a.ruta === seleccion);
  const mixtos = archivos.filter((a) => a.origen !== "plantilla").length;
  const cuerpos = useMemo(
    () => (codigo.cuerpos ?? []).map((d) => ({ ...d, ruta: archivoDeOperacion(archivos, d.nombre) })),
    [codigo.cuerpos, archivos],
  );
  const derivados = new Set(cuerpos.filter((d) => d.origen !== "llm").map((d) => d.ruta));

  useEffect(() => {
    if (!actual) return;
    let vigente = true;
    // Shiki se carga bajo demanda: pesa lo suyo y solo se necesita en esta pestaña.
    import("shiki").then(({ codeToHtml }) =>
      codeToHtml(actual.contenido, {
        lang: lenguajeDe(actual.ruta),
        themes: { light: "github-light", dark: "github-dark" },
        defaultColor: false,
      }).then((resultado) => {
        if (vigente) setHtml({ ruta: actual.ruta, html: resultado });
      }),
    );
    return () => {
      vigente = false;
    };
  }, [actual]);

  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-muted-foreground">
        {archivos.length} archivos · {archivos.length - mixtos} solo de plantilla · {mixtos} con
        cuerpo del modelo
      </p>
      {cuerpos.length > 0 && <OrigenesDeCuerpos cuerpos={cuerpos} alElegir={setSeleccion} />}
      <div className="grid gap-3 md:grid-cols-[18rem_1fr]">
        <ul className="max-h-[32rem] overflow-y-auto rounded-lg border p-1 font-mono text-xs">
          {archivos.map((archivo) => (
            <li key={archivo.ruta}>
              <button
                type="button"
                onClick={() => setSeleccion(archivo.ruta)}
                className={cn(
                  "flex w-full items-center justify-between gap-2 rounded px-2 py-1 text-left hover:bg-muted",
                  archivo.ruta === seleccion && "bg-muted font-semibold",
                )}
              >
                <span className="truncate">{archivo.ruta}</span>
                {archivo.origen !== "plantilla" && <Tonal tono="activo">modelo</Tonal>}
                {derivados.has(archivo.ruta) && <Tonal tono="exito">PIM</Tonal>}
              </button>
            </li>
          ))}
        </ul>
        <div className="min-w-0 overflow-hidden rounded-lg border">
          <div className="border-b bg-muted/40 px-3 py-1.5 font-mono text-xs">{seleccion}</div>
          {html && html.ruta === seleccion ? (
            <div
              className="codigo max-h-[32rem] overflow-auto text-xs [&_pre]:p-3"
              // HTML generado por Shiki a partir del texto del archivo, que escapa.
              dangerouslySetInnerHTML={{ __html: html.html }}
            />
          ) : (
            <pre className="max-h-[32rem] overflow-auto p-3 text-xs">{actual?.contenido}</pre>
          )}
        </div>
      </div>
    </div>
  );
}
