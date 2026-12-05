"use client";

import { defaultKeymap, history, historyKeymap } from "@codemirror/commands";
import { EditorState } from "@codemirror/state";
import {
  drawSelection,
  EditorView,
  highlightActiveLine,
  highlightActiveLineGutter,
  keymap,
  lineNumbers,
} from "@codemirror/view";
import { useEffect, useRef } from "react";

import { cn } from "@/lib/utils";

import { extensionesBase } from "./codemirror";

/** Editor de una pieza de prompt (CodeMirror 6); solo reemplaza el documento si cambia desde fuera. */
export function EditorCodigo({
  valor,
  onCambio,
  soloLectura = false,
  invalido = false,
  className,
  etiqueta,
}: {
  valor: string;
  onCambio?: (texto: string) => void;
  soloLectura?: boolean;
  invalido?: boolean;
  className?: string;
  etiqueta?: string;
}) {
  const contenedor = useRef<HTMLDivElement>(null);
  const vista = useRef<EditorView | null>(null);
  const alCambiar = useRef(onCambio);

  useEffect(() => {
    alCambiar.current = onCambio;
  }, [onCambio]);

  useEffect(() => {
    if (!contenedor.current) return;
    const editor = new EditorView({
      parent: contenedor.current,
      state: EditorState.create({
        doc: valor,
        extensions: [
          lineNumbers(),
          highlightActiveLineGutter(),
          highlightActiveLine(),
          drawSelection(),
          history(),
          keymap.of([...defaultKeymap, ...historyKeymap]),
          EditorState.readOnly.of(soloLectura),
          EditorView.editable.of(!soloLectura),
          EditorView.contentAttributes.of(etiqueta ? { "aria-label": etiqueta } : {}),
          EditorView.updateListener.of((cambio) => {
            if (cambio.docChanged) alCambiar.current?.(cambio.state.doc.toString());
          }),
          ...extensionesBase,
        ],
      }),
    });
    vista.current = editor;
    return () => {
      editor.destroy();
      vista.current = null;
    };
    // El editor se crea una vez; `valor` se sincroniza en el efecto siguiente.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [soloLectura, etiqueta]);

  useEffect(() => {
    const editor = vista.current;
    if (!editor) return;
    const actual = editor.state.doc.toString();
    if (actual !== valor) {
      editor.dispatch({ changes: { from: 0, to: actual.length, insert: valor } });
    }
  }, [valor]);

  return (
    <div
      ref={contenedor}
      aria-invalid={invalido || undefined}
      className={cn(
        "overflow-auto rounded-lg border bg-background focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/50",
        invalido && "border-destructive",
        soloLectura && "bg-muted/40",
        className,
      )}
    />
  );
}
