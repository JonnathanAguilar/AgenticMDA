"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  CircleHelp,
  History,
  MessageCircle,
  PanelRightClose,
  RefreshCw,
  SendHorizontal,
  Sparkles,
  ThumbsUp,
  Wrench,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { TEMAS, type TemaPregunta } from "@/lib/aclaraciones";
import { api } from "@/lib/api";
import { estiloCapa, PRESENTACION_CAPAS } from "@/lib/capas";
import {
  accionPendiente,
  CAPAS_CON_PROPUESTA,
  estaAplicada,
  mensajeDeRespuestas,
  preguntasDeSeguimiento,
  preguntasPendientes,
  QUE_HACE_EL_CHAT,
  tipoDeMensaje,
  tramosPorCapa,
  type DudaPendiente,
  type MensajeChat,
} from "@/lib/chat";
import type { Capa } from "@/lib/eventos";
import { cn } from "@/lib/utils";

import { useRevision } from "./contexto-revision";

export const claveChatUnico = (runId: string) => ["chat-unico", runId] as const;

/** Chat único de la ejecución (ADR-050): actúa sobre la capa que espera revisión. */
export function ChatUnico({
  runId,
  humana,
  enCurso,
  oculto = false,
  onOcultar,
  aviso = false,
}: {
  runId: string;
  humana: boolean;
  enCurso: boolean;
  /** Solo en pantallas anchas: el panel está plegado. */
  oculto?: boolean;
  onOcultar?: (oculto: boolean) => void;
  /** Una capa espera la revisión: el botón del chat plegado lo señala. */
  aviso?: boolean;
}) {
  // «Responder en el chat» desde la lista de requisitos abre el panel si estaba oculto.
  const { duda } = useRevision();
  const [dudaVista, setDudaVista] = useState(duda?.numero ?? 0);
  if (duda && duda.numero > dudaVista) {
    setDudaVista(duda.numero);
    if (oculto) onOcultar?.(false);
  }
  return (
    <>
      {oculto ? (
        <Button
          aria-label="Mostrar el chat del proyecto"
          title="Mostrar el chat del proyecto"
          aria-expanded={false}
          onClick={() => onOcultar?.(false)}
          className="fixed right-6 bottom-28 z-40 hidden h-11 gap-2 rounded-full px-4 shadow-lg lg:inline-flex"
        >
          <MessageCircle className="size-4" />
          Chat
          {aviso && (
            <span className="relative flex size-2.5" aria-label="Una capa espera tu revisión">
              <span className="absolute inline-flex size-full rounded-full bg-estado-aviso opacity-75 motion-safe:animate-ping" />
              <span className="relative inline-flex size-2.5 rounded-full bg-estado-aviso" />
            </span>
          )}
        </Button>
      ) : (
        <aside
          aria-label="Chat del proyecto"
          className="sticky top-6 hidden h-[calc(100dvh-3rem)] min-h-0 lg:flex"
        >
          <PanelChat
            runId={runId}
            humana={humana}
            enCurso={enCurso}
            onOcultar={onOcultar ? () => onOcultar(true) : undefined}
          />
        </aside>
      )}
      <ChatMovil runId={runId} humana={humana} enCurso={enCurso} />
    </>
  );
}

function ChatMovil({ runId, humana, enCurso }: { runId: string; humana: boolean; enCurso: boolean }) {
  const [abierto, setAbierto] = useState(false);
  // «Responder en el chat» desde la lista de requisitos abre la hoja.
  const { duda } = useRevision();
  const [dudaVista, setDudaVista] = useState(duda?.numero ?? 0);
  if (duda && duda.numero > dudaVista) {
    setDudaVista(duda.numero);
    setAbierto(true);
  }
  return (
    <div className="lg:hidden">
      {abierto ? (
        // Abierta, la hoja se cierra con la X de su cabecera: el botón flotante taparía «Enviar».
        <div className="fixed inset-x-2 top-16 bottom-4 z-40 flex shadow-2xl">
          <PanelChat runId={runId} humana={humana} enCurso={enCurso} onCerrar={() => setAbierto(false)} />
        </div>
      ) : (
        <Button
          size="icon-lg"
          aria-label="Abrir el chat del proyecto"
          title="Abrir el chat del proyecto"
          aria-expanded={false}
          onClick={() => setAbierto(true)}
          // Por encima de la barra de decisión de la revisión, que va fija al pie.
          className="fixed right-4 bottom-28 z-40 size-12 rounded-full shadow-lg"
        >
          <MessageCircle className="size-5" />
        </Button>
      )}
    </div>
  );
}

function PanelChat({
  runId,
  humana,
  enCurso,
  onCerrar,
  onOcultar,
}: {
  runId: string;
  humana: boolean;
  enCurso: boolean;
  onCerrar?: () => void;
  /** En pantallas anchas: pliega el panel para dar el ancho al artefacto. */
  onOcultar?: () => void;
}) {
  const clienteConsultas = useQueryClient();
  const clave = claveChatUnico(runId);
  const hilo = useQuery({ queryKey: clave, queryFn: () => api.chatUnico(runId) });
  const [mensaje, setMensaje] = useState("");
  const contenedor = useRef<HTMLDivElement>(null);
  const capa = hilo.data?.capa_en_revision ?? null;
  // En REQUISITOS, las dudas del agente se responden aquí (M6f), en un cuestionario.
  const { borrador, aplicar } = useRevision();
  const pendientes = capa === "REQUISITOS" ? preguntasPendientes(borrador) : [];

  const enviar = useMutation({
    mutationFn: (texto: string) => {
      if (!capa) throw new Error("Ninguna capa espera tu revisión.");
      return api.enviarChat(runId, capa, texto);
    },
    // Se envía al instante: el mensaje sale del cuadro y aparece en el hilo mientras el
    // agente piensa. Lo enviado desde el cuestionario no borra lo que se esté escribiendo.
    onMutate: (texto) => setMensaje((actual) => (actual.trim() === texto ? "" : actual)),
    // Si falla, el texto vuelve al cuadro para no perderlo.
    onError: (_, texto) => setMensaje((actual) => actual || texto),
    // Se espera a tener el hilo nuevo antes de terminar: así el mensaje provisional y
    // «pensando…» se reemplazan por la respuesta de una vez, sin un instante vacío.
    onSuccess: () => clienteConsultas.invalidateQueries({ queryKey: clave }),
  });

  const mensajes = hilo.data?.mensajes ?? [];
  // Baja al final del hilo desplazando solo el chat: `scrollIntoView` movía también la
  // página entera con cada mensaje nuevo o cambio de capa.
  useEffect(() => {
    const caja = contenedor.current;
    if (!caja) return;
    const suave = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    caja.scrollTo({ top: caja.scrollHeight, behavior: suave ? "smooth" : "auto" });
  }, [mensajes.length, enviar.isPending]);

  const mandar = () => {
    const texto = mensaje.trim();
    if (texto && capa && !enviar.isPending) enviar.mutate(texto);
  };

  return (
    <section
      aria-label="Chat del proyecto"
      className="flex h-full min-h-0 w-full flex-col rounded-xl border bg-card"
    >
      <header className="flex items-start gap-2 border-b px-3 py-2">
        <Sparkles className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
        <div className="min-w-0">
          <p className="text-sm font-medium">Chat del proyecto</p>
          <p className="text-xs text-muted-foreground">
            {capa
              ? `Ahora: ${PRESENTACION_CAPAS[capa].nombre}. ${QUE_HACE_EL_CHAT[capa]}`
              : !humana
                ? "Ejecución automática: sin revisión, no hay nada que conversar."
                : enCurso
                  ? "El pipeline está trabajando: el chat se activa cuando la siguiente capa espere tu revisión."
                  : "La ejecución terminó: aquí queda lo conversado y lo decidido."}
          </p>
        </div>
        {onCerrar && (
          <Button variant="ghost" size="icon-xs" className="ml-auto" aria-label="Cerrar el chat" onClick={onCerrar}>
            <X />
          </Button>
        )}
        {onOcultar && (
          <Button
            variant="ghost"
            size="icon-xs"
            className="ml-auto"
            aria-label="Ocultar el chat"
            title="Ocultar el chat (más espacio para el artefacto)"
            onClick={onOcultar}
          >
            <PanelRightClose />
          </Button>
        )}
      </header>

      <div ref={contenedor} className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-3" aria-live="polite">
        {hilo.isPending && <p className="text-sm text-muted-foreground">Cargando la conversación…</p>}
        {hilo.error && <p className="text-sm text-destructive">{hilo.error.message}</p>}
        {!hilo.isPending && mensajes.length === 0 && capa && (
          <p className="text-sm text-muted-foreground">
            Escribe con tus palabras lo que quieres cambiar o preguntar («falta registrar quién hizo la venta»,
            «que la identificación del cliente se llame cédula»). El agente propone el cambio y tú decides.
          </p>
        )}
        {tramosPorCapa(mensajes).map((tramo, t) => (
          <div key={t} className="flex flex-col gap-2.5">
            {tramo.capa && <SeparadorCapa capa={tramo.capa} />}
            {tramo.mensajes.map(({ mensaje: m, indice }) => (
              <Mensaje
                key={indice}
                runId={runId}
                mensaje={m}
                vigente={m.capa === capa}
                pendiente={accionPendiente(mensajes, indice, capa)}
                seguimiento={preguntasDeSeguimiento(m.preguntas, pendientes)}
                onPregunta={(texto) => setMensaje(texto)}
              />
            ))}
          </div>
        ))}
        {enviar.isPending && enviar.variables && (
          // El mensaje recién enviado, hasta que el hilo del servidor lo incluya.
          <div className="flex flex-col items-end gap-1.5">
            <div className="max-w-[92%] rounded-lg bg-primary px-3 py-2 text-sm whitespace-pre-wrap text-primary-foreground">
              {enviar.variables}
            </div>
          </div>
        )}
        {enviar.isPending && (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Bot className="size-4 motion-safe:animate-pulse" aria-hidden /> El agente está pensando…
          </p>
        )}
      </div>

      {enviar.error && <p className="px-3 text-sm text-destructive">{enviar.error.message}</p>}
      {pendientes.length > 0 && (
        <DudasDelAgente
          dudas={pendientes}
          ocupado={enviar.isPending}
          onEnviar={(texto, alTerminar) =>
            enviar.mutate(texto, {
              // Las respuestas que el usuario eligió entran al borrador (lo revisa antes de
              // aprobar). Si el agente pide aclarar algo, no propone nada y se conservan.
              onSuccess: (respuesta) => {
                const ultimo = respuesta.mensajes.at(-1);
                if (ultimo?.rol === "agente" && ultimo.valida && ultimo.propuesta) {
                  aplicar(ultimo.propuesta);
                  alTerminar();
                }
              },
            })
          }
        />
      )}
      <div className="flex items-end gap-2 border-t p-2">
        <Textarea
          aria-label="Mensaje para el agente"
          value={mensaje}
          disabled={!capa}
          onChange={(e) => setMensaje(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) mandar();
          }}
          placeholder={
            capa ? `Sobre ${PRESENTACION_CAPAS[capa].nombre}… (Ctrl+Enter para enviar)` : "El chat se activa cuando una capa espera tu revisión"
          }
          className="min-h-16 bg-background"
        />
        <Button size="icon" aria-label="Enviar" disabled={!capa || !mensaje.trim() || enviar.isPending} onClick={mandar}>
          <SendHorizontal className="size-4" />
        </Button>
      </div>
    </section>
  );
}

/** Cuestionario con las dudas del agente de requisitos; las respuestas se envían juntas. */
function DudasDelAgente({
  dudas,
  ocupado,
  onEnviar,
}: {
  dudas: DudaPendiente[];
  ocupado: boolean;
  onEnviar: (texto: string, alTerminar: () => void) => void;
}) {
  const { duda: pedida } = useRevision();
  const [abierto, setAbierto] = useState(true);
  const [actual, setActual] = useState(0);
  const [respuestas, setRespuestas] = useState<Record<string, string>>({});
  // «Responder en el chat» desde la lista: abre esa duda.
  const [pedidaVista, setPedidaVista] = useState(0);
  if (pedida && pedida.numero > pedidaVista) {
    setPedidaVista(pedida.numero);
    const indice = dudas.findIndex((d) => d.identificador === pedida.identificador);
    if (indice >= 0) {
      setActual(indice);
      setAbierto(true);
    }
  }

  const i = Math.min(actual, dudas.length - 1);
  const duda = dudas[i];
  const respuesta = respuestas[duda.identificador] ?? "";
  const contestadas = dudas.filter((d) => respuestas[d.identificador]?.trim()).length;
  const propia = duda.opciones.includes(respuesta) ? "" : respuesta;

  const responder = (texto: string) => setRespuestas((r) => ({ ...r, [duda.identificador]: texto }));
  /** La siguiente sin contestar, dando la vuelta; o la misma si no queda otra. */
  const siguiente = (desde: number, conRespuesta: Record<string, string>) => {
    for (let paso = 1; paso < dudas.length; paso++) {
      const j = (desde + paso) % dudas.length;
      if (!conRespuesta[dudas[j].identificador]?.trim()) return j;
    }
    return desde;
  };
  const elegir = (opcion: string) => {
    const nuevas = { ...respuestas, [duda.identificador]: respuesta === opcion ? "" : opcion };
    setRespuestas(nuevas);
    // Elegida una opción, pasa a la siguiente pendiente después de mostrar la selección.
    if (nuevas[duda.identificador]) setTimeout(() => setActual(siguiente(i, nuevas)), 250);
  };
  const enviar = () =>
    onEnviar(mensajeDeRespuestas(dudas, respuestas), () => {
      setRespuestas({});
      setActual(0);
    });

  return (
    <div className="flex flex-col gap-2 border-t p-2">
      <button
        type="button"
        aria-expanded={abierto}
        onClick={() => setAbierto(!abierto)}
        className="flex items-center gap-1.5 text-left text-xs font-medium"
      >
        <CircleHelp className="size-3.5 text-primary" aria-hidden />
        Dudas del agente ({dudas.length} sin responder)
        <span className="ml-auto font-normal text-muted-foreground tabular-nums">
          {contestadas > 0 && `${contestadas} lista${contestadas === 1 ? "" : "s"} para enviar`}
        </span>
        <ChevronDown className={cn("size-3.5 transition-transform", abierto && "rotate-180")} aria-hidden />
      </button>

      {abierto && (
        <div className="flex max-h-[min(34rem,55dvh)] flex-col gap-2 overflow-y-auto rounded-lg border bg-background p-2.5">
          <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <span className="font-mono text-foreground">{duda.identificador}</span>
            {duda.tema && <span>· {TEMAS[duda.tema as TemaPregunta] ?? duda.tema}</span>}
            <span className="ml-auto tabular-nums">
              {i + 1} de {dudas.length}
            </span>
            <Button
              variant="ghost"
              size="icon-xs"
              aria-label="Duda anterior"
              disabled={dudas.length < 2}
              onClick={() => setActual((i - 1 + dudas.length) % dudas.length)}
            >
              <ChevronLeft />
            </Button>
            <Button
              variant="ghost"
              size="icon-xs"
              aria-label="Duda siguiente"
              disabled={dudas.length < 2}
              onClick={() => setActual((i + 1) % dudas.length)}
            >
              <ChevronRight />
            </Button>
          </div>
          <p className="text-sm font-medium">{duda.pregunta}</p>
          {(duda.motivo || duda.afecta.length > 0) && (
            <p className="text-xs text-muted-foreground">
              {duda.motivo}
              {duda.afecta.length > 0 && <span className="font-mono"> · cambiaría {duda.afecta.join(", ")}</span>}
            </p>
          )}
          {duda.opciones.length > 0 && (
            <div className="flex flex-col gap-1" role="group" aria-label={`Opciones para ${duda.identificador}`}>
              {duda.opciones.map((opcion) => {
                const elegida = respuesta === opcion;
                return (
                  <button
                    key={opcion}
                    type="button"
                    aria-pressed={elegida}
                    onClick={() => elegir(opcion)}
                    className={cn(
                      "flex items-start gap-2 rounded-md border px-2.5 py-1.5 text-left text-sm",
                      elegida ? "border-primary bg-primary/10" : "hover:bg-muted",
                    )}
                  >
                    <span
                      aria-hidden
                      className={cn(
                        "mt-1 size-3 shrink-0 rounded-full border",
                        elegida ? "border-4 border-primary" : "border-muted-foreground/60",
                      )}
                    />
                    {opcion}
                  </button>
                );
              })}
            </div>
          )}
          <Input
            aria-label={`Otra respuesta a ${duda.identificador}`}
            value={propia}
            onChange={(e) => responder(e.target.value)}
            placeholder={duda.opciones.length > 0 ? "Otra respuesta, con tus palabras…" : "Tu respuesta…"}
            className="h-8 text-sm"
          />
          <div className="flex items-center gap-1">
            {dudas.map((d, j) => (
              <button
                key={d.identificador}
                type="button"
                aria-label={`Ir a ${d.identificador}${respuestas[d.identificador]?.trim() ? " (contestada)" : ""}`}
                title={d.identificador}
                onClick={() => setActual(j)}
                className={cn(
                  "size-2 rounded-full",
                  respuestas[d.identificador]?.trim() ? "bg-primary" : "bg-muted-foreground/30",
                  j === i && "ring-2 ring-primary/40 ring-offset-1 ring-offset-background",
                )}
              />
            ))}
            <Button
              variant="ghost"
              size="xs"
              className="ml-auto"
              disabled={dudas.length < 2}
              onClick={() => setActual(siguiente(i, respuestas))}
            >
              Saltar
            </Button>
          </div>
        </div>
      )}

      {contestadas > 0 && (
        <Button size="sm" disabled={ocupado} onClick={enviar}>
          <SendHorizontal className="size-4" aria-hidden />
          {contestadas === 1 ? "Enviar la respuesta al agente" : `Enviar las ${contestadas} respuestas al agente`}
        </Button>
      )}
    </div>
  );
}

function SeparadorCapa({ capa }: { capa: Capa }) {
  return (
    <div style={estiloCapa(capa)} className="flex items-center gap-2 text-[11px] font-medium text-muted-foreground">
      <span className="h-px flex-1 bg-border" />
      <span className="rounded-full border border-(--capa)/50 bg-(--capa)/10 px-2 py-0.5 text-foreground">
        {PRESENTACION_CAPAS[capa].nombre}
      </span>
      <span className="h-px flex-1 bg-border" />
    </div>
  );
}

function Mensaje({
  runId,
  mensaje,
  vigente,
  pendiente,
  seguimiento,
  onPregunta,
}: {
  runId: string;
  mensaje: MensajeChat;
  /** Es de la capa que espera la revisión: sus propuestas y acciones todavía se pueden usar. */
  vigente: boolean;
  pendiente: boolean;
  /** Las preguntas del agente que se ofrecen como botones (no las del cuestionario). */
  seguimiento: string[];
  onPregunta: (texto: string) => void;
}) {
  const { borrador, aplicar } = useRevision();
  const tipo = tipoDeMensaje(mensaje);

  if (tipo === "sistema" && mensaje.ronda_en_ejecucion) {
    // La Macro-QA devolvió cuerpos al CODE: no es una decisión, es por qué vuelve a revisarse.
    return (
      <div className="flex items-start gap-2 rounded-lg border border-estado-aviso/50 bg-estado-aviso/10 px-3 py-2 text-xs">
        <Wrench className="mt-0.5 size-3.5 shrink-0 text-estado-aviso-texto" aria-hidden />
        <span>{mensaje.texto}</span>
      </div>
    );
  }

  if (tipo === "sistema") {
    return (
      <div className="flex flex-col items-center gap-1 text-center text-xs text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <History className="size-3.5" aria-hidden /> {mensaje.texto}
        </span>
        <Cambios cambios={mensaje.cambios} />
      </div>
    );
  }

  const delUsuario = tipo === "usuario";
  const aplicada = Boolean(mensaje.propuesta) && estaAplicada(mensaje.propuesta!, borrador);
  const conPropuesta = mensaje.capa ? CAPAS_CON_PROPUESTA.includes(mensaje.capa) : true;
  return (
    <div className={cn("flex flex-col gap-1.5", delUsuario ? "items-end" : "items-start")}>
      <div
        className={cn(
          "max-w-[92%] whitespace-pre-wrap rounded-lg px-3 py-2 text-sm",
          delUsuario ? "bg-primary text-primary-foreground" : "border bg-background",
        )}
      >
        {mensaje.texto}
      </div>
      {tipo === "propuesta" && conPropuesta && (
        <div className="flex w-full max-w-[92%] flex-col gap-1.5">
          <Cambios cambios={mensaje.cambios} abierto />
          <div className="flex items-center gap-2 text-xs">
            <span className="flex items-center gap-1 text-estado-exito-texto">
              <CheckCircle2 className="size-3.5" aria-hidden /> Propuesta válida
            </span>
            {vigente && (
              <Button
                size="xs"
                variant={aplicada ? "ghost" : "outline"}
                disabled={aplicada}
                onClick={() => aplicar(mensaje.propuesta!)}
              >
                {aplicada ? "Aplicada al borrador" : "Aplicar al borrador"}
              </Button>
            )}
          </div>
        </div>
      )}
      {tipo === "propuesta_invalida" && (
        <details className="max-w-[92%] text-xs text-destructive">
          <summary className="flex cursor-pointer items-center gap-1">
            <CircleAlert className="size-3.5" aria-hidden /> La propuesta no supera la validación de la capa
          </summary>
          {mensaje.errores && <pre className="mt-1 whitespace-pre-wrap font-mono">{mensaje.errores}</pre>}
        </details>
      )}
      {mensaje.accion && pendiente && <TarjetaAccion runId={runId} mensaje={mensaje} />}
      {!delUsuario && vigente && seguimiento.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {seguimiento.map((p) => (
            <button
              key={p}
              type="button"
              onClick={() => onPregunta(`${p} `)}
              className="rounded-full border px-2 py-0.5 text-xs text-muted-foreground hover:bg-muted"
              title="Responder esta duda"
            >
              {p}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Cambios({ cambios, abierto = false }: { cambios?: string[]; abierto?: boolean }) {
  if (!cambios?.length) return null;
  return (
    <details open={abierto} className="w-full text-left text-xs">
      <summary className="cursor-pointer text-muted-foreground">
        {cambios.length === 1 ? "1 cambio" : `${cambios.length} cambios`}
      </summary>
      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-foreground">
        {cambios.map((c, i) => (
          <li key={i}>{c}</li>
        ))}
      </ul>
    </details>
  );
}

/**
 * Lo que el agente propone hacer («aprobar», «regenerar con…»): no pasa nada hasta que el
 * usuario confirma, y entonces se toma la misma decisión que con los botones del panel.
 */
function TarjetaAccion({ runId, mensaje }: { runId: string; mensaje: MensajeChat }) {
  const clienteConsultas = useQueryClient();
  const { decisionesRef } = useRevision();
  const [estado, setEstado] = useState<"pendiente" | "confirmada" | "descartada">("pendiente");
  const [error, setError] = useState<string | null>(null);
  const accion = mensaje.accion!;
  const capa = mensaje.capa;
  const nombre = capa ? PRESENTACION_CAPAS[capa].nombre : "la capa";
  if (estado === "descartada") return null;

  const confirmar = () => {
    const panel = decisionesRef.current;
    if (!panel || panel.capa !== capa) {
      setError(`Abre la revisión de ${nombre} para confirmar.`);
      return;
    }
    if (panel.bloqueo) {
      setError(panel.bloqueo);
      return;
    }
    if (accion.tipo === "aprobar") panel.aprobar();
    else panel.regenerar(accion.comentario ?? "");
    setEstado("confirmada");
    setError(null);
    clienteConsultas.invalidateQueries({ queryKey: claveChatUnico(runId) });
  };

  return (
    <div className="w-full max-w-[92%] rounded-lg border border-primary/40 bg-primary/5 p-2.5 text-sm">
      <p className="flex items-center gap-1.5 font-medium">
        {accion.tipo === "aprobar" ? (
          <ThumbsUp className="size-4 text-primary" aria-hidden />
        ) : (
          <RefreshCw className="size-4 text-primary" aria-hidden />
        )}
        {accion.tipo === "aprobar" ? `¿Aprobar ${nombre}?` : `¿Regenerar ${nombre}?`}
      </p>
      {accion.tipo === "regenerar" && (
        <p className="mt-1 text-xs text-muted-foreground">
          El agente de {nombre} rehará el artefacto completo
          {capa === "CODE" ? "" : ", partiendo de tu borrador si lo editaste"}. Cuenta como un intento más de la
          capa; para un cambio puntual, pídelo sin rehacer.
          {accion.comentario && <span className="mt-1 block">Instrucción: «{accion.comentario}»</span>}
        </p>
      )}
      {accion.tipo === "aprobar" && (
        <p className="mt-1 text-xs text-muted-foreground">
          Se aprueba lo que tienes en el borrador, con tus cambios si los hay.
        </p>
      )}
      {estado === "confirmada" ? (
        <p className="mt-2 text-xs text-muted-foreground">Confirmado; reanudando…</p>
      ) : (
        <div className="mt-2 flex gap-2">
          <Button size="xs" onClick={confirmar}>
            Confirmar
          </Button>
          <Button size="xs" variant="ghost" onClick={() => setEstado("descartada")}>
            No, gracias
          </Button>
        </div>
      )}
      {error && <p className="mt-1 text-xs text-destructive">{error}</p>}
    </div>
  );
}
