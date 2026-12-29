"use client";

import { CircleHelp, MessageCircle, MessageSquareReply } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  contarRespondidas,
  respondida,
  responder,
  TEMAS,
  type ConPreguntas,
} from "@/lib/aclaraciones";
import { cn } from "@/lib/utils";

/** Dudas del agente de requisitos (ADR-027), con opción sugerida o texto libre. */
export function VistaAclaraciones<T extends ConPreguntas>({
  datos,
  onCambio,
  onResponder,
}: {
  datos: T;
  onCambio?: (datos: T) => void;
  onResponder?: (identificador: string) => void;
}) {
  const editable = Boolean(onCambio);
  const cambiar = onCambio ?? (() => {});
  const respondidas = contarRespondidas(datos);

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">
        {editable
          ? "Tu texto no le permitió al agente resolver estos puntos; mientras tanto, eligió la " +
            "interpretación más simple. Responde lo que sepas: tus respuestas llegan al modelo " +
            "del negocio, y si cambian la lista puedes pedir que la regenere con ellas. Deja en " +
            "blanco las que prefieras omitir."
          : onResponder
            ? `Respondidas ${respondidas} de ${datos.preguntas.length}.`
            : `Se respondieron ${respondidas} de ${datos.preguntas.length} preguntas; las respuestas se sumaron a los requisitos.`}
      </p>

      <ol className="flex flex-col gap-3">
        {datos.preguntas.map((pregunta, i) => (
          <li
            key={pregunta.identificador}
            className={cn(
              "rounded-lg border bg-card p-3",
              respondida(pregunta) && "border-emerald-500/40",
            )}
          >
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="secondary" className="font-mono">
                {pregunta.identificador}
              </Badge>
              <Badge variant="outline">{TEMAS[pregunta.tema] ?? pregunta.tema}</Badge>
            </div>
            <p className="mt-2 flex items-start gap-2 font-medium">
              <CircleHelp className="mt-0.5 size-4 shrink-0 text-primary" /> {pregunta.pregunta}
            </p>
            <p className="mt-1 pl-6 text-xs text-muted-foreground">
              {pregunta.motivo}
              {pregunta.afecta && pregunta.afecta.length > 0 && (
                <span className="font-mono"> · cambiaría {pregunta.afecta.join(", ")}</span>
              )}
            </p>

            {editable ? (
              <div className="mt-3 flex flex-col gap-2 pl-6">
                {pregunta.opciones_sugeridas.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {pregunta.opciones_sugeridas.map((opcion) => {
                      const elegida = pregunta.respuesta === opcion;
                      return (
                        <button
                          key={opcion}
                          type="button"
                          aria-pressed={elegida}
                          onClick={() => cambiar(responder(datos, i, elegida ? null : opcion))}
                          className={cn(
                            "rounded-full border px-3 py-1 text-xs",
                            elegida
                              ? "border-primary bg-primary text-primary-foreground"
                              : "hover:bg-muted",
                          )}
                        >
                          {opcion}
                        </button>
                      );
                    })}
                  </div>
                )}
                <Textarea
                  aria-label={`Respuesta a ${pregunta.identificador}`}
                  value={pregunta.respuesta ?? ""}
                  onChange={(e) => cambiar(responder(datos, i, e.target.value || null))}
                  placeholder="Tu respuesta (déjala vacía para omitir la pregunta)"
                  className="min-h-16"
                />
                {respondida(pregunta) && (
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    className="w-fit"
                    onClick={() => cambiar(responder(datos, i, null))}
                  >
                    Omitir esta pregunta
                  </Button>
                )}
              </div>
            ) : (
              <p className="mt-2 flex items-start gap-2 pl-6 text-sm">
                <MessageSquareReply className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                {respondida(pregunta) ? (
                  pregunta.respuesta
                ) : onResponder ? (
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="text-estado-aviso-texto">Sin responder</span>
                    <Button size="xs" variant="outline" onClick={() => onResponder(pregunta.identificador)}>
                      <MessageCircle aria-hidden /> Responder en el chat
                    </Button>
                  </span>
                ) : (
                  <span className="text-muted-foreground italic">Omitida</span>
                )}
              </p>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
