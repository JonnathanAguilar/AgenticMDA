import {
  Ban,
  CircleCheck,
  CircleDashed,
  CircleX,
  Copy,
  LoaderCircle,
  RotateCcw,
  UserRoundCheck,
} from "lucide-react";

import type { Tono } from "@/lib/api";
import type { EstadoCapa as Estado, InfoCapa } from "@/lib/eventos";
import { cn } from "@/lib/utils";

export const PRESENTACION_ESTADO: Record<Estado, { etiqueta: string; tono: Tono; icono: React.ElementType }> = {
  pendiente: { etiqueta: "pendiente", tono: "neutro", icono: CircleDashed },
  generando: { etiqueta: "generando", tono: "activo", icono: LoaderCircle },
  validando: { etiqueta: "validando", tono: "activo", icono: LoaderCircle },
  rechazada: { etiqueta: "rechazada · reparando", tono: "aviso", icono: RotateCcw },
  aprobada: { etiqueta: "aprobada", tono: "exito", icono: CircleCheck },
  en_revision: { etiqueta: "esperando tu revisión", tono: "aviso", icono: UserRoundCheck },
  abortada: { etiqueta: "abortada", tono: "error", icono: CircleX },
  cancelada: { etiqueta: "cancelada", tono: "neutro", icono: Ban },
  heredada: { etiqueta: "heredada de otra ejecución", tono: "exito", icono: Copy },
};

export const TEXTO_TONO: Record<Tono, string> = {
  neutro: "text-muted-foreground",
  activo: "text-estado-activo-texto",
  exito: "text-estado-exito-texto",
  aviso: "text-estado-aviso-texto",
  error: "text-estado-error-texto",
};

/** Color de trazo por tono, para SVG (aristas del grafo). */
export const TRAZO_TONO: Record<Tono, string> = {
  neutro: "var(--muted-foreground)",
  activo: "var(--estado-activo)",
  exito: "var(--estado-exito)",
  aviso: "var(--estado-aviso)",
  error: "var(--estado-error)",
};

export function estaTrabajando(info: InfoCapa): boolean {
  return info.estado === "generando" || info.estado === "validando";
}

/** Icono y texto del estado: nunca solo el color. */
export function EstadoCapa({ info, className }: { info: InfoCapa; className?: string }) {
  const { etiqueta, tono, icono: Icono } = PRESENTACION_ESTADO[info.estado];
  return (
    <span className={cn("flex items-center gap-1 text-xs", TEXTO_TONO[tono], className)}>
      <Icono className={cn("size-3.5 shrink-0", estaTrabajando(info) && "motion-safe:animate-spin")} aria-hidden />
      {etiqueta}
    </span>
  );
}

/** «intento 2 · 12.345 tokens», o nada si la capa no ha empezado. */
export function MetricasCapa({ info, className }: { info: InfoCapa; className?: string }) {
  if (info.intentos === 0) return null;
  return (
    <span className={cn("text-xs tabular-nums text-muted-foreground", className)}>
      intento {info.intentos}
      {info.tokens > 0 && ` · ${info.tokens.toLocaleString("es")} tokens`}
    </span>
  );
}
