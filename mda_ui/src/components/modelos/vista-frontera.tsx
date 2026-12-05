"use client";

import { Ban, Trash2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CATEGORIAS_EXCLUSION, type ExclusionAlcance } from "@/lib/alcance";

import { Seccion } from "./vista-cim";

/** Exclusiones acordadas en la inspección de requisitos. */
export function SeccionFrontera({
  exclusiones,
  descripcion,
  onQuitar,
  plegada = false,
}: {
  exclusiones: ExclusionAlcance[];
  descripcion: string;
  onQuitar?: (indice: number) => void;
  plegada?: boolean;
}) {
  return (
    <Seccion
      icono={<Ban className="size-4" />}
      titulo="Fuera de alcance"
      descripcion={descripcion}
      plegada={plegada}
      cantidad={exclusiones.length}
      editable={false}
    >
      {exclusiones.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          Todo lo que pidió el negocio está dentro del alcance del sistema.
        </p>
      ) : (
        <div className="grid gap-2 md:grid-cols-2">
          {exclusiones.map((exclusion, i) => (
            <TarjetaExclusion
              key={`${exclusion.identificador}-${i}`}
              exclusion={exclusion}
              onQuitar={onQuitar ? () => onQuitar(i) : undefined}
            />
          ))}
        </div>
      )}
    </Seccion>
  );
}

function TarjetaExclusion({ exclusion, onQuitar }: { exclusion: ExclusionAlcance; onQuitar?: () => void }) {
  const categoria = CATEGORIAS_EXCLUSION[exclusion.categoria];
  return (
    <div className="relative h-full rounded-lg border border-dashed bg-card p-3 pr-12">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="secondary" className="font-mono">
          {exclusion.identificador}
        </Badge>
        <Badge variant="outline" title={categoria?.ayuda}>
          {categoria?.etiqueta ?? exclusion.categoria}
        </Badge>
      </div>
      <p className="mt-2 text-sm italic">«{exclusion.cita}»</p>
      <p className="mt-1 text-sm">{exclusion.motivo}</p>
      {exclusion.alternativa && (
        <p className="mt-1 text-xs text-muted-foreground">
          <span className="font-medium">En su lugar:</span> {exclusion.alternativa}
        </p>
      )}
      {onQuitar && (
        <Button
          type="button"
          size="icon"
          variant="ghost"
          className="absolute top-2 right-2"
          onClick={onQuitar}
          aria-label={`Quitar ${exclusion.identificador}`}
        >
          <Trash2 className="size-4" />
        </Button>
      )}
    </div>
  );
}
