"use client";

import { useQuery } from "@tanstack/react-query";
import {
  BookText,
  ChartColumn,
  FlaskConical,
  History,
  Menu,
  MessageSquareCode,
  PanelLeftClose,
  PanelLeftOpen,
  Play,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { ThemeToggle } from "@/components/theme-toggle";
import { api } from "@/lib/api";
import { hayEnCurso } from "@/lib/historial";
import { usePreferencia } from "@/lib/preferencias";
import { cn } from "@/lib/utils";

interface Enlace {
  href: string;
  etiqueta: string;
  icono: React.ElementType;
  /** Rutas que también lo activan (el historial, al abrir una ejecución). */
  incluye?: string;
}

/** Páginas de operación y de laboratorio. */
const GRUPOS: { titulo: string; enlaces: Enlace[] }[] = [
  {
    titulo: "Ejecutar",
    enlaces: [
      { href: "/", etiqueta: "Nueva ejecución", icono: Play },
      { href: "/runs", etiqueta: "Historial", icono: History, incluye: "/runs/" },
    ],
  },
  {
    titulo: "Laboratorio",
    enlaces: [
      { href: "/corpus", etiqueta: "Corpus", icono: BookText },
      { href: "/prompts", etiqueta: "Prompts", icono: MessageSquareCode },
      { href: "/resultados", etiqueta: "Resultados", icono: ChartColumn },
    ],
  },
];

function estaActivo(enlace: Enlace, ruta: string): boolean {
  if (enlace.href === "/") return ruta === "/";
  return ruta === enlace.href || Boolean(enlace.incluye && ruta.startsWith(enlace.incluye));
}

/** Navegación: barra lateral plegable o barra superior en pantallas estrechas. */
export function Navegacion() {
  const ruta = usePathname();
  const [plegada, setPlegada] = usePreferencia("mda-nav-plegada");
  // El menú móvil recuerda en qué ruta se abrió: al navegar a otra, queda cerrado.
  const [abiertoEn, setAbiertoEn] = useState<string | null>(null);
  const abierto = abiertoEn === ruta;

  const enlaces = <Enlaces ruta={ruta} />;
  return (
    <>
      <aside
        className={cn(
          "sticky top-0 hidden h-screen shrink-0 flex-col border-r bg-sidebar transition-[width] md:flex",
          plegada ? "w-14" : "w-60",
        )}
      >
        <div className={cn("flex items-center", plegada ? "flex-col gap-1 pt-3 pb-1" : "justify-between pr-2")}>
          <Marca compacta={plegada} />
          <button
            type="button"
            onClick={() => setPlegada(!plegada)}
            aria-label={plegada ? "Mostrar la barra lateral" : "Ocultar la barra lateral"}
            title={plegada ? "Mostrar la barra lateral" : "Ocultar la barra lateral"}
            className="flex size-8 items-center justify-center rounded-md text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground"
          >
            {plegada ? <PanelLeftOpen className="size-4" /> : <PanelLeftClose className="size-4" />}
          </button>
        </div>
        <nav aria-label="Principal" className={cn("flex-1 overflow-y-auto py-2", plegada ? "px-2" : "px-3")}>
          <Enlaces ruta={ruta} compacta={plegada} />
        </nav>
        <Pie compacto={plegada} />
      </aside>

      <header className="sticky top-0 z-30 border-b bg-background/95 backdrop-blur md:hidden">
        <div className="flex items-center justify-between px-2">
          <Marca />
          <button
            type="button"
            aria-expanded={abierto}
            aria-controls="menu-movil"
            aria-label={abierto ? "Cerrar el menú" : "Abrir el menú"}
            onClick={() => setAbiertoEn(abierto ? null : ruta)}
            className="flex size-9 items-center justify-center rounded-md hover:bg-muted"
          >
            {abierto ? <X className="size-5" /> : <Menu className="size-5" />}
          </button>
        </div>
        {abierto && (
          <nav id="menu-movil" aria-label="Principal" className="border-t px-3 py-2">
            {enlaces}
            <Pie />
          </nav>
        )}
      </header>
    </>
  );
}

function Marca({ compacta = false }: { compacta?: boolean }) {
  return (
    <Link
      href="/"
      title={compacta ? "Agentic MDA" : undefined}
      className={cn("flex items-center gap-2 font-semibold tracking-tight", compacta ? "p-1" : "px-4 py-4")}
    >
      <span className="flex size-7 items-center justify-center rounded-md bg-foreground text-background">
        <FlaskConical className="size-4" aria-hidden />
      </span>
      <span className={compacta ? "sr-only" : undefined}>Agentic MDA</span>
    </Link>
  );
}

function Enlaces({ ruta, compacta = false }: { ruta: string; compacta?: boolean }) {
  const ejecuciones = useQuery({
    queryKey: ["ejecuciones", 50],
    queryFn: () => api.listarEjecuciones(50),
    // Comparte la consulta con el historial; sin nada en marcha, basta con mirar de vez en cuando.
    refetchInterval: (q) => (hayEnCurso(q.state.data) ? 5_000 : 60_000),
  });
  const enRevision = (ejecuciones.data ?? []).filter((e) => e.status === "esperando_revision").length;
  const enCurso = (ejecuciones.data ?? []).filter((e) => ["pendiente", "corriendo"].includes(e.status)).length;

  return (
    <div className={cn("flex flex-col", compacta ? "gap-3" : "gap-4")}>
      {GRUPOS.map((grupo, i) => (
        <div key={grupo.titulo} className="flex flex-col gap-0.5">
          {compacta ? (
            i > 0 && <span aria-hidden className="mx-1 mb-2 border-t" />
          ) : (
            <span className="px-2 pb-1 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
              {grupo.titulo}
            </span>
          )}
          {grupo.enlaces.map((enlace) => {
            const activo = estaActivo(enlace, ruta);
            const Icono = enlace.icono;
            const aviso =
              enlace.href === "/runs" && enRevision > 0
                ? `${enRevision} en revisión`
                : enlace.href === "/runs" && enCurso > 0
                  ? `${enCurso} en curso`
                  : null;
            if (compacta) {
              return (
                <Link
                  key={enlace.href}
                  href={enlace.href}
                  aria-current={activo ? "page" : undefined}
                  aria-label={aviso ? `${enlace.etiqueta} (${aviso})` : enlace.etiqueta}
                  title={aviso ? `${enlace.etiqueta} · ${aviso}` : enlace.etiqueta}
                  className={cn(
                    "relative flex size-10 items-center justify-center rounded-md transition-colors",
                    activo
                      ? "bg-sidebar-accent text-sidebar-accent-foreground"
                      : "text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground",
                  )}
                >
                  <Icono className="size-4" aria-hidden />
                  {aviso && (
                    <span
                      aria-hidden
                      className={cn(
                        "absolute top-1.5 right-1.5 size-2 rounded-full",
                        enRevision > 0 ? "bg-estado-aviso" : "bg-estado-activo",
                      )}
                    />
                  )}
                </Link>
              );
            }
            return (
              <Link
                key={enlace.href}
                href={enlace.href}
                aria-current={activo ? "page" : undefined}
                className={cn(
                  "flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm transition-colors",
                  activo
                    ? "bg-sidebar-accent font-medium text-sidebar-accent-foreground"
                    : "text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground",
                )}
              >
                <Icono className="size-4 shrink-0" aria-hidden />
                {enlace.etiqueta}
                {enlace.href === "/runs" && enRevision > 0 && (
                  <span
                    title={`${enRevision} esperando tu revisión`}
                    className="ml-auto rounded-full bg-estado-aviso/20 px-1.5 text-xs font-medium text-estado-aviso-texto tabular-nums"
                  >
                    {enRevision} en revisión
                  </span>
                )}
                {enlace.href === "/runs" && enRevision === 0 && enCurso > 0 && (
                  <span
                    title={`${enCurso} en curso`}
                    className="ml-auto rounded-full bg-estado-activo/15 px-1.5 text-xs font-medium text-estado-activo-texto tabular-nums"
                  >
                    {enCurso} en curso
                  </span>
                )}
              </Link>
            );
          })}
        </div>
      ))}
    </div>
  );
}

function Pie({ compacto = false }: { compacto?: boolean }) {
  if (compacto) {
    return (
      <div className="flex flex-col items-center gap-3 border-t py-3">
        <ThemeToggle vertical />
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-3 border-t px-4 py-3">
      <ThemeToggle />
    </div>
  );
}
