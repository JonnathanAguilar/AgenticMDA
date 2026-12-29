/** Extensiones de CodeMirror con los colores del tema y las variables Jinja resaltadas. */

import { EditorState, type Extension } from "@codemirror/state";
import {
  Decoration,
  type DecorationSet,
  EditorView,
  MatchDecorator,
  ViewPlugin,
  type ViewUpdate,
} from "@codemirror/view";

const decoradorVariables = new MatchDecorator({
  regexp: /\{\{[^}]*\}\}/g,
  decoration: Decoration.mark({ class: "cm-variable-jinja" }),
});

export const resaltarVariables = ViewPlugin.fromClass(
  class {
    decorations: DecorationSet;

    constructor(vista: EditorView) {
      this.decorations = decoradorVariables.createDeco(vista);
    }

    update(cambio: ViewUpdate) {
      this.decorations = decoradorVariables.updateDeco(cambio, this.decorations);
    }
  },
  { decorations: (plugin) => plugin.decorations },
);

export const temaPrompts = EditorView.theme({
  "&": {
    fontSize: "13px",
    backgroundColor: "transparent",
    color: "var(--foreground)",
  },
  ".cm-scroller": { fontFamily: "var(--font-mono), ui-monospace, monospace", lineHeight: "1.55" },
  ".cm-content": { caretColor: "var(--foreground)", paddingBlock: "8px" },
  ".cm-cursor": { borderLeftColor: "var(--foreground)" },
  ".cm-gutters": {
    backgroundColor: "transparent",
    color: "var(--muted-foreground)",
    border: "none",
  },
  ".cm-activeLine, .cm-activeLineGutter": {
    backgroundColor: "color-mix(in oklab, var(--muted) 70%, transparent)",
  },
  "&.cm-focused": { outline: "none" },
  "&.cm-focused .cm-selectionBackground, .cm-selectionBackground, ::selection": {
    backgroundColor: "color-mix(in oklab, var(--foreground) 18%, transparent) !important",
  },
  ".cm-variable-jinja": {
    color: "light-dark(oklch(0.48 0.2 285), oklch(0.8 0.13 285))",
    backgroundColor: "light-dark(oklch(0.48 0.2 285 / 0.1), oklch(0.8 0.13 285 / 0.14))",
    borderRadius: "3px",
    fontWeight: "600",
  },
  // Diff (@codemirror/merge): verde lo añadido, rojo lo quitado, en ambos temas.
  ".cm-changedLine": { backgroundColor: "light-dark(oklch(0.95 0.05 150), oklch(0.3 0.06 150 / 0.5))" },
  ".cm-deletedChunk": { backgroundColor: "light-dark(oklch(0.95 0.04 25), oklch(0.3 0.07 25 / 0.5))" },
  ".cm-changedText": {
    background: "light-dark(oklch(0.85 0.12 150), oklch(0.45 0.1 150)) !important",
  },
  ".cm-collapsedLines": {
    background: "var(--muted)",
    color: "var(--muted-foreground)",
    borderBlock: "1px solid var(--border)",
    fontSize: "12px",
  },
  ".cm-deletedChunk .cm-deletedText, .cm-deletedText": {
    background: "light-dark(oklch(0.85 0.1 25), oklch(0.45 0.12 25)) !important",
  },
});

/** La interfaz es en castellano: también las frases de CodeMirror (diff, revertir). */
const frases = EditorState.phrases.of({
  "$ unchanged lines": "$ líneas sin cambios",
  Accept: "Aceptar",
  Reject: "Rechazar",
  "Revert this chunk": "Revertir este bloque",
});

export const extensionesBase: Extension[] = [
  EditorView.lineWrapping,
  resaltarVariables,
  temaPrompts,
  frases,
];
