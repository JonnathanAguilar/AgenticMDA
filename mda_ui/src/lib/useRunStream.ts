"use client";

import { useEffect, useReducer } from "react";

import { api } from "./api";
import {
  esTerminal,
  estadoInicial,
  reducir,
  TIPOS_DE_EVENTO,
  type EstadoEjecucion,
  type EventoPipeline,
} from "./eventos";

export type Conexion = "conectando" | "abierta" | "cerrada";

interface EstadoStream {
  ejecucion: EstadoEjecucion;
  conexion: Conexion;
}

type Accion = { tipo: "evento"; evento: EventoPipeline } | { tipo: "conexion"; conexion: Conexion };

function reductor(estado: EstadoStream, accion: Accion): EstadoStream {
  switch (accion.tipo) {
    case "evento":
      return { ...estado, ejecucion: reducir(estado.ejecucion, accion.evento) };
    case "conexion":
      return { ...estado, conexion: accion.conexion };
  }
}

/** Bitácora por SSE: histórico y luego en vivo. Montar con `key={runId}`. */
export function useRunStream(runId: string): EstadoStream {
  const [estado, despachar] = useReducer(reductor, {
    ejecucion: estadoInicial(),
    conexion: "conectando",
  });

  useEffect(() => {
    const fuente = new EventSource(api.urlEventos(runId));

    const alRecibir = (mensaje: MessageEvent<string>) => {
      const datos = JSON.parse(mensaje.data) as Omit<EventoPipeline, "id"> & { id?: string };
      const evento: EventoPipeline = { ...datos, id: mensaje.lastEventId || datos.id || "" };
      despachar({ tipo: "evento", evento });
      if (esTerminal(evento.type)) {
        fuente.close();
        despachar({ tipo: "conexion", conexion: "cerrada" });
      }
    };

    for (const tipo of TIPOS_DE_EVENTO) {
      fuente.addEventListener(tipo, alRecibir as EventListener);
    }
    fuente.onopen = () => despachar({ tipo: "conexion", conexion: "abierta" });
    fuente.onerror = () => {
      // CLOSED: no habrá reintento. CONNECTING: reconexión con Last-Event-ID.
      despachar({
        tipo: "conexion",
        conexion: fuente.readyState === EventSource.CLOSED ? "cerrada" : "conectando",
      });
    };

    return () => fuente.close();
  }, [runId]);

  return estado;
}
