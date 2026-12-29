"use client";

import { Check, Copy, FileText, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Button, buttonVariants } from "@/components/ui/button";

/**
 * El texto del negocio con que se lanzó la ejecución (`nl_requirements`), tal como llegó al
 * pipeline: para leerlo, copiarlo o volver a lanzar con él desde «Nueva ejecución».
 */
export function TextoNegocio({ runId, texto }: { runId: string; texto: string | undefined }) {
  const [copiado, setCopiado] = useState(false);
  if (!texto?.trim()) return null;
  const palabras = texto.trim().split(/\s+/).length;

  return (
    <details className="group rounded-lg border">
      <summary className="flex cursor-pointer flex-wrap items-center gap-2 px-3 py-2 text-sm hover:bg-muted/50">
        <FileText className="size-4 text-muted-foreground" aria-hidden />
        <span className="font-medium">Texto del negocio</span>
        <span className="text-xs text-muted-foreground">{palabras} palabras · lo que escribió el usuario</span>
      </summary>
      <div className="flex flex-col gap-2 border-t p-3">
        <pre className="max-h-80 overflow-auto rounded-md bg-muted/40 p-3 text-xs whitespace-pre-wrap">{texto}</pre>
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => {
              void navigator.clipboard?.writeText(texto).then(() => {
                setCopiado(true);
                setTimeout(() => setCopiado(false), 1500);
              });
            }}
          >
            {copiado ? <Check className="size-4" /> : <Copy className="size-4" />}
            {copiado ? "Copiado" : "Copiar"}
          </Button>
          <Link href={`/?desde=${encodeURIComponent(runId)}`} className={buttonVariants({ size: "sm", variant: "ghost" })}>
            <RotateCcw className="size-4" /> Lanzar de nuevo con este texto
          </Link>
        </div>
      </div>
    </details>
  );
}
