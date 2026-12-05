"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { ChevronRight } from "lucide-react";

import { Selector } from "@/components/selector";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { estaEditado } from "@/lib/corpus";
import { EJEMPLO, apartadosVacios, esqueleto, limpiarGuia } from "@/lib/guia-requisitos";
import { peticionDePrompts, type SeleccionPrompts } from "@/lib/prompts";
import {
  MIN_CARACTERES_REQUISITOS,
  MIN_PALABRAS_REQUISITOS,
  validarRequisitos,
} from "@/lib/validaciones";

import { peticionDeModelos, SelectorModelos, type SeleccionModelos } from "./selector-modelos";
import { SelectorPrompts, seleccionDesdeUrl } from "./selector-prompts";

export function NuevaEjecucion() {
  const router = useRouter();
  // `/?caso=nombre` llega desde «Ejecutar este caso» de la página del corpus.
  const parametros = useSearchParams();
  const [caso, setCaso] = useState(() => parametros.get("caso") ?? "");
  // `null`: el texto es el del caso elegido, sin tocar.
  const [texto, setTexto] = useState<string | null>(null);
  // Por defecto el pipeline se detiene tras cada capa para que el usuario la revise
  // (ADR-019); los experimentos corren sin ella, desde el arnés.
  const [revisionHumana, setRevisionHumana] = useState(true);
  // `/?prompts=CIM:borrador` llega desde «Probar en una ejecución» del editor de prompts.
  const [prompts, setPrompts] = useState<SeleccionPrompts>(() =>
    seleccionDesdeUrl(parametros.get("prompts")),
  );

  const [modelos, setModelos] = useState<SeleccionModelos>({});
  const cambiosPrompts = Object.values(prompts).filter(Boolean).length;
  const cambiosModelos = Object.values(modelos).filter(Boolean).length;
  // Abierta de entrada si se llegó con una selección (desde «Probar en una ejecución»).
  const [avanzada, setAvanzada] = useState(cambiosPrompts > 0);

  const corpus = useQuery({ queryKey: ["corpus"], queryFn: api.corpus });
  const cargado = useQuery({
    queryKey: ["caso", caso],
    queryFn: () => api.caso(caso),
    enabled: caso !== "",
  });

  // `/?desde=run-…` llega desde «Lanzar de nuevo con este texto» de una ejecución.
  const desde = parametros.get("desde");
  const anterior = useQuery({
    queryKey: ["ejecucion", desde],
    queryFn: () => api.obtenerEjecucion(desde!),
    enabled: Boolean(desde) && caso === "",
  });
  const requisitos = texto ?? cargado.data?.requisitos ?? (caso === "" ? anterior.data?.nl_requirements : undefined) ?? "";
  // Reunión 03: con la guía, se envía sin las pistas que no se tocaron.
  const aEnviar = limpiarGuia(requisitos);
  const validacion = validarRequisitos(aEnviar);
  const vacios = apartadosVacios(requisitos);
  const [verEjemplo, setVerEjemplo] = useState(false);
  const editado =
    caso !== "" && estaEditado(cargado.data?.requisitos, requisitos);

  const lanzar = useMutation({
    mutationFn: api.lanzar,
    onSuccess: (datos) => router.push(`/runs/${datos.run_id}`),
  });

  const elegirCaso = (nombre: string) => {
    setCaso(nombre);
    setTexto(nombre ? null : "");
  };

  const enviar = (e: React.FormEvent) => {
    e.preventDefault();
    if (!validacion.valido) return;
    // El backend compara el hash: si el texto no es el de la versión, registra la
    // ejecución como editada y no como el caso del corpus (ADR-015).
    lanzar.mutate({
      requisitos: aEnviar,
      revision_humana: revisionHumana,
      caso: caso || null,
      version: cargado.data?.version ?? null,
      prompts: peticionDePrompts(prompts),
      modelos: peticionDeModelos(modelos),
    });
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Nueva ejecución</CardTitle>
        <CardDescription>
          Requisitos del negocio en lenguaje natural. El pipeline los transforma
          en CIM, PIM, PSM, código y un servicio contenerizado, validando cada
          capa.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={enviar} className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-4">
            <div className="flex flex-wrap items-center gap-2">
              <Label htmlFor="caso">Caso del corpus</Label>
              <Selector
                id="caso"
                valor={caso}
                onCambio={elegirCaso}
                className="w-full min-w-64 sm:w-auto"
                opciones={[
                  { valor: "", etiqueta: "Escribir a mano" },
                  ...(corpus.data ?? []).map((c) => ({
                    valor: c.nombre,
                    etiqueta: (
                      <span className="flex items-baseline gap-2">
                        {c.titulo}
                        <span className="font-mono text-xs text-muted-foreground">v{c.version_vigente}</span>
                      </span>
                    ),
                  })),
                ]}
              />
              <Link
                href="/corpus"
                className="text-sm text-primary hover:underline"
              >
                Editar corpus
              </Link>
            </div>
            <div className="flex items-center gap-2">
              <Checkbox
                id="revision-humana"
                checked={revisionHumana}
                onCheckedChange={(valor) => setRevisionHumana(valor)}
              />
              <Label htmlFor="revision-humana" className="font-normal">
                Revisar y aprobar cada capa antes de continuar
              </Label>
            </div>
          </div>

          <div className="rounded-lg border">
            <button
              type="button"
              aria-expanded={avanzada}
              aria-controls="configuracion-avanzada"
              onClick={() => setAvanzada((v) => !v)}
              className="flex w-full flex-wrap items-center gap-2 px-3 py-2.5 text-left text-sm hover:bg-muted/50"
            >
              <ChevronRight
                className={cn("size-4 transition-transform motion-reduce:transition-none", avanzada && "rotate-90")}
                aria-hidden
              />
              <span className="font-medium">Configuración avanzada</span>
              <span className="text-muted-foreground">
                ·{" "}
                {cambiosPrompts + cambiosModelos === 0
                  ? "prompts activos y modelos por defecto"
                  : [
                      cambiosPrompts > 0 && `${cambiosPrompts} ${cambiosPrompts === 1 ? "prompt elegido" : "prompts elegidos"}`,
                      cambiosModelos > 0 && `${cambiosModelos} ${cambiosModelos === 1 ? "modelo cambiado" : "modelos cambiados"}`,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
              </span>
              {Object.values(prompts).includes("borrador") && (
                <span className="rounded-md bg-estado-aviso/15 px-1.5 text-xs text-estado-aviso-texto">
                  con borrador
                </span>
              )}
            </button>
            {/* Montada aunque esté cerrada: así no se pierde lo elegido al plegarla. */}
            <div id="configuracion-avanzada" hidden={!avanzada} className="flex flex-col gap-5 border-t p-3">
              <SelectorPrompts seleccion={prompts} onCambio={setPrompts} />
              <SelectorModelos seleccion={modelos} onCambio={setModelos} />
            </div>
          </div>

          <div className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={requisitos.trim().length > 0}
                title={requisitos.trim().length > 0 ? "Vacía el cuadro para usar la guía" : undefined}
                onClick={() => {
                  setCaso("");
                  setTexto(esqueleto());
                }}
              >
                Usar la guía
              </Button>
              <Button type="button" size="sm" variant="ghost" aria-expanded={verEjemplo} onClick={() => setVerEjemplo((v) => !v)}>
                {verEjemplo ? "Ocultar el ejemplo" : "Ver un ejemplo"}
              </Button>
              <span className="text-xs text-muted-foreground">
                Lo mínimo que el sistema necesita saber, en tus palabras.
              </span>
            </div>
            {verEjemplo && (
              <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-md border bg-muted/40 p-3 text-xs">
                {EJEMPLO}
              </pre>
            )}
            <Textarea
              value={requisitos}
              onChange={(e) => setTexto(e.target.value)}
              placeholder={
                cargado.isFetching
                  ? "Cargando el caso…"
                  : "Describe el negocio y lo que necesita el sistema…"
              }
              aria-invalid={requisitos.trim().length > 0 && !validacion.valido}
              className="min-h-48"
            />
            {vacios.length > 0 && (
              <p className="rounded-md border border-estado-aviso/50 bg-estado-aviso/10 p-2 text-xs">
                Te falta describir: {vacios.join(", ")}. Puedes lanzar igual; el agente preguntará por lo que no
                quede claro.
              </p>
            )}
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              {requisitos.trim().length > 0 && !validacion.valido ? (
                <p className="font-medium text-destructive">
                  {validacion.motivo}
                </p>
              ) : requisitos.trim().length > 0 && validacion.valido ? (
                <p className="font-medium text-estado-exito-texto">
                  ✓ Longitud adecuada para procesar los requisitos
                </p>
              ) : (
                <p className="text-muted-foreground">
                  Mínimo {MIN_CARACTERES_REQUISITOS} caracteres y{" "}
                  {MIN_PALABRAS_REQUISITOS} palabras para guiar a los agentes.
                </p>
              )}
              <span className="font-mono text-muted-foreground">
                {validacion.caracteres} car. · {validacion.palabras} pal.
              </span>
            </div>
          </div>

          {editado && cargado.data && (
            <div className="flex flex-wrap items-center gap-3 rounded-lg border border-estado-aviso/50 bg-estado-aviso/10 p-3 text-sm">
              <span>
                Texto modificado: se lanzará como texto libre, basado en{" "}
                {cargado.data.titulo} v{cargado.data.version}, y no contará como
                ese caso del corpus.
              </span>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setTexto(null)}
              >
                Deshacer cambios
              </Button>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3">
            <Button
              type="submit"
              disabled={!validacion.valido || lanzar.isPending}
            >
              {lanzar.isPending ? "Lanzando…" : "Lanzar ejecución"}
            </Button>
            {lanzar.error && (
              <p className="text-sm text-destructive">{lanzar.error.message}</p>
            )}
            {corpus.error && (
              <p className="text-sm text-destructive">
                No se pudo cargar el corpus: {corpus.error.message}
              </p>
            )}
            {cargado.error && (
              <p className="text-sm text-destructive">
                {cargado.error.message}
              </p>
            )}
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
