"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Background,
  BaseEdge,
  Controls,
  EdgeLabelRenderer,
  getSmoothStepPath,
  Handle,
  MarkerType,
  Panel,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useNodesState,
  useReactFlow,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  Bot,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  CircleX,
  Container,
  Flag,
  GraduationCap,
  LayoutGrid,
  LoaderCircle,
  Maximize2,
  Minimize2,
  ShieldCheck,
  Signpost,
  TextCursorInput,
  UserRoundCheck,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { api, type Tono } from "@/lib/api";
import { estiloCapa, PRESENTACION_CAPAS } from "@/lib/capas";
import { CAPAS, type Capa, type InfoCapa } from "@/lib/eventos";
import { usePreferencia } from "@/lib/preferencias";
import {
  acomodarPipeline,
  type Bloque,
  MEDIDAS,
  MEDIDAS_COMPACTAS,
  type Carril,
  type GrafoBackend,
  HIJO,
  interpretarGrafo,
  type ModeloPipeline,
  nodoDeCapa,
  pasosExplicacion,
  posicionHijo,
  type Rol,
  type TipoArista,
  type TipoBloque,
} from "@/lib/grafo-pipeline";
import { cn } from "@/lib/utils";

import { EstadoCapa, MetricasCapa, TRAZO_TONO } from "./estado-capa";

// --------------------------------------------------------------------------
// Nodos
// --------------------------------------------------------------------------

type DatosVisuales = {
  atenuado: boolean;
  enfocado: boolean;
};

type NodoGrupo = Node<
  DatosVisuales & { capa: Capa; info: InfoCapa; seleccionado: boolean; compacto: boolean },
  "grupo"
>;
type NodoHijo = Node<DatosVisuales & { capa: Capa; rol: Rol; activo: boolean; nombre: string }, "hijo">;
type NodoEspecial = Node<DatosVisuales & { tipo: TipoBloque; nombre: string; alcanzado: boolean }, "especial">;

/** Conector invisible: el grafo no se edita, solo se lee y se reacomoda. */
const CONECTOR = "!size-1.5 !min-w-0 !border-0 !bg-transparent";

function NodoGrupoComponente({ data }: NodeProps<NodoGrupo>) {
  const { capa, info, seleccionado, atenuado, enfocado, compacto } = data;
  const p = PRESENTACION_CAPAS[capa];
  const decision = p.familia === "decision";
  if (compacto) return <NodoGrupoCompacto {...data} />;
  return (
    <div
      style={estiloCapa(capa)}
      className={cn(
        "relative h-full w-full rounded-xl border-2 shadow-sm transition-opacity",
        decision ? "border-dashed border-decision/60 bg-decision/5" : "border-(--capa)/60 bg-card",
        info.estado === "en_revision" && "ring-4 ring-estado-aviso/50",
        seleccionado && "ring-4 ring-foreground/30",
        enfocado && "ring-4 ring-(--capa)/50",
        atenuado && "opacity-30",
      )}
    >
      <div
        className={cn(
          "flex flex-col gap-0.5 rounded-t-[10px] px-3 pt-2 pb-1.5",
          decision ? "bg-decision/10" : "bg-(--capa)/10",
        )}
      >
        <span className="flex items-center gap-2 text-sm font-semibold">
          {decision ? (
            <Signpost className="size-4 shrink-0 text-decision" aria-hidden />
          ) : (
            <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-(--capa) text-[11px] text-white tabular-nums">
              {p.paso}
            </span>
          )}
          <span className="truncate text-[15px]">{p.nombre}</span>
          {decision && (
            <span className="ml-auto rounded-sm bg-decision/15 px-1 text-[10px] font-medium tracking-wide text-decision-texto uppercase">
              decisión
            </span>
          )}
        </span>
        <span className="flex items-center gap-2">
          <EstadoCapa info={info} className="text-[11px]" />
          <MetricasCapa info={info} className="ml-auto text-[11px]" />
        </span>
      </div>
      <Handle type="target" position={Position.Left} id="izq" className={CONECTOR} />
      <Handle type="source" position={Position.Right} id="der" className={CONECTOR} />
      <Handle type="source" position={Position.Top} id="arriba-s" className={CONECTOR} style={{ left: "75%" }} />
      <Handle type="target" position={Position.Top} id="arriba-t" className={CONECTOR} style={{ left: "25%" }} />
      <Handle type="target" position={Position.Bottom} id="abajo-t" className={CONECTOR} style={{ left: "25%" }} />
      <Handle type="source" position={Position.Bottom} id="abajo-s" className={CONECTOR} style={{ left: "75%" }} />
      <Handle type="source" position={Position.Bottom} id="aborto" className={CONECTOR} />
    </div>
  );
}

/**
 * La capa en el grafo compacto: nombre corto y estado, legibles a la escala de la página.
 * Los intentos y los tokens van en el título; el agente y el Micro-QA, al ampliar.
 */
function NodoGrupoCompacto({ capa, info, seleccionado, atenuado, enfocado }: NodoGrupo["data"]) {
  const p = PRESENTACION_CAPAS[capa];
  const decision = p.familia === "decision";
  const detalle = info.intentos
    ? `${p.nombre} · intento ${info.intentos}${info.tokens ? ` · ${info.tokens.toLocaleString("es")} tokens` : ""}`
    : p.nombre;
  return (
    <div
      // Fondo opaco: las aristas que pasan por detrás no se ven a través del bloque.
      style={{
        ...estiloCapa(capa),
        background: `color-mix(in oklab, ${decision ? "var(--decision)" : "var(--capa)"} 10%, var(--card))`,
      }}
      title={`${detalle}. Pulsa para abrir su artefacto.`}
      className={cn(
        "relative flex h-full w-full cursor-pointer flex-col justify-center gap-0.5 rounded-xl border-2 px-2.5 shadow-sm transition-[opacity,box-shadow] hover:shadow-md",
        decision ? "border-dashed border-decision/60" : "border-(--capa)/60",
        info.estado === "en_revision" && "ring-4 ring-estado-aviso/50",
        seleccionado && "ring-4 ring-foreground/30",
        enfocado && "ring-4 ring-(--capa)/50",
        atenuado && "opacity-30",
      )}
    >
      <span className="flex items-center gap-1.5 text-[15px] font-semibold">
        {decision ? (
          <Signpost className="size-4 shrink-0 text-decision" aria-hidden />
        ) : (
          <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-(--capa) text-[11px] text-white tabular-nums">
            {p.paso}
          </span>
        )}
        <span className="truncate">{p.corto}</span>
      </span>
      <EstadoCapa info={info} className="text-[13px]" />
      <Handle type="target" position={Position.Left} id="izq" className={CONECTOR} />
      <Handle type="source" position={Position.Right} id="der" className={CONECTOR} />
      <Handle type="source" position={Position.Top} id="arriba-s" className={CONECTOR} style={{ left: "75%" }} />
      <Handle type="target" position={Position.Top} id="arriba-t" className={CONECTOR} style={{ left: "25%" }} />
      <Handle type="target" position={Position.Bottom} id="abajo-t" className={CONECTOR} style={{ left: "25%" }} />
      <Handle type="source" position={Position.Bottom} id="abajo-s" className={CONECTOR} style={{ left: "75%" }} />
      <Handle type="source" position={Position.Bottom} id="aborto" className={CONECTOR} />
    </div>
  );
}

function NodoHijoComponente({ data }: NodeProps<NodoHijo>) {
  const { rol, activo, nombre, capa } = data;
  const Icono = activo ? LoaderCircle : rol === "qa" ? ShieldCheck : capa === "DOCKER" ? Container : Bot;
  return (
    <div
      title={`${capa.toLowerCase()}_${rol}`}
      className={cn(
        "flex h-full w-full items-center gap-1.5 rounded-lg border bg-background px-2 text-xs font-medium whitespace-nowrap",
        activo && "border-estado-activo bg-estado-activo/10 ring-2 ring-estado-activo/40",
      )}
    >
      <Icono
        aria-hidden
        className={cn(
          "size-4 shrink-0",
          activo ? "text-estado-activo motion-safe:animate-spin" : "text-muted-foreground",
        )}
      />
      {nombre}
      <Handle type="target" position={Position.Left} id="izq" className={CONECTOR} />
      <Handle type="source" position={Position.Right} id="der" className={CONECTOR} />
      <Handle type="source" position={Position.Bottom} id="abajo-s" className={CONECTOR} />
      <Handle type="target" position={Position.Bottom} id="abajo-t" className={CONECTOR} />
    </div>
  );
}

const ESPECIAL: Record<TipoBloque, { icono: React.ElementType; tono: Tono }> = {
  inicio: { icono: TextCursorInput, tono: "exito" },
  fin: { icono: Flag, tono: "neutro" },
  finalizar: { icono: CircleCheck, tono: "exito" },
  abortar: { icono: CircleX, tono: "error" },
  otro: { icono: Bot, tono: "neutro" },
  capa: { icono: Bot, tono: "neutro" },
};

function NodoEspecialComponente({ data }: NodeProps<NodoEspecial>) {
  const { tipo, nombre, alcanzado, atenuado, enfocado } = data;
  const { icono: Icono, tono } = ESPECIAL[tipo];
  return (
    <div
      title={nombre}
      style={alcanzado ? { borderColor: TRAZO_TONO[tono], color: TRAZO_TONO[tono] } : undefined}
      className={cn(
        "flex h-full w-full items-center justify-center gap-1.5 border-2 bg-card text-xs font-medium text-muted-foreground transition-opacity",
        tipo === "fin" ? "rounded-full" : "rounded-full px-3",
        alcanzado && "font-semibold",
        enfocado && "ring-4 ring-ring/40",
        atenuado && "opacity-30",
      )}
    >
      <Icono className="size-4 shrink-0" aria-hidden />
      {tipo !== "fin" && nombre}
      <Handle type="target" position={Position.Left} id="izq" className={CONECTOR} />
      <Handle type="source" position={Position.Right} id="der" className={CONECTOR} />
      <Handle type="target" position={Position.Top} id="arriba-t" className={CONECTOR} />
      <Handle type="target" position={Position.Bottom} id="abajo-t" className={CONECTOR} />
    </div>
  );
}

const TIPOS_DE_NODO = {
  grupo: NodoGrupoComponente,
  hijo: NodoHijoComponente,
  especial: NodoEspecialComponente,
};

// --------------------------------------------------------------------------
// Aristas
// --------------------------------------------------------------------------

type AristaFlujo = Edge<{ tipo: TipoArista; etiqueta?: string; revision?: boolean; tono: Tono }, "flujo">;

function AristaFlujoComponente({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  markerEnd,
  style,
  data,
}: EdgeProps<AristaFlujo>) {
  const [ruta, x, y] = getSmoothStepPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
    borderRadius: 12,
    offset: data?.tipo === "reparar" ? 18 : 24,
  });
  const tono = data?.tono ?? "neutro";
  return (
    <>
      <BaseEdge id={id} path={ruta} markerEnd={markerEnd} style={style} />
      {(data?.etiqueta || data?.revision) && (
        <EdgeLabelRenderer>
          <div
            className="nodrag nopan pointer-events-none absolute flex items-center gap-1 rounded-md border bg-background px-1.5 py-0.5 text-[10px] font-medium"
            style={{
              transform: `translate(-50%, -50%) translate(${x}px, ${y}px)`,
              color: tono === "neutro" ? "var(--muted-foreground)" : TRAZO_TONO[tono],
              opacity: style?.opacity,
            }}
          >
            {data.revision && <UserRoundCheck className="size-3" aria-label="revisión humana" />}
            {data.etiqueta}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

const TIPOS_DE_ARISTA = { flujo: AristaFlujoComponente };

// --------------------------------------------------------------------------
// Construcción del lienzo
// --------------------------------------------------------------------------

const NOMBRE_ESPECIAL: Record<string, string> = {
  __start__: "Texto NL",
  __end__: "Fin",
  finalizar: "Finalizar",
  abortar: "Abortar",
};

function nombreHijo(capa: Capa, rol: Rol): string {
  if (capa === "DOCKER") return rol === "qa" ? "Macro-QA" : "Construir";
  return rol === "qa" ? "Micro-QA" : "Agente";
}

interface Vivo {
  capas: Record<Capa, InfoCapa>;
  nodoActivo: string | null;
  seleccionada?: string;
  enfocado: string | null;
  compacto: boolean;
}

/** Nodos del lienzo en su posición calculada; los grupos antes que sus hijos. */
function construirNodos(modelo: ModeloPipeline, vivo: Vivo): Node[] {
  const cajas = acomodarPipeline(modelo, vivo.compacto ? MEDIDAS_COMPACTAS : MEDIDAS);
  const nodos: Node[] = [];
  for (const bloque of modelo.bloques) {
    const caja = cajas.get(bloque.id);
    if (!caja) continue; // en compacto, los bloques que no son capas

    const visual = {
      enfocado: vivo.enfocado === bloque.id,
      atenuado: vivo.enfocado !== null && vivo.enfocado !== bloque.id,
    };
    if (bloque.tipo === "capa" && bloque.capa) {
      const capa = bloque.capa;
      nodos.push({
        id: bloque.id,
        type: "grupo",
        position: { x: caja.x, y: caja.y },
        style: { width: caja.ancho, height: caja.alto },
        data: {
          ...visual,
          capa,
          info: vivo.capas[capa],
          seleccionado: vivo.seleccionada === capa,
          compacto: vivo.compacto,
        },
      });
      // En compacto la capa es un solo bloque: el agente y el Micro-QA se ven al ampliar.
      if (vivo.compacto) continue;
      for (const nodo of bloque.nodos) {
        const rol = nodoDeCapa(nodo)!.rol;
        nodos.push({
          id: nodo,
          type: "hijo",
          parentId: bloque.id,
          extent: "parent",
          position: posicionHijo(rol),
          style: { width: HIJO.ancho, height: HIJO.alto },
          // Los hijos dejan pasar el puntero: se arrastra y se pulsa el bloque entero.
          className: "!pointer-events-none",
          draggable: false,
          selectable: false,
          focusable: false,
          data: { ...visual, capa, rol, activo: vivo.nodoActivo === nodo, nombre: nombreHijo(capa, rol) },
        });
      }
    } else {
      nodos.push({
        id: bloque.id,
        type: "especial",
        position: { x: caja.x, y: caja.y },
        style: { width: caja.ancho, height: caja.alto },
        data: {
          ...visual,
          tipo: bloque.tipo,
          nombre: NOMBRE_ESPECIAL[bloque.id] ?? bloque.id,
          alcanzado: alcanzado(bloque, vivo.capas),
        },
      });
    }
  }
  return nodos;
}

function alcanzado(bloque: Bloque, capas: Record<Capa, InfoCapa>): boolean {
  if (bloque.tipo === "inicio") return true;
  if (bloque.tipo === "finalizar") return capas.DOCKER.estado === "aprobada";
  if (bloque.tipo === "abortar") return CAPAS.some((c) => capas[c].estado === "abortada");
  return false;
}

/** Conectores de una arista entre bloques, según el carril de cada extremo. */
function conectores(origen: Carril, destino: Carril): [string, string] {
  if (origen === "principal" && destino === "decision") return ["arriba-s", "abajo-t"];
  if (origen === "decision" && destino === "principal") return ["abajo-s", "arriba-t"];
  return ["der", "izq"];
}

function construirAristas(
  modelo: ModeloPipeline,
  vivo: Vivo,
  humana: boolean,
  mostrarAborto: boolean,
): AristaFlujo[] {
  const bloque = new Map(modelo.bloques.map((b) => [b.id, b]));
  const capaDe = (id: string) => bloque.get(id)?.capa;
  const hayAborto = CAPAS.some((c) => vivo.capas[c].estado === "abortada");
  const verAborto = mostrarAborto || vivo.enfocado === "abortar";

  const aristas: AristaFlujo[] = [];
  for (const a of modelo.aristas) {
    const capa = capaDe(a.bloqueOrigen);
    const info = capa ? vivo.capas[capa] : undefined;
    let arista: Omit<AristaFlujo, "id" | "type" | "markerEnd"> | null = null;

    // En compacto no hay nodos internos ni bloques de inicio, fin o aborto.
    if (
      vivo.compacto &&
      (a.tipo === "interna" ||
        a.tipo === "reparar" ||
        bloque.get(a.bloqueOrigen)?.tipo !== "capa" ||
        bloque.get(a.bloqueDestino)?.tipo !== "capa")
    )
      continue;
    if (a.tipo === "interna" || a.tipo === "reparar") {
      const reparaciones = Math.max((info?.intentos ?? 0) - 1, 0);
      arista =
        a.tipo === "interna"
          ? {
              source: a.origen,
              target: a.destino,
              sourceHandle: "der",
              targetHandle: "izq",
              animated: vivo.nodoActivo === a.destino,
              data: { tipo: a.tipo, tono: info?.estado === "aprobada" ? "exito" : "neutro" },
            }
          : {
              source: a.origen,
              target: a.destino,
              sourceHandle: "abajo-s",
              targetHandle: "abajo-t",
              animated: info?.estado === "rechazada",
              data: {
                tipo: a.tipo,
                tono: reparaciones > 0 ? "aviso" : "neutro",
                etiqueta: reparaciones > 0 ? `reparó ×${reparaciones}` : "reparar",
              },
            };
    } else if (a.tipo === "abortar") {
      const abortadaAqui = info?.estado === "abortada" || (a.bloqueOrigen === "abortar" && hayAborto);
      if (verAborto || abortadaAqui) {
        arista = {
          source: a.bloqueOrigen,
          target: a.bloqueDestino,
          sourceHandle: bloque.get(a.bloqueOrigen)?.tipo === "capa" ? "aborto" : "der",
          targetHandle: a.bloqueDestino === "abortar" ? "arriba-t" : "abajo-t",
          data: { tipo: a.tipo, tono: abortadaAqui ? "error" : "neutro" },
        };
      }
    } else {
      const [sourceHandle, targetHandle] = conectores(
        bloque.get(a.bloqueOrigen)!.carril,
        bloque.get(a.bloqueDestino)!.carril,
      );
      const destino = capaDe(a.bloqueDestino);
      const recorrida =
        info?.estado === "aprobada" ||
        (bloque.get(a.bloqueOrigen)?.tipo === "inicio" && vivo.capas.REQUISITOS.estado !== "pendiente");
      arista = {
        source: a.bloqueOrigen,
        target: a.bloqueDestino,
        sourceHandle,
        targetHandle,
        animated: Boolean(destino && vivo.capas[destino].estado === "generando" && vivo.capas[destino].intentos <= 1),
        data: { tipo: a.tipo, tono: recorrida ? "exito" : "neutro", revision: humana && Boolean(capa) },
      };
    }
    if (!arista) continue;

    const tono = arista.data!.tono;
    const tocaEnfocado =
      vivo.enfocado === null || vivo.enfocado === a.bloqueOrigen || vivo.enfocado === a.bloqueDestino;
    aristas.push({
      ...arista,
      id: a.id,
      type: "flujo",
      // Las aristas internas de un bloque se pintan sobre el fondo del grupo.
      zIndex: a.tipo === "interna" || a.tipo === "reparar" ? 1 : 0,
      markerEnd: { type: MarkerType.ArrowClosed, width: 14, height: 14, color: TRAZO_TONO[tono] },
      style: {
        stroke: TRAZO_TONO[tono],
        strokeWidth: tono === "neutro" ? 1.5 : 2,
        ...(a.tipo === "reparar" || a.tipo === "abortar" ? { strokeDasharray: "5 4" } : {}),
        opacity: tocaEnfocado ? 1 : 0.2,
      },
    });
  }
  return aristas;
}

// --------------------------------------------------------------------------
// Componente
// --------------------------------------------------------------------------

/** Topología del grafo (`GET /graph`) en vivo, con el estado de la ejecución. */
export function GrafoPipeline(props: {
  nodoActivo: string | null;
  capas: Record<Capa, InfoCapa>;
  humana?: boolean;
  seleccionada?: string;
  onElegir?: (capa: Capa) => void;
  compacto?: boolean;
}) {
  const grafo = useQuery({ queryKey: ["grafo"], queryFn: api.grafo, staleTime: Infinity });

  if (grafo.error) return <p className="text-sm text-destructive">{grafo.error.message}</p>;
  if (!grafo.data) return <p className="text-sm text-muted-foreground">Cargando el grafo…</p>;
  return (
    <ReactFlowProvider>
      <Lienzo {...props} grafo={grafo.data} />
    </ReactFlowProvider>
  );
}

function sinMovimiento(): boolean {
  return typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function Lienzo({
  grafo,
  nodoActivo,
  capas,
  humana = false,
  seleccionada,
  onElegir,
  compacto = false,
}: {
  grafo: GrafoBackend;
  nodoActivo: string | null;
  capas: Record<Capa, InfoCapa>;
  humana?: boolean;
  seleccionada?: string;
  onElegir?: (capa: Capa) => void;
  compacto?: boolean;
}) {
  const flujo = useReactFlow();
  const [ampliado, setAmpliado] = usePreferencia("mda-grafo-ampliado");
  const contenedor = useRef<HTMLDivElement>(null);
  const modelo = useMemo(() => interpretarGrafo(grafo), [grafo]);
  const pasos = useMemo(() => pasosExplicacion(modelo, humana), [modelo, humana]);
  const [paso, setPaso] = useState<number | null>(null);
  const [mostrarAborto, setMostrarAborto] = useState(false);

  const enfocado = paso === null ? null : pasos[paso].bloque;
  // Ampliado se ve el grafo completo, con el agente y el Micro-QA de cada capa.
  const resumido = compacto && !ampliado;
  const vivo: Vivo = { capas, nodoActivo, seleccionada, enfocado, compacto: resumido };
  // En compacto no se acerca más allá del tamaño real: con pocas capas se vería enorme.
  const maxZoom = resumido ? 1.15 : undefined;

  const [inicial] = useState(() => construirNodos(modelo, vivo));
  const [nodos, setNodos, alCambiarNodos] = useNodesState<Node>(inicial);

  // El estado en vivo cambia los datos de cada nodo, no su posición: lo que el usuario
  // reacomodó a mano se respeta.
  useEffect(() => {
    setNodos((previos) => {
      const donde = new Map(previos.map((n) => [n.id, n.position]));
      const previo = new Map(previos.map((n) => [n.id, n]));
      // Se conserva lo que React Flow ya midió: sin medidas, `fitView` no sabe encuadrar.
      return construirNodos(modelo, { capas, nodoActivo, seleccionada, enfocado, compacto: resumido }).map((n) => ({
        ...previo.get(n.id),
        ...n,
        position: donde.get(n.id) ?? n.position,
      }));
    });
  }, [modelo, capas, nodoActivo, seleccionada, enfocado, resumido, setNodos]);

  // Al pasar de compacto a ampliado cambian los tamaños: se reacomoda todo.
  useEffect(() => {
    setNodos(construirNodos(modelo, { capas, nodoActivo, seleccionada, enfocado: null, compacto: resumido }));
    // Solo al cambiar de modo; el estado en vivo lo actualiza el efecto anterior.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resumido]);

  const aristas = useMemo(
    () =>
      construirAristas(
        modelo,
        { capas, nodoActivo, seleccionada, enfocado, compacto: resumido },
        humana,
        mostrarAborto,
      ),
    [modelo, capas, nodoActivo, seleccionada, enfocado, resumido, humana, mostrarAborto],
  );

  // En el recorrido, la vista se acerca al bloque que se explica.
  useEffect(() => {
    const duration = sinMovimiento() ? 0 : 400;
    const cuadro = requestAnimationFrame(() => {
      if (enfocado) flujo.fitView({ nodes: [{ id: enfocado }], duration, padding: 1, maxZoom: 1.2 });
      else flujo.fitView({ duration, padding: 0.06, maxZoom });
    });
    return () => cancelAnimationFrame(cuadro);
  }, [enfocado, flujo, maxZoom]);

  // Al cambiar el ancho (se pliega la barra lateral, se amplía el grafo), se vuelve a
  // encuadrar; durante el recorrido manda el bloque que se explica.
  useEffect(() => {
    const elemento = contenedor.current;
    if (!elemento || typeof ResizeObserver === "undefined") return;
    let cuadro = 0;
    const observador = new ResizeObserver(() => {
      cancelAnimationFrame(cuadro);
      cuadro = requestAnimationFrame(() => {
        if (!enfocado) flujo.fitView({ duration: 0, padding: 0.06, maxZoom });
      });
    });
    observador.observe(elemento);
    return () => {
      cancelAnimationFrame(cuadro);
      observador.disconnect();
    };
  }, [enfocado, flujo, maxZoom]);

  const reacomodar = () => {
    setNodos(construirNodos(modelo, vivo));
    requestAnimationFrame(() => flujo.fitView({ duration: sinMovimiento() ? 0 : 300, padding: 0.06, maxZoom }));
  };

  return (
    <div className="flex flex-col gap-2">
      <div
        ref={contenedor}
        className={cn(
          "rounded-lg border bg-card transition-[height]",
          !compacto ? "h-104" : ampliado ? "h-[30rem]" : "h-52 sm:h-56",
        )}
      >
        <ReactFlow
          nodes={nodos}
          edges={aristas}
          onNodesChange={alCambiarNodos}
          nodeTypes={TIPOS_DE_NODO}
          edgeTypes={TIPOS_DE_ARISTA}
          fitView
          fitViewOptions={{ padding: 0.06, maxZoom }}
          minZoom={0.2}
          maxZoom={1.6}
          nodesConnectable={false}
          elevateNodesOnSelect={false}
          onNodeClick={(_, n) => {
            const capa = n.type === "grupo" ? (n.id as Capa) : undefined;
            if (capa && onElegir) onElegir(capa);
          }}
          proOptions={{ hideAttribution: true }}
          aria-label="Grafo del pipeline"
        >
          <Background gap={20} />
          {/* En compacto los controles taparían la primera capa: se amplía o se usa la rueda. */}
          {!resumido && <Controls showInteractive={false} />}
          {/* En compacto, solo iconos (con su nombre en el título) para no tapar las decisiones. */}
          <Panel position="top-right" className="flex flex-wrap gap-1.5">
            <Button
              size={resumido ? "icon-sm" : "sm"}
              variant={paso !== null ? "default" : "outline"}
              onClick={() => {
                // El recorrido pasa por el inicio, el fin y el aborto: se ve en el grafo completo.
                if (paso === null && resumido) setAmpliado(true);
                setPaso(paso === null ? 0 : null);
              }}
              title="Explicar el flujo"
              aria-label="Explicar el flujo"
            >
              <GraduationCap className="size-4" /> {!resumido && "Explicar el flujo"}
            </Button>
            {!resumido && (
              <Button
                size="sm"
                variant={mostrarAborto ? "default" : "outline"}
                aria-pressed={mostrarAborto}
                onClick={() => setMostrarAborto((v) => !v)}
              >
                <CircleX className="size-4" /> Caminos de aborto
              </Button>
            )}
            <Button
              size={resumido ? "icon-sm" : "sm"}
              variant="outline"
              onClick={reacomodar}
              title="Reacomodar"
              aria-label="Reacomodar"
            >
              <LayoutGrid className="size-4" /> {!resumido && "Reacomodar"}
            </Button>
            {compacto && (
              <Button
                size={resumido ? "icon-sm" : "sm"}
                variant="outline"
                aria-pressed={ampliado}
                onClick={() => setAmpliado(!ampliado)}
                title={ampliado ? "Reducir el grafo" : "Ampliar el grafo"}
                aria-label={ampliado ? "Reducir el grafo" : "Ampliar el grafo"}
              >
                {ampliado ? <Minimize2 className="size-4" /> : <Maximize2 className="size-4" />}
                {!resumido && (ampliado ? "Reducir" : "Ampliar")}
              </Button>
            )}
          </Panel>
          {paso !== null && (
            <Panel position="top-left" className="w-80 rounded-lg border bg-card p-3 shadow-md">
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted-foreground tabular-nums">
                  Paso {paso + 1} de {pasos.length}
                </span>
                <Button
                  size="icon-xs"
                  variant="ghost"
                  className="ml-auto"
                  aria-label="Cerrar la explicación"
                  onClick={() => setPaso(null)}
                >
                  <X />
                </Button>
              </div>
              <p className="mt-1 text-sm font-semibold">{pasos[paso].titulo}</p>
              <p className="mt-1 text-sm leading-relaxed text-muted-foreground" aria-live="polite">
                {pasos[paso].texto}
              </p>
              <div className="mt-3 flex items-center justify-between">
                <Button size="sm" variant="outline" disabled={paso === 0} onClick={() => setPaso(paso - 1)}>
                  <ChevronLeft className="size-4" /> Anterior
                </Button>
                <Button
                  size="sm"
                  onClick={() => setPaso(paso + 1 < pasos.length ? paso + 1 : null)}
                >
                  {paso + 1 < pasos.length ? (
                    <>
                      Siguiente <ChevronRight className="size-4" />
                    </>
                  ) : (
                    "Terminar"
                  )}
                </Button>
              </div>
            </Panel>
          )}
        </ReactFlow>
      </div>
      <Leyenda humana={humana} clicable={Boolean(onElegir)} />
    </div>
  );
}

function Leyenda({ humana, clicable }: { humana: boolean; clicable: boolean }) {
  const linea = (color: string, discontinua = false) => (
    <svg width="22" height="8" aria-hidden className="shrink-0">
      <line x1="0" y1="4" x2="22" y2="4" stroke={color} strokeWidth="2" strokeDasharray={discontinua ? "4 3" : undefined} />
    </svg>
  );
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
      <span className="flex items-center gap-1.5">
        <span className="size-3 rounded-sm border-2 border-capa-pim/60 bg-capa-pim/10" aria-hidden /> capa MDA
      </span>
      <span className="flex items-center gap-1.5">
        <span className="size-3 rounded-sm border-2 border-dashed border-decision/60 bg-decision/10" aria-hidden />
        agente de decisión
      </span>
      <span className="flex items-center gap-1">
        <Bot className="size-3.5" aria-hidden /> genera · <ShieldCheck className="size-3.5" aria-hidden /> valida
      </span>
      <span className="flex items-center gap-1.5">{linea("var(--estado-exito)")} recorrido</span>
      <span className="flex items-center gap-1.5">{linea("var(--estado-aviso)", true)} reparación</span>
      {humana && (
        <span className="flex items-center gap-1">
          <UserRoundCheck className="size-3.5" aria-hidden /> pausa para tu revisión
        </span>
      )}
      <span>
        Arrastra los bloques para reacomodarlos{clicable ? "; pulsa uno para abrir su artefacto" : ""}.
      </span>
    </div>
  );
}
