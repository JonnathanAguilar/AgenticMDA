/** Lista de requisitos, primer paso del CIM (ADR-027). */

import type { ConPreguntas, PreguntaAclaratoria } from "./aclaraciones";
import type { ExclusionAlcance } from "./alcance";
import type { RequisitoNoFuncional } from "./cim";
import { siguienteId } from "./cim";

export interface RequisitoFuncionalAprobado {
  identificador: string;
  enunciado: string;
  criterios_aceptacion: string[];
}

export interface ListaRequisitos extends ConPreguntas {
  requisitos_funcionales: RequisitoFuncionalAprobado[];
  requisitos_no_funcionales: RequisitoNoFuncional[];
  preguntas: PreguntaAclaratoria[];
  // La frontera (lo que queda fuera de alcance). Las ejecuciones anteriores no la tienen.
  fuera_de_alcance?: ExclusionAlcance[];
  // M6a: si el negocio entero es del tipo que el sistema genera. Antes de M6a no existe.
  alcance_del_negocio?: AlcanceNegocio | null;
}

export interface AlcanceNegocio {
  en_alcance: boolean;
  actividad: string;
  motivo?: string | null;
}

/** El juicio del agente sobre el negocio, si la lista dice que queda fuera del alcance. */
export function negocioFueraDeAlcance(valor: unknown): AlcanceNegocio | null {
  if (!esListaRequisitos(valor)) return null;
  const alcance = valor.alcance_del_negocio;
  return alcance && alcance.en_alcance === false ? alcance : null;
}

export type SeccionLista = "requisitos_funcionales" | "requisitos_no_funcionales";

type ElementoDe<S extends SeccionLista> = ListaRequisitos[S][number];

/** Si un JSON tiene la forma de la lista: sus dos listas de requisitos. */
export function esListaRequisitos(valor: unknown): valor is ListaRequisitos {
  if (!valor || typeof valor !== "object") return false;
  const v = valor as Record<string, unknown>;
  return Array.isArray(v.requisitos_funcionales) && Array.isArray(v.requisitos_no_funcionales);
}

/** La lista con las preguntas siempre presentes: el agente puede omitirlas. */
export function normalizar(lista: ListaRequisitos): ListaRequisitos {
  return Array.isArray(lista.preguntas) ? lista : { ...lista, preguntas: [] };
}

// --------------------------------------------------------------------------
// Edición inmutable
// --------------------------------------------------------------------------

export function reemplazarEn<S extends SeccionLista>(
  lista: ListaRequisitos,
  seccion: S,
  indice: number,
  elemento: ElementoDe<S>,
): ListaRequisitos {
  const copia = [...(lista[seccion] as ElementoDe<S>[])];
  copia[indice] = elemento;
  return { ...lista, [seccion]: copia };
}

export function eliminarDe(lista: ListaRequisitos, seccion: SeccionLista, indice: number): ListaRequisitos {
  return { ...lista, [seccion]: (lista[seccion] as unknown[]).filter((_, i) => i !== indice) };
}

/** Un requisito funcional vacío con el siguiente identificador, al final de la lista. */
export function agregarFuncional(lista: ListaRequisitos): ListaRequisitos {
  const nuevo: RequisitoFuncionalAprobado = {
    identificador: siguienteId("RF", lista.requisitos_funcionales.map((r) => r.identificador)),
    enunciado: "",
    criterios_aceptacion: [],
  };
  return { ...lista, requisitos_funcionales: [...lista.requisitos_funcionales, nuevo] };
}

export function agregarNoFuncional(lista: ListaRequisitos): ListaRequisitos {
  const nuevo: RequisitoNoFuncional = {
    identificador: siguienteId("RNF", lista.requisitos_no_funcionales.map((r) => r.identificador)),
    categoria: "eficiencia_de_desempeno",
    enunciado: "",
    criterio_medible: null,
  };
  return { ...lista, requisitos_no_funcionales: [...lista.requisitos_no_funcionales, nuevo] };
}

// --------------------------------------------------------------------------
// Avisos antes de aprobar
// --------------------------------------------------------------------------

export interface AvisoLista {
  identificador: string;
  mensaje: string;
}

/** Lo que rechazaría el Micro-QA en la lista de requisitos. */
export function avisosLista(lista: ListaRequisitos): AvisoLista[] {
  const resultado: AvisoLista[] = [];
  if (lista.requisitos_funcionales.length === 0) {
    resultado.push({ identificador: "RF", mensaje: "la lista necesita al menos un requisito funcional" });
  }
  if (lista.requisitos_no_funcionales.length === 0) {
    resultado.push({
      identificador: "RNF",
      mensaje: "la lista necesita al menos un requisito no funcional",
    });
  }
  for (const rf of lista.requisitos_funcionales) {
    if (rf.enunciado.trim().length < 15) {
      resultado.push({ identificador: rf.identificador, mensaje: "el enunciado es demasiado corto" });
    }
    if (rf.criterios_aceptacion.filter((c) => c.trim()).length === 0) {
      resultado.push({
        identificador: rf.identificador,
        mensaje: "no tiene criterios de aceptación: no se podrá comprobar",
      });
    }
  }
  for (const rnf of lista.requisitos_no_funcionales) {
    if (rnf.enunciado.trim().length < 15) {
      resultado.push({ identificador: rnf.identificador, mensaje: "el enunciado es demasiado corto" });
    }
  }
  return resultado;
}
