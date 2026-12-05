"use client";

import { Download } from "lucide-react";

import { buttonVariants } from "@/components/ui/button";
import { API_URL } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Descargas del modelo: XMI, metamodelo Ecore y diagrama Mermaid. */
export function DescargasModelo({ runId, capa }: { runId: string; capa: "PIM" | "PSM" }) {
  const base = `${API_URL}/runs/${encodeURIComponent(runId)}/artifacts/${capa}`;
  const enlaces: [string, string, string][] = [
    [`${base}/xmi`, `${capa.toLowerCase()}.xmi`, "Modelo en XMI"],
    [`${API_URL}/metamodelos/${capa.toLowerCase()}.ecore`, `${capa.toLowerCase()}.ecore`, "Metamodelo Ecore (EMOF)"],
    ...(capa === "PSM"
      ? ([[`${API_URL}/metamodelos/pim.ecore`, "pim.ecore", "Metamodelo del PIM, que el del PSM usa"]] as [
          string,
          string,
          string,
        ][])
      : []),
    [`${base}/mmd`, `${capa.toLowerCase()}.mmd`, "Diagrama UML en Mermaid"],
  ];
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      <span>Descargar:</span>
      {enlaces.map(([href, nombre, titulo]) => (
        <a
          key={nombre}
          href={href}
          download={nombre}
          title={titulo}
          className={cn(buttonVariants({ variant: "outline", size: "xs" }), "font-mono")}
        >
          <Download aria-hidden /> {nombre}
        </a>
      ))}
    </div>
  );
}
