"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import { anotarHistoria, historiasSinClave, type Historia, type Termino } from "@/lib/referencias";

/** Clave léxica (actor, término) de cada historia, corregible a mano. */
export function ClavesHistorias({
  caso,
  version,
  cim,
}: {
  caso: string;
  version: string;
  cim: Record<string, unknown>;
}) {
  const cliente = useQueryClient();
  const historias = (cim.historias_usuario ?? []) as Historia[];
  const glosario = (cim.glosario ?? []) as Termino[];
  const sinClave = historiasSinClave(cim);

  const anotar = useMutation({
    mutationFn: ({ identificador, clave }: { identificador: string; clave: string }) =>
      api.guardarCapaReferencia(caso, version, "CIM", anotarHistoria(cim, identificador, clave)),
    onSuccess: (detalle) => {
      cliente.setQueryData(["referencia", caso, version], detalle);
    },
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Claves de las historias</CardTitle>
        <CardDescription>
          El término del glosario sobre el que trata cada historia. Con él se emparejan las
          historias que generen los modelos, sin similitud semántica.
          {sinClave.length > 0 && (
            <span className="mt-1 block text-amber-700 dark:text-amber-300">
              Sin revisar: {sinClave.join(", ")}
            </span>
          )}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="flex flex-col divide-y">
          {historias.map((historia) => (
            <li key={historia.identificador} className="flex flex-wrap items-center gap-3 py-2">
              <span className="font-mono text-xs">{historia.identificador}</span>
              <span className="min-w-64 flex-1 text-sm">{historia.necesidad}</span>
              <select
                value={historia._clave_objeto ?? ""}
                onChange={(e) =>
                  anotar.mutate({
                    identificador: historia.identificador,
                    clave: e.target.value,
                  })
                }
                disabled={anotar.isPending}
                className="h-8 rounded-lg border bg-background px-2 font-mono text-xs"
              >
                <option value="">— sin objeto —</option>
                {glosario.map((termino) => (
                  <option key={termino.identificador} value={termino.identificador}>
                    {termino.identificador}
                  </option>
                ))}
              </select>
            </li>
          ))}
        </ul>
        {anotar.error && <p className="mt-3 text-sm text-destructive">{anotar.error.message}</p>}
      </CardContent>
    </Card>
  );
}
