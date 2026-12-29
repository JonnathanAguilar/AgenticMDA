"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageCircle, TriangleAlert, UserRoundCheck, Wrench } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { DiffPrompts } from "@/components/prompts/diff-prompts";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, type PeticionRevision } from "@/lib/api";
import { estiloCapa, PRESENTACION_CAPAS } from "@/lib/capas";
import type { Capa, RevisionEnCurso } from "@/lib/eventos";
import { type AlcanceNegocio, negocioFueraDeAlcance } from "@/lib/requisitos";
import { analizarEdicion, erroresDeRevision } from "@/lib/revision";
import { cn } from "@/lib/utils";

import { claveChatUnico } from "./chat-unico";
import { useRevision } from "./contexto-revision";
import { VistaCapa } from "./vista-capa";

/** Qué debe comprobar el revisor en cada capa: lo que el Micro-QA no puede. */
const GUIA: Record<Capa, string> = {
  REQUISITOS:
    "Revisa la lista de requisitos: es el contrato del sistema. Para añadir, corregir o borrar " +
    "requisitos, o responder las dudas del agente, usa el chat del proyecto. Al aprobarla, el " +
    "modelo del negocio se construye sobre ella y la lista ya no cambia.",
  CIM:
    "Comprueba que el glosario, los actores, las historias y las reglas describen el negocio de la " +
    "lista aprobada. Si algo falta o sobra, pídelo en el chat. Lo que se apruebe aquí lo heredan " +
    "todas las demás capas.",
  PIM:
    "Revisa que las entidades, sus atributos, las relaciones y las operaciones modelen el dominio " +
    "sin sobrar ni faltar nada. Si cambias el nombre de un atributo, el sistema lo propaga solo al " +
    "OCL, a las entradas y al resultado.",
  ARQ:
    "El agente recomienda un estilo arquitectónico y lo argumenta. La decisión es tuya: acepta la " +
    "recomendación o elige otro estilo. Tu elección queda registrada y el PSM se generará con ella.",
  PSM:
    "El PSM se derivó automáticamente del PIM, sin modelo de lenguaje. Revisa las tablas, la API y " +
    "las tácticas de calidad; si hace falta, ajusta tipos, longitudes, precisiones o qué pasa al " +
    "borrar (también en el chat). Para cambiar nombres o estructura, edita el PIM.",
  PATRONES:
    "El agente recomienda en qué reglas de cálculo aplicar Strategy. Activa o desactiva cada " +
    "estrategia: las activas se generarán como políticas intercambiables.",
  CODE:
    "Revisa los cuerpos de las operaciones antes de construir y ejecutar el sistema. Pregunta en el " +
    "chat qué hace cada uno y de dónde sale.",
  DOCKER: "",
};

/** Revisión humana (ADR-019): aprobar, aprobar con cambios o regenerar desde el chat. */
export function PanelRevision({ runId, revision }: { runId: string; revision: RevisionEnCurso }) {
  const consulta = useQuery({
    queryKey: ["revision", runId, revision.capa, revision.intento, revision.errores],
    queryFn: () => api.revision(runId),
  });

  let contenido: React.ReactNode;
  if (consulta.isPending) {
    contenido = <p className="text-sm text-muted-foreground">Cargando el artefacto…</p>;
  } else if (consulta.error) {
    contenido = <p className="text-sm text-destructive">{consulta.error.message}</p>;
  } else if (!consulta.data.artefacto) {
    contenido = <p className="text-sm text-muted-foreground">No hay artefacto que revisar.</p>;
  } else {
    contenido = (
      <Formulario
        runId={runId}
        revision={revision}
        artefacto={consulta.data.artefacto}
        original={consulta.data.original ?? null}
      />
    );
  }

  return (
    // Sin `overflow-hidden`: la barra de decisión es `sticky` y lo necesita.
    <Card
      style={estiloCapa(revision.capa)}
      className="overflow-visible border-t-4 border-t-estado-aviso ring-1 ring-estado-aviso/40"
    >
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          <UserRoundCheck className="size-4 text-estado-aviso-texto" aria-hidden />
          Tu revisión · {PRESENTACION_CAPAS[revision.capa].nombre}
          {revision.regeneraciones > 0 && (
            <span className="text-xs font-normal text-muted-foreground">
              regenerada {revision.regeneraciones} {revision.regeneraciones === 1 ? "vez" : "veces"}
            </span>
          )}
        </CardTitle>
        <CardDescription>{GUIA[revision.capa]}</CardDescription>
      </CardHeader>
      <CardContent>{contenido}</CardContent>
    </Card>
  );
}

function Formulario({
  runId,
  revision,
  artefacto,
  original,
}: {
  runId: string;
  revision: RevisionEnCurso;
  artefacto: Record<string, unknown>;
  original: Record<string, unknown> | null;
}) {
  const clienteConsultas = useQueryClient();
  const { publicarBorrador, decisionesRef, propuesta } = useRevision();
  const inicial = useMemo(() => JSON.stringify(artefacto, null, 2), [artefacto]);
  const [texto, setTexto] = useState(inicial);
  const edicion = analizarEdicion(inicial, texto);

  const decidir = useMutation({
    mutationFn: (peticion: PeticionRevision) => api.decidirRevision(runId, peticion),
    onSuccess: () => {
      clienteConsultas.invalidateQueries({ queryKey: ["ejecucion", runId] });
      // La decision queda narrada en el chat unico (M6f).
      clienteConsultas.invalidateQueries({ queryKey: claveChatUnico(runId) });
    },
  });

  // En el código la edición no sirve de partida: el candidato es el ensamblaje de las
  // plantillas con los cuerpos que escribe el modelo, no la salida del modelo.
  const partirDeEdicion = edicion.cambiado && revision.capa !== "CODE";
  const ocupado = decidir.isPending || decidir.isSuccess;
  const erroresEnvio = decidir.error ? erroresDeRevision(decidir.error) : null;
  // M6a: seguir con un negocio fuera del alcance lo decide el usuario, y queda en la traza.
  const fueraDeAlcance =
    revision.capa === "REQUISITOS" ? negocioFueraDeAlcance(edicion.objeto ?? artefacto) : null;
  const [aceptaFuera, setAceptaFuera] = useState(false);
  const bloqueadaPorAlcance = fueraDeAlcance !== null && !aceptaFuera;
  const acepta_fuera_de_alcance = fueraDeAlcance !== null && aceptaFuera;

  const aprobar = () =>
    edicion.cambiado
      ? decidir.mutate({ decision: "editar", artefacto: edicion.objeto, acepta_fuera_de_alcance })
      : decidir.mutate({ decision: "aprobar", acepta_fuera_de_alcance });

  const regenerar = (comentario: string | null) =>
    decidir.mutate({
      decision: "regenerar",
      comentario,
      acepta_fuera_de_alcance: false,
      // El agente parte de la versión del revisor y ajusta lo demás.
      ...(partirDeEdicion && edicion.objeto ? { artefacto: edicion.objeto } : {}),
    });

  // M6f: el chat único lee el borrador (para saber si una propuesta ya está aplicada) y
  // confirma sus acciones con estas mismas decisiones.
  const borrador = edicion.objeto;
  useEffect(() => {
    publicarBorrador(borrador);
    // `borrador` se deriva de `texto`: basta con observarlo.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [texto, publicarBorrador]);
  useEffect(() => {
    decisionesRef.current = {
      capa: revision.capa,
      aprobar,
      regenerar: (comentario) => regenerar(comentario || null),
      bloqueo: bloqueadaPorAlcance
        ? "Confirma en el panel de revisión que quieres continuar fuera del alcance."
        : edicion.cambiado && !edicion.objeto
          ? "Tu borrador no es válido."
          : null,
      ocupado,
    };
  });
  useEffect(
    () => () => {
      decisionesRef.current = null;
      publicarBorrador(null);
    },
    [decisionesRef, publicarBorrador],
  );
  // Una propuesta del chat aplicada al borrador: se ve en «Revisar» y en «Cambios». Solo
  // las que llegan después de montar: una de la capa anterior no es para esta.
  const vista = useRef(propuesta?.numero ?? 0);
  useEffect(() => {
    if (propuesta && propuesta.numero > vista.current) {
      vista.current = propuesta.numero;
      setTexto(JSON.stringify(propuesta.valor, null, 2));
    }
  }, [propuesta]);

  const etiquetaAprobar = edicion.cambiado
    ? revision.capa === "ARQ"
      ? "Aprobar mi elección"
      : revision.capa === "REQUISITOS"
        ? "Aprobar la lista con mis cambios"
        : "Aprobar con mis cambios"
    : revision.capa === "ARQ"
      ? "Aceptar la recomendación"
      : revision.capa === "REQUISITOS"
        ? "Aprobar la lista y modelar el negocio"
        : "Aprobar y continuar";

  return (
    <div className="flex flex-col gap-4">
      {revision.errores && (
        <Errores titulo="La última edición no superó el Micro-QA" texto={revision.errores} />
      )}

      {revision.reparacion && (
        <div role="status" className="flex items-start gap-2 rounded-lg border border-estado-aviso/50 bg-estado-aviso/10 p-3 text-sm">
          <Wrench className="mt-0.5 size-4 shrink-0 text-estado-aviso-texto" aria-hidden />
          <p>
            <strong>La Macro-QA devolvió cuerpos al agente de código.</strong> En la ronda {revision.reparacion.ronda},{" "}
            {revision.reparacion.conformes} de {revision.reparacion.rutas} rutas respondieron lo esperado; fallaron{" "}
            {revision.reparacion.operaciones.join(", ")}. El agente los rehízo: revísalos antes de volver a probar el
            sistema.
          </p>
        </div>
      )}

      {fueraDeAlcance && (
        <AvisoFueraDeAlcance alcance={fueraDeAlcance} acepta={aceptaFuera} onAceptar={setAceptaFuera} />
      )}

      <Tabs defaultValue="vista">
        <TabsList className="h-auto flex-wrap">
          <TabsTrigger value="vista">Revisar</TabsTrigger>
          <TabsTrigger value="cambios" disabled={!edicion.cambiado && !original}>
            Cambios{edicion.cambiado ? " •" : ""}
          </TabsTrigger>
        </TabsList>

        <TabsContent value="vista" className="pt-2">
          <VistaCapa
            capa={revision.capa}
            // La vista muestra la edición en curso: el borrador es uno solo, lo edite el
            // revisor aquí o lo proponga el chat.
            datos={edicion.objeto ?? artefacto}
            onCambio={(nuevo) => setTexto(JSON.stringify(nuevo, null, 2))}
          />
        </TabsContent>

        <TabsContent value="cambios" className="pt-2">
          <p className="mb-2 text-xs text-muted-foreground">
            {edicion.cambiado
              ? "Izquierda: artefacto vigente. Derecha: tu borrador."
              : "Izquierda: lo que generó el pipeline. Derecha: la edición ya aprobada."}
          </p>
          <DiffPrompts
            antes={edicion.cambiado ? inicial : JSON.stringify(original, null, 2)}
            despues={texto}
          />
        </TabsContent>
      </Tabs>

      {erroresEnvio && <Errores titulo={erroresEnvio.titulo} texto={erroresEnvio.detalle} />}

      {/* La decisión, fija al pie de la pantalla mientras se recorre el artefacto. */}
      <div className="sticky bottom-0 z-20 -mx-4 -mb-4 flex flex-col gap-3 rounded-b-xl border-t bg-card/95 px-4 py-3 shadow-[0_-8px_16px_-12px_rgb(0_0_0/0.4)] backdrop-blur">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <EstadoEdicion
            cambiado={edicion.cambiado}
            invalido={Boolean(edicion.error)}
            onDescartar={() => setTexto(inicial)}
          />
          <div className="ml-auto flex flex-wrap items-center gap-2">
            {decidir.isSuccess && <Enviada />}
            <span className="hidden items-center gap-1 text-xs text-muted-foreground sm:flex">
              <MessageCircle className="size-3.5" aria-hidden /> Cambios y regenerar: en el chat
            </span>
            <Button
              disabled={(edicion.cambiado && !edicion.objeto) || ocupado || bloqueadaPorAlcance}
              title={bloqueadaPorAlcance ? "Confirma arriba que quieres continuar fuera del alcance" : undefined}
              onClick={aprobar}
            >
              {etiquetaAprobar}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}

function EstadoEdicion({
  cambiado,
  invalido,
  onDescartar,
}: {
  cambiado: boolean;
  invalido: boolean;
  onDescartar: () => void;
}) {
  if (!cambiado)
    return <span className="text-sm text-muted-foreground">Sin cambios: apruebas lo que generó el agente.</span>;
  return (
    <span className={cn("flex items-center gap-2 text-sm", invalido ? "text-destructive" : "text-estado-aviso-texto")}>
      <span className="size-2 rounded-full bg-current" aria-hidden />
      {invalido ? "Tu borrador no es válido" : "Tienes cambios sin aprobar"}
      <Button variant="ghost" size="xs" onClick={onDescartar}>
        Descartar
      </Button>
    </span>
  );
}

function Enviada() {
  return <span className="text-sm text-muted-foreground">Decisión enviada; reanudando…</span>;
}

/** El agente juzgó que el negocio no es de gestión comercial: el usuario decide si sigue (M6a). */
function AvisoFueraDeAlcance({
  alcance,
  acepta,
  onAceptar,
}: {
  alcance: AlcanceNegocio;
  acepta: boolean;
  onAceptar: (valor: boolean) => void;
}) {
  return (
    <div role="alert" className="rounded-lg border border-estado-aviso/60 bg-estado-aviso/10 p-3 text-sm">
      <p className="flex items-center gap-1.5 font-medium text-estado-aviso-texto">
        <TriangleAlert className="size-4" aria-hidden />
        Este negocio queda fuera del alcance del sistema ({alcance.actividad})
      </p>
      {alcance.motivo && <p className="mt-1">{alcance.motivo}</p>}
      <p className="mt-1 text-muted-foreground">
        El sistema genera aplicaciones de gestión comercial (ventas, inventario, compras, facturas y
        reportes). Puedes continuar, pero el resultado no está garantizado y la decisión queda
        registrada en la ejecución.
      </p>
      <div className="mt-2 flex items-center gap-2">
        <Checkbox id="acepta-fuera-de-alcance" checked={acepta} onCheckedChange={(valor) => onAceptar(valor)} />
        <Label htmlFor="acepta-fuera-de-alcance" className="font-normal">
          Entiendo y quiero continuar de todos modos
        </Label>
      </div>
    </div>
  );
}

function Errores({ titulo, texto }: { titulo: string; texto: string }) {
  return (
    <div className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm">
      <p className="font-medium text-destructive">{titulo}</p>
      <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap font-mono text-xs">{texto}</pre>
    </div>
  );
}
