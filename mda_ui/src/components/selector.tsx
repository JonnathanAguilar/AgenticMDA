"use client";

import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";

export interface OpcionSelector {
  valor: string;
  etiqueta: React.ReactNode;
  deshabilitada?: boolean;
}

// Base UI reserva `null` para «sin elección»; la cadena vacía es una opción más.
const VACIO = "__vacio__";

/** Lista desplegable con la forma de un `<select>`; el valor "" es el de por defecto. */
export function Selector({
  id,
  valor,
  opciones,
  onCambio,
  etiqueta,
  destacado = false,
  className,
}: {
  id?: string;
  valor: string;
  opciones: OpcionSelector[];
  onCambio: (valor: string) => void;
  /** Nombre accesible cuando no hay un `<label htmlFor>`. */
  etiqueta?: string;
  /** Resalta el borde: la opción elegida no es la de por defecto. */
  destacado?: boolean;
  className?: string;
}) {
  const codificar = (v: string) => (v === "" ? VACIO : v);
  return (
    <Select
      value={codificar(valor)}
      onValueChange={(v) => onCambio(v === VACIO || v == null ? "" : String(v))}
      items={opciones.map((o) => ({ value: codificar(o.valor), label: o.etiqueta }))}
    >
      <SelectTrigger id={id} aria-label={etiqueta} className={cn("w-full", destacado && "border-primary", className)}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent alignItemWithTrigger={false} className="w-auto min-w-(--anchor-width)">
        {opciones.map((o) => (
          <SelectItem key={o.valor} value={codificar(o.valor)} disabled={o.deshabilitada}>
            {o.etiqueta}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
