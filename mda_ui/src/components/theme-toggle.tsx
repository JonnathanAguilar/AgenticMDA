"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";

import { cn } from "@/lib/utils";
import { type Tema, useTheme } from "./theme-provider";

function suscribir() {
  return () => {};
}

export function ThemeToggle({ vertical = false }: { vertical?: boolean }) {
  const { tema, cambiarTema } = useTheme();
  const montado = useSyncExternalStore(
    suscribir,
    () => true,
    () => false,
  );

  const opciones: { valor: Tema; etiqueta: string; icono: typeof Sun }[] = [
    { valor: "light", etiqueta: "Claro", icono: Sun },
    { valor: "dark", etiqueta: "Oscuro", icono: Moon },
    { valor: "system", etiqueta: "Sistema", icono: Monitor },
  ];

  return (
    <div
      role="group"
      aria-label="Selector de tema"
      className={cn("flex items-center rounded-lg border border-border bg-muted/40 p-0.5", vertical && "flex-col")}
    >
      {opciones.map(({ valor, etiqueta, icono: Icono }) => {
        const activo = montado && tema === valor;
        return (
          <button
            key={valor}
            type="button"
            onClick={() => cambiarTema(valor)}
            title={`Tema: ${etiqueta}`}
            aria-pressed={activo}
            className={cn(
              "flex size-7 items-center justify-center rounded-md text-muted-foreground transition-all hover:text-foreground focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring",
              activo && "bg-background text-foreground shadow-xs",
            )}
          >
            <Icono className="size-3.5" />
            <span className="sr-only">{etiqueta}</span>
          </button>
        );
      })}
    </div>
  );
}
