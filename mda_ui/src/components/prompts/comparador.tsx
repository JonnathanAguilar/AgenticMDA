"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { api, type VersionPrompt } from "@/lib/api";
import { PIEZAS, piezasCambiadas } from "@/lib/prompts";

import { DiffPrompts } from "./diff-prompts";

const ACTUAL = "actual";

/**
 * Diff de la pieza elegida entre dos versiones. Con un borrador abierto, el lado
 * derecho es por defecto la edición en curso, sin guardar.
 */
export function Comparador({
  agente,
  pieza,
  versiones,
  actual,
}: {
  agente: string;
  pieza: string;
  versiones: VersionPrompt[];
  actual?: Record<string, string>;
}) {
  const publicadas = versiones.filter((v) => v.estado === "publicada");
  const activa = publicadas.find((v) => v.activa)?.version;
  const [a, setA] = useState<string>("");
  const [b, setB] = useState<string>("");

  const elegidaA = a || String(activa ?? publicadas[1]?.version ?? "");
  const elegidaB = b || (actual ? ACTUAL : String(publicadas.find((v) => String(v.version) !== elegidaA)?.version ?? ""));

  // Las publicadas son inmutables: nunca se quedan obsoletas.
  const izquierda = useQuery({
    queryKey: ["prompt", agente, Number(elegidaA)],
    queryFn: () => api.prompt(agente, Number(elegidaA)),
    enabled: elegidaA !== "",
    staleTime: Infinity,
  });
  const derecha = useQuery({
    queryKey: ["prompt", agente, Number(elegidaB)],
    queryFn: () => api.prompt(agente, Number(elegidaB)),
    enabled: elegidaB !== "" && elegidaB !== ACTUAL,
    staleTime: Infinity,
  });

  const piezasA = izquierda.data?.piezas;
  const piezasB = elegidaB === ACTUAL ? actual : derecha.data?.piezas;
  const cambiadas = piezasCambiadas(piezasA, piezasB);
  const etiqueta = PIEZAS.find((p) => p.nombre === pieza)?.etiqueta ?? pieza;

  const opciones = (incluirActual: boolean) => (
    <>
      {incluirActual && actual && <option value={ACTUAL}>Edición actual</option>}
      {versiones
        .filter((v) => v.estado === "publicada" || !actual)
        .map((v) => (
          <option key={v.version} value={v.version}>
            v{v.version}
            {v.activa ? " (activa)" : v.estado === "borrador" ? " (borrador guardado)" : ""}
          </option>
        ))}
    </>
  );

  if (versiones.length < 2 && !actual) return null;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Comparar · {etiqueta}</CardTitle>
        <CardDescription>
          {piezasA && piezasB
            ? cambiadas.length
              ? `Piezas que difieren: ${cambiadas.map((n) => PIEZAS.find((p) => p.nombre === n)?.etiqueta).join(", ")}.`
              : "Las dos versiones son idénticas."
            : "Elige dos versiones."}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-4">
          <div className="flex items-center gap-2">
            <Label htmlFor={`diff-a-${agente}`}>Antes</Label>
            <select
              id={`diff-a-${agente}`}
              value={elegidaA}
              onChange={(e) => setA(e.target.value)}
              className="h-8 rounded-lg border bg-background px-2 text-sm"
            >
              {opciones(false)}
            </select>
          </div>
          <div className="flex items-center gap-2">
            <Label htmlFor={`diff-b-${agente}`}>Después</Label>
            <select
              id={`diff-b-${agente}`}
              value={elegidaB}
              onChange={(e) => setB(e.target.value)}
              className="h-8 rounded-lg border bg-background px-2 text-sm"
            >
              {opciones(true)}
            </select>
          </div>
        </div>
        {piezasA && piezasB && (
          <DiffPrompts antes={piezasA[pieza] ?? ""} despues={piezasB[pieza] ?? ""} />
        )}
      </CardContent>
    </Card>
  );
}
