"use client";

import {
  BaseEdge,
  ControlButton,
  Controls,
  EdgeLabelRenderer,
  getBezierPath,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
  Panel,
  useNodesState,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Maximize2, Minimize2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { acomodar, ALTO_CABECERA, ALTO_FILA, ANCHO_CAJA, type Posicion } from "@/lib/layout";
import type { Caja, Clave, Grafo } from "@/lib/modelo-visual";
import { cn } from "@/lib/utils";

type NodoCaja = Node<
  { caja: Caja; variante: "entidad" | "tabla"; editable: boolean; seleccionada: boolean },
  "caja"
>;

/** Id del marcador SVG del rombo de composición (UML), definido una vez por diagrama. */
const ROMBO = "uml-composicion";

/** Conector invisible al leer; al editar, un punto que invita a arrastrar. */
function claseConector(visible: boolean): string {
  return visible
    ? "!size-2.5 !border-2 !border-background !bg-primary opacity-40 transition-opacity group-hover:opacity-100"
    : "opacity-0";
}

const TONO_CLAVE: Record<Exclude<Clave, "ID">, string> = {
  PK: "text-amber-600 dark:text-amber-400",
  FK: "text-blue-600 dark:text-blue-400",
};

/** Clase UML de una entidad del PIM o una tabla del PSM, con conectores por atributo. */
function NodoCajaComponente({ data }: NodeProps<NodoCaja>) {
  const { caja, variante, editable, seleccionada } = data;
  // Las relaciones del PIM unen entidades; las claves del PSM, columnas.
  const enCabecera = editable && variante === "entidad";
  const enFilas = editable && variante === "tabla";
  return (
    <div
      className={cn(
        "group rounded-lg border bg-card text-card-foreground shadow-sm",
        editable && "cursor-pointer",
        seleccionada && "ring-2 ring-primary",
      )}
      style={{ width: ANCHO_CAJA }}
      title={caja.descripcion}
    >
      <div
        className={cn(
          "relative flex flex-col items-center justify-center gap-0.5 rounded-t-lg border-b px-3",
          variante === "entidad" ? "bg-violet-500/10" : "bg-blue-500/10",
        )}
        style={{ height: ALTO_CABECERA }}
      >
        <Handle type="target" position={Position.Left} id="entrada" className={claseConector(enCabecera)} />
        {/* «entity» y «table» van en todas las cajas: solo se muestra un estereotipo que
            distinga a la caja (una política Strategy). */}
        {caja.estereotipo.includes(",") && (
          <span className="text-[10px] leading-none text-muted-foreground">«{caja.estereotipo}»</span>
        )}
        <span className="max-w-full truncate font-mono text-sm leading-tight font-semibold">{caja.titulo}</span>
        <Handle type="source" position={Position.Right} id="salida" className={claseConector(enCabecera)} />
      </div>
      <ul className="py-1">
        {caja.filas.map((fila) => (
          <li
            key={fila.nombre}
            className="relative flex items-center gap-1 px-3 text-xs"
            style={{ height: ALTO_FILA }}
            title={fila.descripcion}
          >
            <Handle
              type="target"
              position={Position.Left}
              id={`${fila.nombre}-destino`}
              className={claseConector(enFilas)}
            />
            {fila.claves
              .filter((c): c is Exclude<Clave, "ID"> => c !== "ID")
              .map((c) => (
                <span key={c} className={cn("shrink-0 text-[10px] font-semibold", TONO_CLAVE[c])}>
                  «{c}»
                </span>
              ))}
            <span className={cn("shrink-0 truncate font-mono", fila.obligatorio && "font-semibold")}>
              +{fila.nombre}
            </span>
            {/* El nombre manda: un tipo largo (una enumeración) se recorta, él no. */}
            <span
              className="ml-auto min-w-0 truncate pl-2 text-right font-mono text-muted-foreground"
              title={`${fila.tipo} [${fila.multiplicidad}]`}
            >
              : {fila.tipo} [{fila.multiplicidad}]{fila.claves.includes("ID") ? " {id}" : ""}
            </span>
            <Handle
              type="source"
              position={Position.Right}
              id={`${fila.nombre}-fuente`}
              className={claseConector(enFilas)}
            />
          </li>
        ))}
        {caja.filas.length === 0 && (
          <li className="px-3 text-xs text-muted-foreground" style={{ height: ALTO_FILA }}>
            sin atributos
          </li>
        )}
      </ul>
      {caja.operaciones.length > 0 && (
        <ul className="border-t py-1">
          {caja.operaciones.map((op) => (
            <li
              key={op.nombre}
              className="flex items-center px-3 text-xs"
              style={{ height: ALTO_FILA }}
              title={`${op.nombre}${op.firma}\n${op.descripcion}`}
            >
              <span className="truncate font-mono">
                +{op.nombre}
                <span className="text-muted-foreground">{op.firma}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
      {caja.notas.length > 0 && (
        <ul className="rounded-b-lg border-t border-dashed bg-amber-500/5 py-1">
          {caja.notas.map((nota, i) => (
            <li key={i} className="flex items-center px-3 text-[11px]" style={{ height: ALTO_FILA }} title={nota}>
              <span className="truncate font-mono text-amber-800 dark:text-amber-200">{nota}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

const TIPOS_DE_NODO = { caja: NodoCajaComponente };

type AristaUml = Edge<{ multOrigen: string; multDestino: string }, "uml">;

/** Dónde va la multiplicidad de un extremo: junto a la caja, hacia afuera del conector. */
function junto(x: number, y: number, lado: Position): { x: number; y: number } {
  const dx = lado === Position.Right ? 16 : lado === Position.Left ? -16 : 0;
  const dy = lado === Position.Top ? -14 : lado === Position.Bottom ? 14 : -11;
  return { x: x + dx, y: y + dy };
}

/** Una asociación UML: la línea, su nombre y la multiplicidad de cada extremo. */
function AristaUmlComponente({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  data,
  label,
  labelStyle,
  labelBgPadding,
  labelBgBorderRadius,
  style,
  markerStart,
  markerEnd,
  interactionWidth,
}: EdgeProps<AristaUml>) {
  const [ruta, labelX, labelY] = getBezierPath({ sourceX, sourceY, sourcePosition, targetX, targetY, targetPosition });
  const extremos = [
    { texto: data?.multOrigen, ...junto(sourceX, sourceY, sourcePosition) },
    { texto: data?.multDestino, ...junto(targetX, targetY, targetPosition) },
  ];
  return (
    <>
      {/* Solo las props de BaseEdge: el resto de EdgeProps (sourceHandleId, pathOptions…)
          llegaría al DOM como atributos desconocidos. */}
      <BaseEdge
        id={id}
        path={ruta}
        labelX={labelX}
        labelY={labelY}
        label={label}
        labelStyle={labelStyle}
        labelBgPadding={labelBgPadding}
        labelBgBorderRadius={labelBgBorderRadius}
        style={style}
        markerStart={markerStart}
        markerEnd={markerEnd}
        interactionWidth={interactionWidth}
      />
      <EdgeLabelRenderer>
        {extremos.map((e, i) =>
          e.texto ? (
            <span
              key={i}
              className="nodrag nopan pointer-events-none absolute rounded bg-background/80 px-0.5 font-mono text-[11px] font-semibold"
              style={{ transform: `translate(-50%, -50%) translate(${e.x}px, ${e.y}px)` }}
            >
              {e.texto}
            </span>
          ) : null,
        )}
      </EdgeLabelRenderer>
    </>
  );
}

const TIPOS_DE_ARISTA = { uml: AristaUmlComponente };

/** Lo que el revisor tiene seleccionado en el diagrama. */
export type Seleccion = { tipo: "caja" | "linea"; id: string } | null;

/** Una conexión trazada arrastrando de una caja (o fila) a otra. */
export interface Conexion {
  origen: string;
  destino: string;
  filaOrigen: string | null;
  filaDestino: string | null;
}

function filaDe(handle: string | null | undefined, sufijo: "-fuente" | "-destino"): string | null {
  return handle && handle.endsWith(sufijo) ? handle.slice(0, -sufijo.length) : null;
}

/** Diagrama de clases UML con acomodo automático (ELK). */
export function Diagrama({
  grafo: grafoCompleto,
  variante,
  seleccion = null,
  onSeleccionar,
  onConectar,
  panel,
}: {
  grafo: Grafo;
  variante: "entidad" | "tabla";
  seleccion?: Seleccion;
  onSeleccionar?: (seleccion: Seleccion) => void;
  onConectar?: (conexion: Conexion) => void;
  panel?: ReactNode;
}) {
  const [detalle, setDetalle] = useState(false);
  const [ampliado, setAmpliado] = useState(false);
  const conDetalle = grafoCompleto.cajas.some((c) => c.operaciones.length > 0 || c.notas.length > 0);
  const grafo = useMemo(
    () =>
      detalle
        ? grafoCompleto
        : { ...grafoCompleto, cajas: grafoCompleto.cajas.map((c) => ({ ...c, operaciones: [], notas: [] })) },
    [grafoCompleto, detalle],
  );
  const [posiciones, setPosiciones] = useState<Map<string, Posicion> | null>(null);
  const [nodos, setNodos, alCambiarNodos] = useNodesState<NodoCaja>([]);
  const editable = Boolean(onConectar);

  // La estructura, no el contenido: el acomodo solo depende de ella. Las operaciones y
  // las notas cambian el alto de la caja, de modo que también cuentan.
  const estructura = useMemo(
    () =>
      JSON.stringify([
        grafo.cajas.map((c) => [c.id, c.filas.length, c.operaciones.length, c.notas.length]),
        grafo.lineas.map((l) => [l.origen, l.destino, l.filaOrigen, l.filaDestino]),
      ]),
    [grafo],
  );
  // El acomodo necesita el grafo, pero solo debe recalcularse cuando cambia la
  // estructura: se lee del ref, actualizado antes que los efectos que lo usan.
  const grafoVigente = useRef(grafo);
  useEffect(() => {
    grafoVigente.current = grafo;
  }, [grafo]);

  // Remontar el lienzo con el acomodo nuevo, para que `fitView` encuadre lo final.
  const [version, setVersion] = useState(0);

  // Ampliar o reducir cambia el tamaño del lienzo: se remonta para volver a encuadrar.
  // Las posiciones viven fuera de React Flow, así que lo que el revisor movió se queda.
  const alternarAmpliado = () => {
    setAmpliado((a) => !a);
    setVersion((v) => v + 1);
  };
  useEffect(() => {
    if (!ampliado) return;
    const alPulsar = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setAmpliado(false);
        setVersion((v) => v + 1);
      }
    };
    window.addEventListener("keydown", alPulsar);
    return () => window.removeEventListener("keydown", alPulsar);
  }, [ampliado]);
  useEffect(() => {
    let vigente = true;
    acomodar(grafoVigente.current).then((p) => {
      if (!vigente) return;
      setPosiciones(p);
      setNodos(
        grafoVigente.current.cajas.map((caja) => ({
          id: caja.id,
          type: "caja",
          position: p.get(caja.id) ?? { x: 0, y: 0 },
          data: { caja, variante, editable: false, seleccionada: false },
        })),
      );
      setVersion((v) => v + 1);
    });
    return () => {
      vigente = false;
    };
  }, [estructura, variante, setNodos]);

  // Un cambio de contenido o de selección conserva donde el revisor dejó cada caja.
  useEffect(() => {
    setNodos((previos) => {
      const donde = new Map(previos.map((n) => [n.id, n.position]));
      return grafo.cajas.map((caja) => ({
        id: caja.id,
        type: "caja",
        position: donde.get(caja.id) ?? posiciones?.get(caja.id) ?? { x: 0, y: 0 },
        selected: seleccion?.tipo === "caja" && seleccion.id === caja.id,
        data: {
          caja,
          variante,
          editable,
          seleccionada: seleccion?.tipo === "caja" && seleccion.id === caja.id,
        },
      }));
    });
  }, [grafo, variante, seleccion, editable, posiciones, setNodos]);

  const aristas = useMemo<AristaUml[]>(
    () =>
      grafo.lineas.map((l) => {
        const elegida = seleccion?.tipo === "linea" && seleccion.id === l.id;
        // Asociación navegable (flecha abierta) o composición (rombo lleno en el todo).
        const flecha = { type: MarkerType.Arrow, width: 18, height: 18 };
        return {
          id: l.id,
          source: l.origen,
          target: l.destino,
          sourceHandle: l.filaOrigen ? `${l.filaOrigen}-fuente` : "salida",
          targetHandle: l.filaDestino ? `${l.filaDestino}-destino` : "entrada",
          // Curvas y no escalones: con escalones, las claves que llegan a la misma
          // tabla comparten el tramo vertical y no se distingue qué columna apunta a cuál.
          type: "uml",
          data: { multOrigen: l.multOrigen, multDestino: l.multDestino },
          // El identificador (REL-01) repetido en cada línea es ruido: se lee al elegirla.
          label: (elegida && l.etiqueta) || undefined,
          labelBgPadding: [6, 3] as [number, number],
          labelBgBorderRadius: 4,
          labelStyle: { fontSize: 11, fontWeight: 600 },
          interactionWidth: 16,
          style: elegida ? { stroke: "var(--primary)", strokeWidth: 2.5 } : undefined,
          markerStart: l.composicion === "origen" ? ROMBO : undefined,
          markerEnd: l.composicion === "destino" ? ROMBO : l.composicion ? undefined : flecha,
          ariaLabel: l.descripcion,
        };
      }),
    [grafo, seleccion],
  );

  return (
    <div
      className={cn(
        "relative overflow-hidden bg-background",
        ampliado ? "fixed inset-0 z-50" : "h-[clamp(480px,72vh,860px)] rounded-lg border",
      )}
    >
      <svg className="absolute size-0" aria-hidden>
        <defs>
          <marker
            id={ROMBO}
            viewBox="0 0 20 10"
            refX="20"
            refY="5"
            markerWidth="20"
            markerHeight="10"
            markerUnits="userSpaceOnUse"
            orient="auto-start-reverse"
          >
            <path d="M0,5 L10,0 L20,5 L10,10 Z" className="fill-foreground/70" />
          </marker>
        </defs>
      </svg>
      {posiciones ? (
        <ReactFlow
          // Se remonta al cambiar el acomodo, para que `fitView` encuadre el nuevo.
          key={version}
          nodes={nodos}
          edges={aristas}
          onNodesChange={alCambiarNodos}
          nodeTypes={TIPOS_DE_NODO}
          edgeTypes={TIPOS_DE_ARISTA}
          fitView
          fitViewOptions={{ padding: 0.08 }}
          minZoom={0.2}
          nodesConnectable={editable}
          onNodeClick={onSeleccionar ? (_, n) => onSeleccionar({ tipo: "caja", id: n.id }) : undefined}
          onEdgeClick={onSeleccionar ? (_, e) => onSeleccionar({ tipo: "linea", id: e.id }) : undefined}
          onPaneClick={onSeleccionar ? () => onSeleccionar(null) : undefined}
          onConnect={
            onConectar
              ? (c) =>
                  c.source &&
                  c.target &&
                  onConectar({
                    origen: c.source,
                    destino: c.target,
                    filaOrigen: filaDe(c.sourceHandle, "-fuente"),
                    filaDestino: filaDe(c.targetHandle, "-destino"),
                  })
              : undefined
          }
          proOptions={{ hideAttribution: true }}
        >
          <Controls showInteractive={false} position="bottom-left">
            <ControlButton
              onClick={alternarAmpliado}
              title={ampliado ? "Salir de pantalla completa (Esc)" : "Pantalla completa"}
              aria-label={ampliado ? "Salir de pantalla completa" : "Pantalla completa"}
            >
              {ampliado ? <Minimize2 /> : <Maximize2 />}
            </ControlButton>
          </Controls>
          {conDetalle && (
            <Panel position="top-left">
              <button
                type="button"
                onClick={() => setDetalle((d) => !d)}
                aria-pressed={detalle}
                className={cn(
                  "rounded-md border bg-card px-2 py-1 text-xs shadow-xs transition-colors hover:bg-muted",
                  detalle && "border-primary/50 text-primary",
                )}
              >
                {variante === "entidad" ? "Operaciones y restricciones" : "Restricciones"}:{" "}
                {detalle ? "visibles" : "ocultas"}
              </button>
            </Panel>
          )}
        </ReactFlow>
      ) : (
        <p className="p-4 text-sm text-muted-foreground">Acomodando el diagrama…</p>
      )}
      {panel && (
        <div className="pointer-events-none absolute inset-y-3 right-3 flex w-[360px] max-w-[calc(100%-24px)] flex-col">
          <div className="pointer-events-auto flex max-h-full min-h-0 flex-col">{panel}</div>
        </div>
      )}
    </div>
  );
}

export function LeyendaDiagrama({ variante }: { variante: "entidad" | "tabla" }) {
  return (
    <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
      {variante === "tabla" ? (
        <>
          <span>
            <span className={cn("font-semibold", TONO_CLAVE.PK)}>«PK»</span> clave primaria
          </span>
          <span>
            <span className={cn("font-semibold", TONO_CLAVE.FK)}>«FK»</span> clave foránea
          </span>
          <span>◆ borrado en cascada</span>
        </>
      ) : (
        <>
          <span>
            <span className="font-mono">{"{id}"}</span> identificador
          </span>
          <span>◆ cabecera–detalle</span>
        </>
      )}
      <span title="En cada extremo de una línea: cuántos se relacionan con uno del otro">
        <span className="font-mono">[1]</span> obligatorio · <span className="font-mono">[0..1]</span> opcional
      </span>
    </p>
  );
}
