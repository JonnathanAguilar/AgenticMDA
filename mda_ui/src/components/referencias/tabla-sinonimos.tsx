"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { Tonal } from "@/components/pipeline/etiquetas";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import {
  analizarImportacionSinonimos,
  type EstadoAlias,
  type ModoImportacion,
  type Tono,
} from "@/lib/referencias";

type Fila = { alias: string; canonico: string };

const EJEMPLO = `{
  "invoice": ["comprobante", "boleta"],
  "customer": ["cliente_final"]
}`;

const TONO_ALIAS: Record<EstadoAlias, { etiqueta: string; tono: Tono }> = {
  nuevo: { etiqueta: "Nuevo", tono: "exito" },
  cambia: { etiqueta: "Cambia", tono: "aviso" },
  igual: { etiqueta: "Ya estaba", tono: "neutro" },
  invalido: { etiqueta: "Descartado", tono: "error" },
};

/** Sinónimos explícitos del caso: alias → identificador canónico de la referencia. */
export function TablaSinonimos({
  caso,
  version,
  sinonimos,
  canonicos,
}: {
  caso: string;
  version: string;
  sinonimos: Record<string, string>;
  canonicos: string[];
}) {
  const cliente = useQueryClient();
  const [filas, setFilas] = useState<Fila[]>(() =>
    Object.entries(sinonimos).map(([alias, canonico]) => ({ alias, canonico })),
  );
  const [texto, setTexto] = useState("");
  const [modo, setModo] = useState<ModoImportacion>("combinar");

  const conocidos = useMemo(() => new Set(canonicos), [canonicos]);

  const tabla = useMemo(
    () =>
      Object.fromEntries(
        filas.filter((f) => f.alias.trim() && f.canonico.trim()).map((f) => [f.alias, f.canonico]),
      ),
    [filas],
  );

  const lectura = useMemo(
    () =>
      texto.trim()
        ? analizarImportacionSinonimos(texto, { existentes: tabla, canonicos, modo })
        : null,
    [texto, tabla, canonicos, modo],
  );

  const guardar = useMutation({
    mutationFn: () => api.guardarSinonimos(caso, version, tabla),
    onSuccess: (detalle) => {
      cliente.setQueryData(["referencia", caso, version], detalle);
      setFilas(
        Object.entries(detalle.sinonimos ?? {}).map(([alias, canonico]) => ({ alias, canonico })),
      );
    },
  });

  const cambiar = (indice: number, campo: keyof Fila, valor: string) =>
    setFilas(filas.map((f, i) => (i === indice ? { ...f, [campo]: valor } : f)));

  const aplicar = () => {
    if (!lectura?.valido) return;
    setFilas(Object.entries(lectura.resultado).map(([alias, canonico]) => ({ alias, canonico })));
    setTexto("");
  };

  const leerArchivo = async (archivo: File | undefined) => {
    if (archivo) setTexto(await archivo.text());
  };

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Importar sinónimos</CardTitle>
          <CardDescription>
            Un objeto JSON con el <strong>canónico como clave</strong> y sus alias como lista. Los
            alias se normalizan igual que en el emparejamiento (sin tildes, en minúsculas). Nada se
            aplica hasta revisar el resumen.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <textarea
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
            placeholder={EJEMPLO}
            spellCheck={false}
            rows={8}
            aria-label="JSON de sinónimos"
            className="w-full rounded-lg border bg-background p-3 font-mono text-xs"
          />
          <div className="flex flex-wrap items-center gap-3">
            <input
              type="file"
              accept="application/json,.json"
              aria-label="Archivo JSON de sinónimos"
              onChange={(e) => void leerArchivo(e.target.files?.[0])}
              className="text-xs file:mr-3 file:rounded-md file:border file:bg-muted file:px-2 file:py-1 file:text-xs"
            />
            <label className="flex items-center gap-2 text-xs text-muted-foreground">
              <input
                type="checkbox"
                checked={modo === "reemplazar"}
                onChange={(e) => setModo(e.target.checked ? "reemplazar" : "combinar")}
              />
              Reemplazar la tabla en vez de combinar
            </label>
            <Button size="sm" onClick={aplicar} disabled={!lectura?.valido}>
              Aplicar a la tabla
            </Button>
          </div>

          {lectura && !lectura.valido && (
            <p className="text-sm text-destructive">{lectura.error}</p>
          )}

          {lectura?.valido && (
            <div className="flex flex-col gap-2 rounded-lg border p-3">
              <p className="text-sm">
                {lectura.cuenta.nuevo} nuevos · {lectura.cuenta.cambia} cambian ·{" "}
                {lectura.cuenta.igual} ya estaban · {lectura.cuenta.invalido} descartados. La tabla
                quedaría con <strong>{Object.keys(lectura.resultado).length}</strong> alias
                {lectura.bajas.length > 0 && (
                  <>
                    {" "}
                    y perdería {lectura.bajas.length}:{" "}
                    <span className="font-mono text-xs">{lectura.bajas.join(", ")}</span>
                  </>
                )}
                .
              </p>
              <ul className="max-h-80 overflow-auto text-xs">
                {lectura.entradas.map((entrada, indice) => (
                  <li
                    key={`${entrada.alias}-${indice}`}
                    className="flex flex-wrap items-center gap-2 border-t py-1 first:border-t-0"
                  >
                    <Tonal tono={TONO_ALIAS[entrada.estado].tono}>
                      {TONO_ALIAS[entrada.estado].etiqueta}
                    </Tonal>
                    <span className="font-mono">
                      {entrada.alias} → {entrada.canonico}
                    </span>
                    {entrada.anterior && (
                      <span className="text-muted-foreground">(antes {entrada.anterior})</span>
                    )}
                    {entrada.motivo && (
                      <span className="text-destructive">{entrada.motivo}</span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Sinónimos del caso</CardTitle>
          <CardDescription>
            Solo lo que declares aquí se empareja: no hay parecido ni distancia de edición. El
            canónico debe existir en la referencia.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {filas.map((fila, indice) => {
            const ajeno =
              fila.canonico.trim() !== "" && conocidos.size > 0 && !conocidos.has(fila.canonico);
            return (
              <div key={indice} className="flex flex-wrap items-center gap-2">
                <Input
                  value={fila.alias}
                  onChange={(e) => cambiar(indice, "alias", e.target.value)}
                  placeholder="alias"
                  className="w-56 font-mono text-xs"
                />
                <span className="text-muted-foreground">→</span>
                <Input
                  value={fila.canonico}
                  onChange={(e) => cambiar(indice, "canonico", e.target.value)}
                  placeholder="canónico"
                  aria-invalid={ajeno}
                  className="w-56 font-mono text-xs"
                />
                {ajeno && (
                  <span className="text-xs text-destructive">No existe en la referencia</span>
                )}
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setFilas(filas.filter((_, i) => i !== indice))}
                >
                  Quitar
                </Button>
              </div>
            );
          })}
          <div className="flex flex-wrap items-center gap-3">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setFilas([...filas, { alias: "", canonico: "" }])}
            >
              + Añadir alias
            </Button>
            <Button size="sm" onClick={() => guardar.mutate()} disabled={guardar.isPending}>
              {guardar.isPending ? "Guardando…" : "Guardar sinónimos"}
            </Button>
            {guardar.error && <p className="text-sm text-destructive">{guardar.error.message}</p>}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
