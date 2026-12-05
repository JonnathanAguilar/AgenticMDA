"use client";

import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";

import type { Capa } from "@/lib/eventos";

/** Une el chat con el panel de revisión: las propuestas van al borrador y las acciones a sus decisiones. */
export interface DecisionesRevision {
  capa: Capa;
  aprobar: () => void;
  regenerar: (comentario: string) => void;
  /** Por qué no se puede aprobar ahora (p. ej. falta confirmar el aviso de alcance). */
  bloqueo: string | null;
  ocupado: boolean;
}

interface ContextoRevision {
  /** El artefacto que el revisor tiene ahora en su borrador, o null si no hay revisión. */
  borrador: Record<string, unknown> | null;
  publicarBorrador: (borrador: Record<string, unknown> | null) => void;
  /** Las decisiones del panel montado; se leen al confirmar, no se observan. */
  decisionesRef: React.RefObject<DecisionesRevision | null>;
  /** Una propuesta del chat que el formulario debe cargar en su borrador. */
  propuesta: { valor: Record<string, unknown>; numero: number } | null;
  aplicar: (propuesta: Record<string, unknown>) => void;
  /** Una duda del agente que el revisor quiere contestar: el chat la abre en su cuestionario. */
  duda: { identificador: string; numero: number } | null;
  responderDuda: (identificador: string) => void;
}

const Contexto = createContext<ContextoRevision | null>(null);

export function ProveedorRevision({ children }: { children: React.ReactNode }) {
  const [borrador, setBorrador] = useState<Record<string, unknown> | null>(null);
  const [propuesta, setPropuesta] = useState<ContextoRevision["propuesta"]>(null);
  const [duda, setDuda] = useState<ContextoRevision["duda"]>(null);
  const decisionesRef = useRef<DecisionesRevision | null>(null);
  const aplicar = useCallback(
    (valor: Record<string, unknown>) => setPropuesta((anterior) => ({ valor, numero: (anterior?.numero ?? 0) + 1 })),
    [],
  );
  const responderDuda = useCallback(
    (identificador: string) => setDuda((anterior) => ({ identificador, numero: (anterior?.numero ?? 0) + 1 })),
    [],
  );
  const valor = useMemo(
    () => ({ borrador, publicarBorrador: setBorrador, decisionesRef, propuesta, aplicar, duda, responderDuda }),
    [borrador, propuesta, aplicar, duda, responderDuda],
  );
  return <Contexto.Provider value={valor}>{children}</Contexto.Provider>;
}

/** El contexto, o uno inerte fuera de una ejecución (p. ej. en una prueba del panel solo). */
export function useRevision(): ContextoRevision {
  const contexto = useContext(Contexto);
  const inerte = useRef<DecisionesRevision | null>(null);
  return (
    contexto ?? {
      borrador: null,
      publicarBorrador: () => {},
      decisionesRef: inerte,
      propuesta: null,
      aplicar: () => {},
      duda: null,
      responderDuda: () => {},
    }
  );
}
