"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, Copy, ExternalLink, FolderOpen, LoaderCircle, UserRoundCheck } from "lucide-react";
import { useState } from "react";

import { buttonVariants } from "@/components/ui/button";
import { api, type ResumenEjecucion } from "@/lib/api";
import { describir, type EstadoEjecucion } from "@/lib/eventos";
import { etiquetasDeMetadata, resumenPrompts } from "@/lib/prompts";
import { cn } from "@/lib/utils";
import { cifras, desgloseTokens, formatearDuracion, tituloDeEjecucion } from "@/lib/vista-ejecucion";

import { EstadoEjecucion as EstadoBadge, formatearFecha, Tonal, tonoVeredicto } from "./etiquetas";

/**
 * Quién es la ejecución (el caso, no su identificador), con qué corrió, cuánto lleva
 * y qué está haciendo ahora.
 */
export function CabeceraEjecucion({
  runId,
  resumen,
  ejecucion,
  sincronizada,
  enVivo,
  acciones,
}: {
  runId: string;
  resumen: ResumenEjecucion | undefined;
  ejecucion: EstadoEjecucion;
  sincronizada: boolean;
  enVivo: boolean;
  /** Botones a la derecha del título (cancelar, seguir la ejecución). */
  acciones?: React.ReactNode;
}) {
  const metadata = resumen?.metadata as Record<string, unknown> | undefined;
  // El veredicto de la Macro-QA viaja en el evento terminal.
  const macroQa = ejecucion.terminal?.detail?.macro_qa as { veredicto: string; nivel: number } | undefined;
  const corpus = useQuery({ queryKey: ["corpus"], queryFn: api.corpus, staleTime: 60_000 });
  const nombreCaso = (metadata?.caso ?? metadata?.caso_base) as string | undefined;
  const titulo = corpus.data?.find((c) => c.nombre === nombreCaso)?.titulo ?? nombreCaso;

  const datos = cifras(ejecucion.capas, ejecucion.bitacora);
  // Una sola definición de tokens, la del historial: todos los agentes, también el chat y
  // la aceptación. Mientras el resumen no los trae (en vivo), los de las capas.
  const tokens = desgloseTokens(resumen?.metrics?.token_usage);
  const notaTokens = tokens
    ? [
        `agentes ${tokens.agentes.toLocaleString("es")}`,
        tokens.chat ? `chat ${tokens.chat.toLocaleString("es")}` : null,
        tokens.aceptacion ? `aceptación ${tokens.aceptacion.toLocaleString("es")}` : null,
      ]
        .filter(Boolean)
        .join(" · ")
    : undefined;
  const ultimo = ejecucion.bitacora.at(-1);
  const modelosPorCapa = metadata?.modelos_por_capa as Record<string, string> | undefined;
  const prompts = resumenPrompts(etiquetasDeMetadata(metadata));

  return (
    <header className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <h1 className="text-xl font-semibold tracking-tight">
          {resumen ? tituloDeEjecucion(titulo, resumen.dominio) : "Ejecución"}
          {metadata?.version_corpus != null && (
            <span className="ml-2 font-mono text-sm font-normal text-muted-foreground">
              v{String(metadata.version_corpus)}
            </span>
          )}
          {Boolean(metadata?.editado) && (
            <span className="ml-2 text-sm font-normal text-muted-foreground">(texto editado)</span>
          )}
        </h1>
        {sincronizada && resumen ? (
          <EstadoBadge estado={resumen.status} />
        ) : (
          <span className="flex items-center gap-1.5 rounded-md bg-muted px-2 py-0.5 text-xs text-muted-foreground">
            <LoaderCircle className="size-3 motion-safe:animate-spin" aria-hidden /> Cargando
          </span>
        )}
        {enVivo && (
          <span className="flex items-center gap-1.5 text-xs text-estado-activo-texto">
            <span className="relative flex size-2">
              <span className="absolute inline-flex size-full rounded-full bg-estado-activo opacity-60 motion-safe:animate-ping" />
              <span className="relative inline-flex size-2 rounded-full bg-estado-activo" />
            </span>
            en vivo
          </span>
        )}
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <EnlaceAplicacion runId={runId} />
          {acciones}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
        <IdCopiable valor={runId} />
        <Chip>{formatearFecha(resumen?.created_at)}</Chip>
        {metadata?.modelo != null && <Chip titulo="Motor por defecto">{String(metadata.modelo)}</Chip>}
        {modelosPorCapa && Object.keys(modelosPorCapa).length > 0 && (
          <Chip
            titulo={Object.entries(modelosPorCapa)
              .map(([capa, modelo]) => `${capa}: ${modelo}`)
              .join("\n")}
          >
            {Object.keys(modelosPorCapa).length} capas con otro modelo
          </Chip>
        )}
        {prompts && <Chip titulo={`Versiones de prompts: ${prompts}`}>prompts {prompts}</Chip>}
        {metadata?.modo_revision === "humana" && (
          <Chip>
            <UserRoundCheck className="size-3" aria-hidden /> revisión humana
          </Chip>
        )}
        {typeof metadata?.proyecto_dir === "string" && (
          // C7: la carpeta del proyecto, lista para `docker compose up --build`.
          <Chip titulo="Carpeta del proyecto: código, docker-compose y LEEME">
            <FolderOpen className="size-3" aria-hidden />
            <span className="font-mono">{metadata.proyecto_dir}</span>
            <BotonCopiar texto={metadata.proyecto_dir} />
          </Chip>
        )}
      </div>

      {sincronizada && (
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
          <Cifra etiqueta="Capas aprobadas" valor={`${datos.aprobadas} de ${datos.total}`} />
          <Cifra
            etiqueta="Tokens"
            valor={Math.max(tokens?.total ?? 0, datos.tokens).toLocaleString("es")}
            nota={notaTokens}
          />
          <Cifra etiqueta="Duración" valor={formatearDuracion(datos.segundos)} />
          <Cifra
            etiqueta="Reparaciones"
            valor={String(datos.reparaciones)}
            nota={datos.reparaciones > 0 ? "del Micro-QA o pedidas por ti" : "ninguna capa repitió"}
          />
          {macroQa ? (
            <Cifra
              etiqueta="Macro-QA"
              valor={<Tonal tono={tonoVeredicto(macroQa.veredicto, macroQa.nivel)}>nivel {macroQa.nivel} de 4</Tonal>}
              nota={macroQa.veredicto}
            />
          ) : (
            <Cifra
              etiqueta={enVivo ? "Ahora" : "Último evento"}
              valor={<span className="text-sm font-medium">{ultimo ? describir(ultimo) : "—"}</span>}
            />
          )}
        </dl>
      )}
    </header>
  );
}

function Chip({ titulo, children }: { titulo?: string; children: React.ReactNode }) {
  return (
    <span title={titulo} className="flex items-center gap-1 rounded-md border px-1.5 py-0.5">
      {children}
    </span>
  );
}

function Cifra({ etiqueta, valor, nota }: { etiqueta: string; valor: React.ReactNode; nota?: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5 rounded-lg border bg-card px-3 py-2">
      <dt className="text-xs text-muted-foreground">{etiqueta}</dt>
      <dd className="truncate text-lg font-semibold tabular-nums">{valor}</dd>
      {nota && <dd className="truncate text-xs text-muted-foreground">{nota}</dd>}
    </div>
  );
}

function IdCopiable({ valor }: { valor: string }) {
  const [copiado, setCopiado] = useState(false);
  return (
    <button
      type="button"
      title="Copiar el identificador"
      onClick={() => {
        navigator.clipboard?.writeText(valor).then(() => {
          setCopiado(true);
          setTimeout(() => setCopiado(false), 1500);
        });
      }}
      className="flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-mono hover:bg-muted"
    >
      {valor}
      {copiado ? <Check className="size-3 text-estado-exito" aria-label="copiado" /> : <Copy className="size-3" aria-hidden />}
    </button>
  );
}

/** Acceso directo a la aplicación generada cuando está encendida. */
function EnlaceAplicacion({ runId }: { runId: string }) {
  const app = useQuery({ queryKey: ["aplicacion", runId], queryFn: () => api.aplicacion(runId) });
  if (app.data?.estado !== "lista" || !app.data.url) return null;
  return (
    <a
      href={app.data.url}
      target="_blank"
      rel="noreferrer"
      className={cn(buttonVariants({ variant: "outline", size: "sm" }), "gap-1.5")}
    >
      <span className="size-2 rounded-full bg-estado-exito" aria-hidden />
      Abrir la aplicación <ExternalLink className="size-3.5" />
    </a>
  );
}

function BotonCopiar({ texto }: { texto: string }) {
  const [copiado, setCopiado] = useState(false);
  return (
    <button
      type="button"
      aria-label="Copiar la ruta"
      className="text-muted-foreground hover:text-foreground"
      onClick={() => {
        void navigator.clipboard?.writeText(texto).then(() => {
          setCopiado(true);
          setTimeout(() => setCopiado(false), 1500);
        });
      }}
    >
      {copiado ? <Check className="size-3" /> : <Copy className="size-3" />}
    </button>
  );
}
