/** Acomodo de diagramas con ELK (algoritmo por capas); el tamaño de cada caja sale de sus filas. */

import ELK from "elkjs/lib/elk.bundled.js";

import type { Caja, Grafo } from "./modelo-visual";

export const ANCHO_CAJA = 300;
export const ALTO_CABECERA = 44;
export const ALTO_FILA = 26;
/** Relleno vertical de cada compartimento (más el borde que lo separa del anterior). */
export const RELLENO_COMPARTIMENTO = 8;

export interface Posicion {
  x: number;
  y: number;
}

/**
 * Alto de una clase UML: la cabecera y los compartimentos de atributos, operaciones y
 * notas. Debe coincidir con lo que pinta `diagrama.tsx`, que fija cada alto.
 */
export function altoDeCaja(caja: Pick<Caja, "filas" | "operaciones" | "notas">): number {
  const compartimento = (filas: number) => (filas ? filas * ALTO_FILA + RELLENO_COMPARTIMENTO + 1 : 0);
  return (
    ALTO_CABECERA +
    Math.max(caja.filas.length, 1) * ALTO_FILA +
    RELLENO_COMPARTIMENTO +
    compartimento(caja.operaciones.length) +
    compartimento(caja.notas.length)
  );
}

const elk = new ELK();

function puerto(caja: string, fila: string, lado: "fuente" | "destino"): string {
  return `${caja}::${fila}::${lado}`;
}

/** Posición de cada caja, por identificador. */
export async function acomodar(grafo: Grafo): Promise<Map<string, Posicion>> {
  const resultado = await elk.layout({
    id: "raiz",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": "RIGHT",
      "elk.spacing.nodeNode": "32",
      "elk.layered.spacing.nodeNodeBetweenLayers": "72",
      "elk.layered.nodePlacement.strategy": "BRANDES_KOEPF",
      // Las cajas sin relaciones no deben quedar apiladas en una columna infinita.
      "elk.separateConnectedComponents": "true",
      "elk.spacing.componentComponent": "48",
    },
    children: grafo.cajas.map((c) => ({
      id: c.id,
      width: ANCHO_CAJA,
      height: altoDeCaja(c),
      // Un puerto por fila, para minimizar los cruces entre columnas relacionadas.
      layoutOptions: { "elk.portConstraints": "FIXED_POS" },
      ports: c.filas.flatMap((f, i) => {
        const y = ALTO_CABECERA + 4 + i * ALTO_FILA + ALTO_FILA / 2;
        return [
          { id: puerto(c.id, f.nombre, "destino"), x: 0, y, width: 1, height: 1 },
          { id: puerto(c.id, f.nombre, "fuente"), x: ANCHO_CAJA, y, width: 1, height: 1 },
        ];
      }),
    })),
    edges: grafo.lineas.map((l) => ({
      id: l.id,
      sources: [l.filaOrigen ? puerto(l.origen, l.filaOrigen, "fuente") : l.origen],
      targets: [l.filaDestino ? puerto(l.destino, l.filaDestino, "destino") : l.destino],
    })),
  });

  return new Map(
    (resultado.children ?? []).map((n) => [n.id, { x: n.x ?? 0, y: n.y ?? 0 }]),
  );
}
