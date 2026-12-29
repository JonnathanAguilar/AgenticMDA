"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Tonal } from "@/components/pipeline/etiquetas";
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
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, type ReferenciaResumen } from "@/lib/api";
import {
  CAPAS_REFERENCIA,
  ESTADOS_REFERENCIA,
  historiasSinClave,
  type CapaReferencia,
} from "@/lib/referencias";
import { cn } from "@/lib/utils";

import { ClavesHistorias } from "./claves-historias";
import { EditorCapa } from "./editor-capa";
import { TablaSinonimos } from "./tabla-sinonimos";

/** Revisión de las referencias congeladas del OE3. */
export function GestorReferencias() {
  const lista = useQuery({ queryKey: ["referencias"], queryFn: api.referencias });
  const [elegida, setElegida] = useState<ReferenciaResumen | null>(null);

  const referencias = lista.data ?? [];
  const actual = elegida ?? referencias[0] ?? null;

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-xl font-semibold">Referencias</h1>
        <p className="text-sm text-muted-foreground">
          La cadena CIM → PIM → PSM → Código de cada caso, revisada y congelada. Los ensayos por
          agente reciben estos artefactos como entrada fija, y la calidad de un modelo se mide
          comparando lo que produce contra ellos.
        </p>
      </div>

      {lista.error && (
        <p className="text-sm text-destructive">
          No se pudieron cargar las referencias: {lista.error.message}
        </p>
      )}
      {lista.data?.length === 0 && (
        <p className="text-sm text-muted-foreground">
          Todavía no hay referencias. Redáctalas con{" "}
          <code className="font-mono">scripts/redactar_referencias.py --caso &lt;caso&gt; --si</code>.
        </p>
      )}

      {actual && (
        <div className="grid gap-6 md:grid-cols-[16rem_1fr]">
          <ul className="flex flex-col gap-1">
            {referencias.map((referencia) => {
              const info = ESTADOS_REFERENCIA[referencia.estado];
              const activa =
                referencia.caso === actual.caso && referencia.version === actual.version;
              return (
                <li key={`${referencia.caso}/${referencia.version}`}>
                  <button
                    type="button"
                    onClick={() => setElegida(referencia)}
                    aria-current={activa ? "true" : undefined}
                    className={cn(
                      "w-full rounded-lg border px-3 py-2 text-left transition-colors hover:bg-muted",
                      activa && "border-primary bg-muted",
                    )}
                  >
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="font-mono text-sm">{referencia.caso}</span>
                      <span className="font-mono text-xs text-muted-foreground">
                        {referencia.version}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center gap-2">
                      <Tonal tono={info?.tono ?? "neutro"}>{info?.etiqueta ?? referencia.estado}</Tonal>
                      <span className="text-xs text-muted-foreground">
                        {referencia.capas_validas.length}/4 capas
                      </span>
                    </div>
                  </button>
                </li>
              );
            })}
          </ul>

          <DetalleReferencia
            key={`${actual.caso}/${actual.version}`}
            caso={actual.caso}
            version={actual.version}
          />
        </div>
      )}
    </div>
  );
}

function DetalleReferencia({ caso, version }: { caso: string; version: string }) {
  const cliente = useQueryClient();
  const consulta = useQuery({
    queryKey: ["referencia", caso, version],
    queryFn: () => api.referencia(caso, version),
  });

  const congelar = useMutation({
    mutationFn: () => api.congelarReferencia(caso, version, {}),
    onSuccess: (detalle) => {
      cliente.setQueryData(["referencia", caso, version], detalle);
      cliente.invalidateQueries({ queryKey: ["referencias"] });
    },
  });

  if (consulta.error) return <p className="text-sm text-destructive">{consulta.error.message}</p>;
  if (!consulta.data) return <p className="text-sm text-muted-foreground">Cargando…</p>;

  const detalle = consulta.data;
  const info = ESTADOS_REFERENCIA[detalle.estado];
  const cim = detalle.capas.CIM as Record<string, unknown> | null;
  const pendientes = historiasSinClave(cim);
  const hashes = (detalle.manifiesto?.archivos ?? {}) as Record<string, string>;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="font-mono text-lg font-semibold">
          {caso} · {version}
        </h2>
        <Tonal tono={info?.tono ?? "neutro"}>{info?.etiqueta ?? detalle.estado}</Tonal>
        <span className="text-xs text-muted-foreground">{info?.ayuda}</span>
        <div className="flex-1" />
        <AlertDialog>
          <AlertDialogTrigger
            render={<Button disabled={detalle.estado !== "borrador" || congelar.isPending} />}
          >
            {detalle.estado === "congelada" ? "Congelada" : "Congelar"}
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>¿Congelar {caso} {version}?</AlertDialogTitle>
              <AlertDialogDescription>
                Se guarda el hash de cada archivo. Podrás seguir editando, pero el caso volverá a
                borrador y habrá que congelarlo otra vez.
                {pendientes.length > 0 && (
                  <span className="mt-2 block text-amber-700 dark:text-amber-300">
                    Hay {pendientes.length} historias sin clave léxica revisada:{" "}
                    {pendientes.join(", ")}.
                  </span>
                )}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Cancelar</AlertDialogCancel>
              <AlertDialogAction onClick={() => congelar.mutate()}>Congelar</AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </div>
      {congelar.error && <p className="text-sm text-destructive">{congelar.error.message}</p>}

      {detalle.estado === "congelada" && (
        <ul className="rounded-lg border p-3 font-mono text-xs text-muted-foreground">
          {Object.entries(hashes).map(([archivo, hash]) => (
            <li key={archivo}>
              {archivo}: {hash.slice(0, 16)}…
            </li>
          ))}
        </ul>
      )}

      <Tabs defaultValue="CIM">
        <TabsList className="flex-wrap">
          {CAPAS_REFERENCIA.map((capa) => (
            <TabsTrigger key={capa} value={capa}>
              {capa === "CODE" ? "Código" : capa}
            </TabsTrigger>
          ))}
          <TabsTrigger value="requisitos">Requisitos</TabsTrigger>
          <TabsTrigger value="sinonimos">Sinónimos</TabsTrigger>
        </TabsList>

        {CAPAS_REFERENCIA.map((capa) => (
          <TabsContent key={capa} value={capa} className="flex flex-col gap-4">
            {capa === "CIM" && cim && <ClavesHistorias caso={caso} version={version} cim={cim} />}
            <EditorCapa
              caso={caso}
              version={version}
              capa={capa as CapaReferencia}
              artefacto={detalle.capas[capa] as Record<string, unknown> | null}
              validacion={detalle.validacion[capa]}
            />
          </TabsContent>
        ))}

        <TabsContent value="requisitos">
          <pre className="max-h-128 overflow-auto rounded-lg border p-4 text-sm whitespace-pre-wrap">
            {detalle.requisitos ?? "Sin requisitos congelados."}
          </pre>
        </TabsContent>

        <TabsContent value="sinonimos">
          <TablaSinonimos
            caso={caso}
            version={version}
            sinonimos={detalle.sinonimos ?? {}}
            canonicos={detalle.canonicos ?? []}
          />
        </TabsContent>
      </Tabs>
    </div>
  );
}
