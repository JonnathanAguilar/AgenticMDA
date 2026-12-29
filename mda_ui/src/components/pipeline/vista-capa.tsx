"use client";

import { VistaArquitectura } from "@/components/modelos/vista-arquitectura";
import { VistaCim } from "@/components/modelos/vista-cim";
import { VistaPatrones } from "@/components/modelos/vista-patrones";
import { VistaPim } from "@/components/modelos/vista-pim";
import { VistaPsm } from "@/components/modelos/vista-psm";
import { VistaRequisitos } from "@/components/modelos/vista-requisitos";
import { esDecisionArquitectonica, type DecisionArquitectonica } from "@/lib/arquitectura";
import type { ArtefactoCodigo, ArtefactoJson } from "@/lib/artefactos";
import { esCim, type Cim } from "@/lib/cim";
import type { Capa } from "@/lib/eventos";
import { esPim, esPsm, type Pim, type Psm } from "@/lib/modelo-visual";
import { esDecisionPatrones, type DecisionPatrones } from "@/lib/patrones";
import { esListaRequisitos, type ListaRequisitos } from "@/lib/requisitos";

import { useRevision } from "./contexto-revision";
import { ExploradorCodigo } from "./explorador-codigo";
import { VisorJson } from "./visor-json";

/** Vista de negocio de un artefacto; el JSON queda plegado. */
export function VistaCapa({
  capa,
  datos,
  runId,
  onCambio,
}: {
  capa: Capa;
  datos: Record<string, unknown>;
  runId?: string;
  onCambio?: (nuevo: Record<string, unknown>) => void;
}) {
  const { responderDuda } = useRevision();
  if (capa === "CODE") return <ExploradorCodigo codigo={datos as unknown as ArtefactoCodigo} />;

  let vista: React.ReactNode = null;
  if (capa === "REQUISITOS" && esListaRequisitos(datos)) {
    vista = (
      <VistaRequisitos
        lista={datos}
        onCambio={onCambio as ((lista: ListaRequisitos) => void) | undefined}
        // En la revisión, las dudas se contestan en el chat (M6f).
        onResponderDuda={onCambio ? responderDuda : undefined}
      />
    );
  } else if (capa === "CIM" && esCim(datos)) {
    vista = (
      <VistaCim cim={datos} onCambio={onCambio as ((cim: Cim) => void) | undefined} />
    );
  } else if (capa === "PIM" && esPim(datos)) {
    vista = <VistaPim pim={datos} runId={runId} onCambio={onCambio as ((pim: Pim) => void) | undefined} />;
  } else if (capa === "ARQ" && esDecisionArquitectonica(datos)) {
    vista = (
      <VistaArquitectura
        decision={datos}
        onCambio={onCambio as ((d: DecisionArquitectonica) => void) | undefined}
      />
    );
  } else if (capa === "PATRONES" && esDecisionPatrones(datos)) {
    vista = (
      <VistaPatrones
        decision={datos}
        onCambio={onCambio as ((d: DecisionPatrones) => void) | undefined}
      />
    );
  } else if (capa === "PSM" && esPsm(datos)) {
    vista = <VistaPsm psm={datos} runId={runId} onCambio={onCambio as ((psm: Psm) => void) | undefined} />;
  }
  if (!vista) return <VisorJson capa={capa} datos={datos as ArtefactoJson} />;

  return (
    <div className="flex flex-col gap-4">
      {vista}
      <details className="text-sm">
        <summary className="cursor-pointer text-muted-foreground">Ver el JSON (detalle técnico)</summary>
        <div className="mt-2">
          <VisorJson capa={capa} datos={datos as ArtefactoJson} />
        </div>
      </details>
    </div>
  );
}
