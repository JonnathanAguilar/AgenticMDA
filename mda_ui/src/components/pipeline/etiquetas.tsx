import { Badge } from "@/components/ui/badge";
import { ESTADOS_EJECUCION, type Tono } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Clases por tono, compartidas por insignias, franjas y tablas. */
export const CLASES_TONO: Record<Tono, string> = {
  neutro: "bg-muted text-muted-foreground",
  activo: "bg-estado-activo/15 text-estado-activo-texto",
  exito: "bg-estado-exito/15 text-estado-exito-texto",
  aviso: "bg-estado-aviso/15 text-estado-aviso-texto",
  error: "bg-estado-error/15 text-estado-error-texto",
};

export function EstadoEjecucion({ estado }: { estado: string }) {
  const info = ESTADOS_EJECUCION[estado] ?? { etiqueta: estado, tono: "neutro" as Tono };
  return <Badge className={cn("border-transparent", CLASES_TONO[info.tono])}>{info.etiqueta}</Badge>;
}

export function Tonal({ tono, children }: { tono: Tono; children: React.ReactNode }) {
  return <Badge className={cn("border-transparent", CLASES_TONO[tono])}>{children}</Badge>;
}

export function tonoVeredicto(veredicto: string, nivel: number): Tono {
  if (veredicto === "evaluado") return nivel === 4 ? "exito" : "aviso";
  if (veredicto === "omitido" || veredicto === "entorno_no_disponible") return "neutro";
  return "error";
}

export function formatearFecha(iso: string | null | undefined): string {
  if (!iso) return "—";
  const fecha = new Date(iso);
  return Number.isNaN(fecha.getTime())
    ? iso
    : fecha.toLocaleString("es", { dateStyle: "short", timeStyle: "medium" });
}
