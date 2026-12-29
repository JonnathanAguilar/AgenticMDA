"use client";

import { ScrollText, Waypoints } from "lucide-react";

import { estiloCapa, PRESENTACION_CAPAS } from "@/lib/capas";
import { CAPAS, type Capa, type InfoCapa } from "@/lib/eventos";
import { cn } from "@/lib/utils";
import type { Vista } from "@/lib/vista-ejecucion";

import { EstadoCapa } from "./estado-capa";

/** Navegación de una ejecución: grafo, bitácora y trazabilidad (fila de capas en el móvil). */
export function NavegacionEjecucion({
  grafo,
  capas,
  vista,
  eventos,
  onElegir,
}: {
  grafo: React.ReactNode;
  capas: Record<Capa, InfoCapa>;
  vista: Vista;
  eventos: number;
  onElegir: (vista: Vista) => void;
}) {
  return (
    <nav aria-label="Vistas de la ejecución" className="flex flex-col gap-2">
      <div className="hidden sm:block">{grafo}</div>
      <ul aria-label="Capas del pipeline" className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1 sm:hidden">
        {CAPAS.map((capa) => (
          <li key={capa} style={estiloCapa(capa)} className="shrink-0">
            <button
              type="button"
              aria-current={vista === capa ? "true" : undefined}
              onClick={() => onElegir(capa)}
              className={cn(
                "flex flex-col items-start gap-0.5 rounded-lg border border-t-2 border-t-(--capa) bg-card px-2.5 py-1.5 text-left",
                vista === capa && "ring-2 ring-foreground/40",
              )}
            >
              <span className="text-xs font-semibold">{PRESENTACION_CAPAS[capa].corto}</span>
              <EstadoCapa info={capas[capa]} className="text-[11px]" />
            </button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-2">
        <BotonVista
          icono={ScrollText}
          activo={vista === "bitacora"}
          onClick={() => onElegir("bitacora")}
          detalle={`${eventos} ${eventos === 1 ? "evento" : "eventos"}`}
        >
          Bitácora
        </BotonVista>
        <BotonVista
          icono={Waypoints}
          activo={vista === "trazabilidad"}
          onClick={() => onElegir("trazabilidad")}
          detalle="del requisito a la sonda"
        >
          Trazabilidad
        </BotonVista>
      </div>
    </nav>
  );
}

function BotonVista({
  icono: Icono,
  activo,
  onClick,
  detalle,
  children,
}: {
  icono: React.ElementType;
  activo: boolean;
  onClick: () => void;
  detalle: string;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-current={activo ? "true" : undefined}
      onClick={onClick}
      className={cn(
        "flex items-center gap-2 rounded-lg border bg-card px-3 py-1.5 text-sm transition-colors hover:bg-muted/50",
        activo && "bg-muted/60 outline-2 outline-offset-2 outline-foreground/50",
      )}
    >
      <Icono className="size-4 text-muted-foreground" aria-hidden />
      <span className="font-medium">{children}</span>
      <span className="text-xs text-muted-foreground">{detalle}</span>
    </button>
  );
}
