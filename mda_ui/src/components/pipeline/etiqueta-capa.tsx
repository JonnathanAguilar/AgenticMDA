import { Signpost } from "lucide-react";

import { Label } from "@/components/ui/label";
import { esDecision, estiloCapa, PRESENTACION_CAPAS } from "@/lib/capas";
import { CAPAS, type Capa } from "@/lib/eventos";

/** Nombre corto de una capa con su marca de color, para rotular un control. */
export function EtiquetaCapa({ capa, htmlFor }: { capa: string; htmlFor?: string }) {
  if (!(CAPAS as readonly string[]).includes(capa)) {
    return (
      <Label htmlFor={htmlFor} className="text-xs">
        {capa}
      </Label>
    );
  }
  const c = capa as Capa;
  return (
    <Label htmlFor={htmlFor} className="flex items-center gap-1.5 text-xs" style={estiloCapa(c)}>
      {esDecision(c) ? (
        <Signpost className="size-3 text-decision" aria-hidden />
      ) : (
        <span className="size-2 rounded-full bg-(--capa)" aria-hidden />
      )}
      {PRESENTACION_CAPAS[c].corto}
    </Label>
  );
}
