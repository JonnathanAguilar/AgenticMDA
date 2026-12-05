"use client";

import { collapseAllNested, darkStyles, defaultStyles, JsonView } from "react-json-view-lite";
import "react-json-view-lite/dist/index.css";

import { resumirArtefacto, type ArtefactoJson } from "@/lib/artefactos";

/** Artefacto de modelo (CIM, PIM o PSM) como árbol plegable. */
export function VisorJson({ capa, datos }: { capa: string; datos: ArtefactoJson }) {
  const resumen = resumirArtefacto(capa, datos);
  return (
    <div className="flex flex-col gap-3">
      {resumen && <p className="text-sm text-muted-foreground">{resumen}</p>}
      <div className="overflow-x-auto rounded-lg border p-2 text-sm">
        <div className="dark:hidden">
          <JsonView data={datos} shouldExpandNode={collapseAllNested} style={defaultStyles} />
        </div>
        <div className="hidden dark:block">
          <JsonView data={datos} shouldExpandNode={collapseAllNested} style={darkStyles} />
        </div>
      </div>
    </div>
  );
}
