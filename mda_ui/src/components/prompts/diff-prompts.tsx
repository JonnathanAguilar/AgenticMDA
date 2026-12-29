"use client";

import { MergeView } from "@codemirror/merge";
import { EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { useEffect, useRef } from "react";

import { extensionesBase } from "./codemirror";

/**
 * Diff lado a lado de una pieza entre dos versiones, en solo lectura. Las regiones
 * sin cambios se pliegan para que lo que cambió se vea sin desplazarse.
 */
export function DiffPrompts({ antes, despues }: { antes: string; despues: string }) {
  const contenedor = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!contenedor.current) return;
    const extensiones = [
      ...extensionesBase,
      EditorState.readOnly.of(true),
      EditorView.editable.of(false),
    ];
    const vista = new MergeView({
      a: { doc: antes, extensions: extensiones },
      b: { doc: despues, extensions: extensiones },
      parent: contenedor.current,
      collapseUnchanged: { margin: 2, minSize: 4 },
      highlightChanges: true,
      gutter: true,
    });
    return () => vista.destroy();
  }, [antes, despues]);

  return <div ref={contenedor} className="overflow-auto rounded-lg border bg-background" />;
}
