/** El CIM para el usuario del negocio: tipos, etiquetas y edición (funciones puras). */

import type { ExclusionAlcance } from "./alcance";

export type TipoRegla = "restriccion" | "calculo" | "derivacion" | "validacion";

export interface TerminoGlosario {
  termino: string;
  identificador: string;
  definicion: string;
  sinonimos: string[];
}

export interface Actor {
  identificador: string;
  nombre: string;
  descripcion: string;
  responsabilidades: string[];
}

export interface HistoriaUsuario {
  identificador: string;
  actor: string;
  /** C5: otros actores que también pueden hacerlo; los permisos de la app salen de aquí. */
  otros_actores?: string[];
  necesidad: string;
  beneficio: string;
  criterios_aceptacion: string[];
}

export interface ReglaNegocio {
  identificador: string;
  enunciado: string;
  tipo: TipoRegla;
  terminos_glosario: string[];
}

/** Característica de calidad de ISO/IEC 25010:2023. */
export type CategoriaCalidad =
  | "adecuacion_funcional"
  | "eficiencia_de_desempeno"
  | "compatibilidad"
  | "capacidad_de_interaccion"
  | "fiabilidad"
  | "seguridad"
  | "mantenibilidad"
  | "flexibilidad"
  | "proteccion";

export interface RequisitoFuncional {
  identificador: string;
  enunciado: string;
  // Desde el CIM en dos pasos (ADR-027): los aprobados en el paso de requisitos.
  criterios_aceptacion?: string[];
  historias: string[];
}

export interface RequisitoNoFuncional {
  identificador: string;
  categoria: CategoriaCalidad;
  enunciado: string;
  criterio_medible: string | null;
}

export interface Cim {
  dominio: string;
  resumen: string;
  glosario: TerminoGlosario[];
  actores: Actor[];
  historias_usuario: HistoriaUsuario[];
  reglas_negocio: ReglaNegocio[];
  // Desde la fase R1-F2 (ADR-025). Las ejecuciones anteriores no los tienen.
  requisitos_funcionales?: RequisitoFuncional[];
  requisitos_no_funcionales?: RequisitoNoFuncional[];
  // La frontera aprobada en el paso de requisitos (lo que el sistema no hace).
  fuera_de_alcance?: ExclusionAlcance[];
  // El esquema puede crecer: lo desconocido se conserva.
  [otro: string]: unknown;
}

export type ListaCim =
  | "glosario"
  | "actores"
  | "historias_usuario"
  | "reglas_negocio"
  | "requisitos_funcionales"
  | "requisitos_no_funcionales";

type ElementoDe<L extends ListaCim> = NonNullable<Cim[L]>[number];

export const CATEGORIAS_CALIDAD: Record<CategoriaCalidad, { etiqueta: string; ayuda: string }> = {
  adecuacion_funcional: { etiqueta: "Adecuación funcional", ayuda: "Que haga lo que se necesita, completo y correcto" },
  eficiencia_de_desempeno: { etiqueta: "Eficiencia de desempeño", ayuda: "Tiempos de respuesta y cuántos usuarios a la vez" },
  compatibilidad: { etiqueta: "Compatibilidad", ayuda: "Que conviva o se integre con otros sistemas" },
  capacidad_de_interaccion: { etiqueta: "Capacidad de interacción", ayuda: "Que sea fácil de usar para quien lo opera" },
  fiabilidad: { etiqueta: "Fiabilidad", ayuda: "Que esté disponible y no pierda datos" },
  seguridad: { etiqueta: "Seguridad", ayuda: "Quién puede ver o cambiar qué" },
  mantenibilidad: { etiqueta: "Mantenibilidad", ayuda: "Que sea fácil de cambiar y de probar" },
  flexibilidad: { etiqueta: "Flexibilidad", ayuda: "Que pueda instalarse o adaptarse a otro entorno" },
  proteccion: { etiqueta: "Protección", ayuda: "Que no cause daño a personas ni bienes" },
};

/** Los nombres de ISO/IEC 25010:2011 que traen las ejecuciones anteriores. */
const CATEGORIAS_2011: Record<string, CategoriaCalidad> = {
  rendimiento: "eficiencia_de_desempeno",
  usabilidad: "capacidad_de_interaccion",
  portabilidad: "flexibilidad",
};

/** La categoría de 2023 de un valor, también si viene con el nombre de 2011. */
export function categoriaCalidad(valor: string): CategoriaCalidad {
  return (CATEGORIAS_2011[valor] ?? valor) as CategoriaCalidad;
}

export const TIPOS_REGLA: Record<TipoRegla, { etiqueta: string; ayuda: string }> = {
  restriccion: { etiqueta: "Restricción", ayuda: "Algo que el sistema no debe permitir" },
  calculo: { etiqueta: "Cálculo", ayuda: "Cómo se obtiene un valor" },
  derivacion: { etiqueta: "Derivación", ayuda: "Un dato que se deduce de otros" },
  validacion: { etiqueta: "Validación", ayuda: "Una condición que deben cumplir los datos" },
};

/** Si un JSON tiene la forma de un CIM: basta con sus cuatro listas. */
export function esCim(valor: unknown): valor is Cim {
  if (!valor || typeof valor !== "object") return false;
  const v = valor as Record<string, unknown>;
  return (["glosario", "actores", "historias_usuario", "reglas_negocio"] as const).every((c) =>
    Array.isArray(v[c]),
  );
}

// --------------------------------------------------------------------------
// Edición inmutable
// --------------------------------------------------------------------------

export function reemplazar<L extends ListaCim>(
  cim: Cim,
  lista: L,
  indice: number,
  elemento: ElementoDe<L>,
): Cim {
  const copia = [...((cim[lista] ?? []) as ElementoDe<L>[])];
  copia[indice] = elemento;
  return { ...cim, [lista]: copia };
}

export function eliminar(cim: Cim, lista: ListaCim, indice: number): Cim {
  return { ...cim, [lista]: ((cim[lista] ?? []) as unknown[]).filter((_, i) => i !== indice) };
}

export function agregar<L extends ListaCim>(cim: Cim, lista: L, elemento: ElementoDe<L>): Cim {
  return { ...cim, [lista]: [...((cim[lista] ?? []) as ElementoDe<L>[]), elemento] };
}

/** Historias que ningún requisito funcional recoge: la lista de RF debe ser exacta. */
export function historiasSinRequisito(cim: Cim): string[] {
  if (!cim.requisitos_funcionales) return [];
  const cubiertas = new Set(cim.requisitos_funcionales.flatMap((rf) => rf.historias));
  return cim.historias_usuario.map((h) => h.identificador).filter((id) => !cubiertas.has(id));
}

/** Siguiente identificador de la serie, sin reutilizar huecos. */
export function siguienteId(prefijo: string, existentes: string[]): string {
  const numeros = existentes
    .map((id) => new RegExp(`^${prefijo}-(\\d+)$`).exec(id)?.[1])
    .filter((n): n is string => n !== undefined)
    .map(Number);
  const siguiente = (numeros.length ? Math.max(...numeros) : 0) + 1;
  return `${prefijo}-${String(siguiente).padStart(2, "0")}`;
}

/** `snake_case` ASCII a partir de un nombre: «Dueño de la tienda» -> `dueno_de_la_tienda`. */
export function aIdentificador(texto: string): string {
  return texto
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

/** Una lista escrita como líneas: vacías fuera y espacios recortados. */
export function lineas(texto: string): string[] {
  return texto
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
}

// --------------------------------------------------------------------------
// Referencias rotas
// --------------------------------------------------------------------------

export interface Aviso {
  lista: ListaCim;
  identificador: string;
  mensaje: string;
}

/** Referencias rotas por una edición, para avisar antes de enviar. */
export function avisos(cim: Cim): Aviso[] {
  const actores = new Set(cim.actores.map((a) => a.identificador));
  const terminos = new Set(cim.glosario.map((t) => t.identificador));
  const usados = new Set(cim.historias_usuario.flatMap((h) => [h.actor, ...(h.otros_actores ?? [])]));
  const resultado: Aviso[] = [];

  for (const h of cim.historias_usuario) {
    if (!actores.has(h.actor)) {
      resultado.push({
        lista: "historias_usuario",
        identificador: h.identificador,
        mensaje: `usa el actor «${h.actor}», que no existe`,
      });
    }
    for (const otro of h.otros_actores ?? []) {
      if (!actores.has(otro)) {
        resultado.push({
          lista: "historias_usuario",
          identificador: h.identificador,
          mensaje: `permite también al actor «${otro}», que no existe`,
        });
      }
    }
  }
  for (const r of cim.reglas_negocio) {
    for (const t of r.terminos_glosario) {
      if (!terminos.has(t)) {
        resultado.push({
          lista: "reglas_negocio",
          identificador: r.identificador,
          mensaje: `cita el término «${t}», que no está en el glosario`,
        });
      }
    }
  }
  const historias = new Set(cim.historias_usuario.map((h) => h.identificador));
  for (const rf of cim.requisitos_funcionales ?? []) {
    for (const hu of rf.historias) {
      if (!historias.has(hu)) {
        resultado.push({
          lista: "requisitos_funcionales",
          identificador: rf.identificador,
          mensaje: `cita la historia «${hu}», que no existe`,
        });
      }
    }
  }
  for (const rf of cim.requisitos_funcionales ?? []) {
    if (rf.historias.length === 0) {
      resultado.push({
        lista: "requisitos_funcionales",
        identificador: rf.identificador,
        mensaje: "ninguna historia lo realiza",
      });
    }
  }
  for (const hu of historiasSinRequisito(cim)) {
    resultado.push({
      lista: "historias_usuario",
      identificador: hu,
      mensaje: "ningún requisito funcional la cubre",
    });
  }
  for (const a of cim.actores) {
    if (!usados.has(a.identificador)) {
      resultado.push({
        lista: "actores",
        identificador: a.identificador,
        mensaje: "ninguna historia de usuario lo usa",
      });
    }
  }
  return resultado;
}

export interface PermisosDeActor {
  actor: Actor;
  /** Historias que realiza como actor principal. */
  propias: string[];
  /** Historias en que figura en `otros_actores`. */
  tambien: string[];
}

/**
 * Quién puede hacer qué (C5): la app generada da a cada operación los roles del actor
 * de su historia y de sus `otros_actores`. Es la matriz que el revisor aprueba con el CIM.
 */
export function permisosPorActor(cim: Cim): PermisosDeActor[] {
  return cim.actores.map((actor) => ({
    actor,
    propias: cim.historias_usuario.filter((h) => h.actor === actor.identificador).map((h) => h.identificador),
    tambien: cim.historias_usuario
      .filter((h) => (h.otros_actores ?? []).includes(actor.identificador))
      .map((h) => h.identificador),
  }));
}
