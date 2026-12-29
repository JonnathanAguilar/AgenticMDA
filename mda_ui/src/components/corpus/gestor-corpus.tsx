"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api } from "@/lib/api";

import { EditorCaso } from "./editor-caso";
import { ListaCasos } from "./lista-casos";
import { NuevoCaso } from "./nuevo-caso";

/** `null` es el formulario de alta; un nombre, el editor de ese caso. */
export function GestorCorpus() {
  const corpus = useQuery({ queryKey: ["corpus"], queryFn: api.corpus });
  const [elegido, setElegido] = useState<string | null | undefined>(undefined);

  const casos = corpus.data ?? [];
  // Sin elección explícita se abre el primer caso; con el corpus vacío, el alta.
  const seleccionado = elegido === undefined ? (casos[0]?.nombre ?? null) : elegido;

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-xl font-semibold">Corpus</h1>
        <p className="text-sm text-muted-foreground">
          Casos de estudio guardados en MongoDB Atlas. Editar un caso crea una versión nueva; las
          anteriores no cambian, de modo que los experimentos siguen siendo reproducibles.
        </p>
      </div>
      {corpus.error && (
        <p className="text-sm text-destructive">No se pudo cargar el corpus: {corpus.error.message}</p>
      )}
      {corpus.data && (
        <div className="grid gap-6 md:grid-cols-[16rem_1fr]">
          <ListaCasos
            casos={casos}
            seleccionado={seleccionado}
            onSeleccionar={setElegido}
            onNuevo={() => setElegido(null)}
          />
          {seleccionado === null ? (
            <NuevoCaso onCreado={setElegido} />
          ) : (
            <EditorCaso
              key={seleccionado}
              nombre={seleccionado}
              onEliminado={() => setElegido(undefined)}
            />
          )}
        </div>
      )}
    </div>
  );
}
