/** Edición del PIM y del PSM desde el diagrama, manteniendo las referencias internas. */

import { siguienteId } from "./cim";
import type {
  Atributo,
  Cardinalidad,
  ClaveForanea,
  Columna,
  Entidad,
  Pim,
  Psm,
  Relacion,
  Tabla,
} from "./modelo-visual";

// --------------------------------------------------------------------------
// PIM
// --------------------------------------------------------------------------

/**
 * Reemplaza una entidad. Si un atributo cambió de nombre (misma posición, otro
 * nombre), el identificador natural lo sigue; si se borró, sale de él.
 */
export function actualizarEntidad(pim: Pim, id: string, nueva: Entidad): Pim {
  const vieja = pim.entidades.find((e) => e.identificador === id);
  let natural = nueva.identificador_natural;
  if (vieja) {
    const renombres = renombresPorPosicion(
      vieja.atributos.map((a) => a.nombre),
      nueva.atributos.map((a) => a.nombre),
    );
    const vigentes = new Set(nueva.atributos.map((a) => a.nombre));
    natural = natural.map((n) => renombres.get(n) ?? n).filter((n) => vigentes.has(n));
  }
  return {
    ...pim,
    entidades: pim.entidades.map((e) =>
      e.identificador === id ? { ...nueva, identificador_natural: natural } : e,
    ),
  };
}

export function nuevoAtributo(existentes: Atributo[]): Atributo {
  let n = existentes.length + 1;
  while (existentes.some((a) => a.nombre === `nuevo_atributo_${n}`)) n += 1;
  return {
    nombre: `nuevo_atributo_${n}`,
    tipo_logico: "texto",
    obligatorio: false,
    descripcion: "Descripción del nuevo atributo.",
    valores_admitidos: [],
  };
}

export function agregarRelacion(
  pim: Pim,
  datos: { origen: string; destino: string; cardinalidad?: Cardinalidad },
): Pim {
  const relacion: Relacion = {
    identificador: siguienteId("REL", pim.relaciones.map((r) => r.identificador)),
    origen: datos.origen,
    destino: datos.destino,
    cardinalidad: datos.cardinalidad ?? "muchos_a_uno",
    obligatoria: true,
    descripcion: `Relación entre ${datos.origen} y ${datos.destino}.`,
  };
  return { ...pim, relaciones: [...pim.relaciones, relacion] };
}

export function actualizarRelacion(pim: Pim, id: string, cambios: Partial<Relacion>): Pim {
  return {
    ...pim,
    relaciones: pim.relaciones.map((r) =>
      r.identificador === id ? { ...r, ...cambios, identificador: id } : r,
    ),
  };
}

export function eliminarRelacion(pim: Pim, id: string): Pim {
  return { ...pim, relaciones: pim.relaciones.filter((r) => r.identificador !== id) };
}

// --------------------------------------------------------------------------
// PSM
// --------------------------------------------------------------------------

/** Tipos que una marca puede elegir para una columna (ADR-029); lista vacía si no se ajusta. */
export function tiposDeMarca(tabla: Tabla, columna: Columna): string[] {
  if (columna.clave_primaria || tabla.claves_foraneas.some((f) => f.columna === columna.nombre)) return [];
  const enumeracion = tabla.restricciones.some((r) => r.nombre === `ck_${tabla.nombre}_${columna.nombre}_valores`);
  switch (columna.tipo_sql) {
    case "VARCHAR":
    case "TEXT":
      return enumeracion ? ["VARCHAR"] : ["VARCHAR", "TEXT"];
    case "INTEGER":
    case "BIGINT":
      return ["INTEGER", "BIGINT"];
    case "NUMERIC":
      return ["NUMERIC"];
    default:
      return [];
  }
}

/** Ajusta el detalle físico de una columna: es lo que el backend guarda como marca. */
export function ajustarColumna(
  psm: Psm,
  tabla: string,
  columna: string,
  cambios: Pick<Columna, "tipo_sql" | "longitud" | "precision">,
): Psm {
  return {
    ...psm,
    tablas: psm.tablas.map((t) =>
      t.nombre === tabla
        ? {
            ...t,
            columnas: t.columnas.map((c) =>
              c.nombre === columna
                ? {
                    ...c,
                    tipo_sql: cambios.tipo_sql,
                    // La longitud solo aplica a VARCHAR y la precisión a NUMERIC.
                    longitud: cambios.tipo_sql === "VARCHAR" ? cambios.longitud : null,
                    precision: cambios.tipo_sql === "NUMERIC" ? cambios.precision : null,
                  }
                : c,
            ),
          }
        : t,
    ),
  };
}

export function actualizarClaveForanea(
  psm: Psm,
  tabla: string,
  columna: string,
  cambios: Partial<ClaveForanea>,
): Psm {
  return {
    ...psm,
    tablas: psm.tablas.map((t) =>
      t.nombre === tabla
        ? {
            ...t,
            claves_foraneas: t.claves_foraneas.map((f) =>
              f.columna === columna ? { ...f, ...cambios, columna } : f,
            ),
          }
        : t,
    ),
  };
}

/** Retira una táctica de un RNF: el backend la guarda como marca y deriva de nuevo el PSM. */
export function retirarTactica(psm: Psm, rnf: string, tactica: string): Psm {
  const tacticas = (psm.tacticas ?? []).filter((t) => !(t.rnf === rnf && t.tactica === tactica));
  const tablas =
    tactica === "indices_de_consulta"
      ? psm.tablas.map((t) => (t.indices ? { ...t, indices: t.indices.filter((i) => i.origen_rnf !== rnf) } : t))
      : psm.tablas;
  return { ...psm, tacticas, tablas };
}

/** Identificador de la línea de una clave foránea en el diagrama: `tabla.columna`. */
export function partirIdClave(id: string): { tabla: string; columna: string } {
  const punto = id.indexOf(".");
  return { tabla: id.slice(0, punto), columna: id.slice(punto + 1) };
}

// --------------------------------------------------------------------------
// Utilidades
// --------------------------------------------------------------------------

/** Renombres entre dos listas editadas, emparejados por posición. */
export function renombresPorPosicion(antes: string[], despues: string[]): Map<string, string> {
  const renombres = new Map<string, string>();
  if (antes.length !== despues.length) return renombres;
  const nuevos = new Set(despues);
  antes.forEach((nombre, i) => {
    if (!nuevos.has(nombre) && despues[i] !== nombre && !antes.includes(despues[i])) {
      renombres.set(nombre, despues[i]);
    }
  });
  return renombres;
}
