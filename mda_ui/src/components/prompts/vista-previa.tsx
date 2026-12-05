"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

const ESPERA_MS = 600;

/** Devuelve `valor` cuando lleva `ms` sin cambiar: evita una peticion por tecla. */
function useEstable<T>(valor: T, ms: number): T {
  const [estable, setEstable] = useState(valor);
  useEffect(() => {
    const temporizador = setTimeout(() => setEstable(valor), ms);
    return () => clearTimeout(temporizador);
  }, [valor, ms]);
  return estable;
}

/** Los casos con entradas congeladas (los del OE3, `benchmarks/referencias/<caso>/v3`). */
const CASOS_CON_ENTRADAS = [
  "simple_tienda_barrio",
  "tienda_mascotas",
  "facturacion_tienda",
  "kardex_llantas",
  "inventario_proveedores",
  "farmacia",
];
const CASO_POR_DEFECTO = "facturacion_tienda";

/** Prompt renderizado con la entrada real de un caso y su tamaño en tokens. */
export function VistaPrevia({
  agente,
  piezas,
  onErrores,
}: {
  agente: string;
  piezas: Record<string, string>;
  onErrores?: (errores: Record<string, string>) => void;
}) {
  // Los casos del corpus con sus entradas congeladas v3 (M6c), que salen de corridas reales.
  const corpus = useQuery({ queryKey: ["corpus"], queryFn: api.corpus, staleTime: 60_000 });
  const [caso, setCaso] = useState("");
  const [mostrar, setMostrar] = useState<"system" | "user">("user");

  const casos = (corpus.data ?? []).filter((c) => CASOS_CON_ENTRADAS.includes(c.nombre));
  const casoElegido = caso || (casos.some((c) => c.nombre === CASO_POR_DEFECTO) ? CASO_POR_DEFECTO : casos[0]?.nombre) || "";
  const version = "v3";
  const piezasEstables = useEstable(piezas, ESPERA_MS);

  const vista = useQuery({
    queryKey: ["vista-previa", agente, casoElegido, version, piezasEstables],
    queryFn: () =>
      api.vistaPrevia(agente, {
        piezas: piezasEstables,
        caso: casoElegido,
        version_referencia: version,
      }),
    enabled: casoElegido !== "",
    placeholderData: keepPreviousData,
  });

  useEffect(() => {
    if (vista.data) onErrores?.(vista.data.errores ?? {});
  }, [vista.data, onErrores]);

  const texto = mostrar === "system" ? vista.data?.system : vista.data?.user;
  const errores = Object.entries(vista.data?.errores ?? {});
  const total = (vista.data?.tokens_system ?? 0) + (vista.data?.tokens_user ?? 0);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Vista previa</CardTitle>
        <CardDescription>
          Lo que recibiría el modelo con la entrada del caso elegido. Los tokens son una estimación (
          {vista.data?.codificacion ?? "o200k_base"}): sirven para comparar versiones entre sí.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-4">
          <div className="flex items-center gap-2">
            <Label htmlFor={`caso-vista-${agente}`}>Caso</Label>
            <select
              id={`caso-vista-${agente}`}
              value={casoElegido}
              onChange={(e) => setCaso(e.target.value)}
              className="h-8 rounded-lg border bg-background px-2 text-sm"
            >
              {casos.map((c) => (
                <option key={c.nombre} value={c.nombre}>
                  {c.titulo}
                </option>
              ))}
            </select>
          </div>
          {vista.isFetching && <span className="text-xs text-muted-foreground">Actualizando…</span>}
        </div>

        {vista.error && <p className="text-sm text-destructive">{vista.error.message}</p>}
        {errores.length > 0 && (
          <ul className="flex flex-col gap-1 rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm">
            {errores.map(([nombre, mensaje]) => (
              <li key={nombre}>
                <span className="font-mono">{nombre}</span>: {mensaje}
              </li>
            ))}
          </ul>
        )}

        {vista.data && errores.length === 0 && (
          <>
            <dl className="grid grid-cols-3 gap-2 text-sm">
              {[
                ["Rol", vista.data.tokens_system],
                ["Petición", vista.data.tokens_user],
                ["Total", total],
              ].map(([etiqueta, valor]) => (
                <div key={etiqueta as string} className="rounded-lg border p-2">
                  <dt className="text-xs text-muted-foreground">{etiqueta}</dt>
                  <dd className="font-mono text-lg tabular-nums">
                    {(valor as number | null)?.toLocaleString("es") ?? "—"}
                  </dd>
                </div>
              ))}
            </dl>
            <div className="flex gap-1">
              {(["user", "system"] as const).map((opcion) => (
                <button
                  key={opcion}
                  type="button"
                  onClick={() => setMostrar(opcion)}
                  className={cn(
                    "rounded-md border px-2 py-1 text-xs",
                    mostrar === opcion ? "border-foreground bg-muted font-medium" : "text-muted-foreground",
                  )}
                >
                  {opcion === "user" ? "Petición" : "Rol"}
                </button>
              ))}
            </div>
            <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg border bg-muted/40 p-3 font-mono text-xs leading-relaxed">
              {texto}
            </pre>
          </>
        )}
      </CardContent>
    </Card>
  );
}
