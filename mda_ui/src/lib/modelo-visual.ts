/** PIM y PSM como grafos UML (funciones puras; las multiplicidades siguen a `services/mda/diagramas.py`). */

// --------------------------------------------------------------------------
// Tipos del PIM y del PSM (solo lo que se dibuja)
// --------------------------------------------------------------------------

export type TipoLogico =
  | "texto"
  | "entero"
  | "decimal"
  | "booleano"
  | "fecha"
  | "fecha_hora"
  | "mes"
  | "enumeracion"
  | "referencia"
  | "lista";

export type Cardinalidad = "uno_a_uno" | "uno_a_muchos" | "muchos_a_uno" | "muchos_a_muchos";

export interface Atributo {
  nombre: string;
  tipo_logico: TipoLogico;
  obligatorio: boolean;
  descripcion: string;
  valores_admitidos: string[];
  /** Valor con que nace el atributo (PIM v2, ADR-029); 'ahora' en las fechas. */
  valor_inicial?: string | null;
  /** Caracteres que fija el negocio en un texto (reunión 03): un RUC, 13 y 13. */
  longitud_minima?: number | null;
  longitud_maxima?: number | null;
}

/** Restricción que toda instancia cumple siempre, trazada a una regla del CIM (ADR-022). */
export interface Invariante {
  origen_cim: string;
  texto: string;
  ocl: string;
}

export interface Entidad {
  identificador: string;
  descripcion: string;
  atributos: Atributo[];
  identificador_natural: string[];
  invariantes?: Invariante[];
}

export interface Relacion {
  identificador: string;
  origen: string;
  destino: string;
  cardinalidad: Cardinalidad;
  obligatoria: boolean;
  descripcion: string;
}

export interface Parametro {
  nombre: string;
  tipo_logico: TipoLogico;
  tipo_elemento: string | null;
  obligatorio: boolean;
  descripcion: string;
}

export interface Operacion {
  identificador: string;
  nombre: string;
  origen_cim: string;
  entidad_propietaria: string;
  descripcion: string;
  entradas: Parametro[];
  salida: string;
  salida_es_coleccion: boolean;
  /** Qué hace con su entidad: de ella se deriva la ruta HTTP (ADR-029). */
  naturaleza?: Naturaleza | null;
  /** Campos que devuelve cuando no es la entidad tal cual (ADR-029). */
  resultado?: { nombre: string; tipo_logico: TipoLogico; descripcion: string }[];
  precondiciones: CondicionPim[];
  postcondiciones: CondicionPim[];
}

export type Naturaleza = "creacion" | "consulta" | "listado" | "actualizacion" | "eliminacion" | "accion";

export const NATURALEZAS: Record<Naturaleza, string> = {
  creacion: "alta",
  consulta: "consulta",
  listado: "listado",
  actualizacion: "modificación",
  eliminacion: "baja",
  accion: "acción",
};

/** Una pre o postcondición: con su OCL desde la fase R1-F7, texto suelto antes. */
export type CondicionPim = string | { texto: string; ocl: string | null };

export interface Pim {
  resumen: string;
  entidades: Entidad[];
  relaciones: Relacion[];
  operaciones: Operacion[];
}

export interface Columna {
  nombre: string;
  tipo_sql: string;
  longitud: number | null;
  precision: string | null;
  nulable: boolean;
  clave_primaria: boolean;
  valor_por_defecto: { clase: string; valor: string } | null;
  descripcion: string;
}

export interface ClaveForanea {
  columna: string;
  tabla_referenciada: string;
  columna_referenciada: string;
  al_borrar: string;
}

export interface Restriccion {
  nombre: string;
  tipo: "unica" | "verificacion";
  expresion: string;
  origen_cim: string | null;
}

export interface Tabla {
  nombre: string;
  origen_pim: string;
  columnas: Columna[];
  claves_foraneas: ClaveForanea[];
  restricciones: Restriccion[];
  /** M6d: índices de consulta, la táctica de un RNF de eficiencia. */
  indices?: { nombre: string; columnas: string[]; origen_rnf: string }[];
}

/** Un RNF del CIM llevado a una táctica de la plataforma (M6d, ADR-048). */
export interface TacticaPsm {
  rnf: string;
  categoria: string;
  tactica: string;
  /** derivada (cambia el PSM y el código) · plataforma (ya la cumple) · verificada (la mide la Macro-QA). */
  realizacion: "derivada" | "plataforma" | "verificada";
  descripcion: string;
  elementos: string[];
  umbral_segundos?: number | null;
}

/** Cómo se llama cada táctica del catálogo para el usuario. */
export const NOMBRE_TACTICA: Record<string, string> = {
  indices_de_consulta: "Índices de consulta",
  tiempo_de_respuesta: "Tiempo de respuesta medido",
  bitacora_de_auditoria: "Bitácora de auditoría",
  control_de_acceso: "Control de acceso por rol",
  claves_cifradas: "Claves cifradas",
  transaccion_por_operacion: "Una transacción por operación",
  validacion_de_entradas: "Validación de entradas",
  mensajes_del_negocio: "Mensajes con la regla del negocio",
  contrato_openapi: "Contrato OpenAPI",
  contenedores: "Contenedores",
  estilo_arquitectonico: "Estilo arquitectónico",
  criterios_de_aceptacion: "Criterios de aceptación del dueño",
};

export interface RnfSinTactica {
  rnf: string;
  categoria: string;
  motivo: string;
}

export interface Ruta {
  metodo: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  ruta: string;
  origen_pim: string;
  descripcion: string;
  esquema_entrada: string[];
  esquema_salida: string[];
  codigo_exito: number;
}

/** Ajustes físicos del usuario sobre el PSM derivado (ADR-029), por `entidad.columna`. */
export interface MarcasPsm {
  columnas: Record<string, { tipo_sql?: string | null; longitud?: number | null; precision?: string | null }>;
  claves: Record<string, { al_borrar: string }>;
  /** M6d: tácticas derivadas que el usuario retiró, como 'RNF-02:bitacora_de_auditoria'. */
  tacticas_retiradas?: string[];
}

/** Una regla de cálculo intercambiable (Strategy): una marca sobre el PIM (M1). */
export interface PoliticaPsm {
  regla: string;
  operaciones: string[];
  enunciado?: string | null;
  variantes?: string[];
}

export interface Psm {
  marcas?: MarcasPsm;
  pila: string;
  estilo_arquitectonico: string;
  justificacion_pila: string;
  tablas: Tabla[];
  rutas: Ruta[];
  politicas?: PoliticaPsm[];
  tacticas?: TacticaPsm[];
  rnf_sin_tactica?: RnfSinTactica[];
}

export function esPim(valor: unknown): valor is Pim {
  const v = valor as Record<string, unknown> | null;
  return Boolean(v) && Array.isArray(v?.entidades) && Array.isArray(v?.relaciones);
}

export function esPsm(valor: unknown): valor is Psm {
  const v = valor as Record<string, unknown> | null;
  return Boolean(v) && Array.isArray(v?.tablas) && Array.isArray(v?.rutas);
}

// --------------------------------------------------------------------------
// Grafo genérico de cajas con filas
// --------------------------------------------------------------------------

export type Clave = "PK" | "FK" | "ID";

export interface Fila {
  nombre: string;
  tipo: string;
  obligatorio: boolean;
  /** Multiplicidad UML del atributo: `1` si es obligatorio, `0..1` si no. */
  multiplicidad: string;
  claves: Clave[];
  descripcion: string;
}

/** Una operación en el tercer compartimento de la clase: `+nombre(entradas): resultado`. */
export interface Metodo {
  nombre: string;
  firma: string;
  descripcion: string;
}

export interface Caja {
  id: string;
  titulo: string;
  /** Estereotipo UML: `entity` (y `strategy` si una política la cubre) o `table`. */
  estereotipo: string;
  descripcion: string;
  filas: Fila[];
  operaciones: Metodo[];
  /** Restricciones como notas UML: `{inv RN-01: …}` en el PIM, `{check: …}` en el PSM. */
  notas: string[];
}

export interface Linea {
  id: string;
  origen: string;
  destino: string;
  /** Fila de la caja origen y de la destino, si la línea une columnas concretas. */
  filaOrigen?: string;
  filaDestino?: string;
  etiqueta: string;
  obligatoria: boolean;
  /** Multiplicidad junto a la caja origen y junto a la destino. */
  multOrigen: string;
  multDestino: string;
  /** Extremo con el rombo de la composición (el todo), si la relación lo es. */
  composicion: "origen" | "destino" | null;
  descripcion: string;
}

export interface Grafo {
  cajas: Caja[];
  lineas: Linea[];
}

export const TIPOS_LOGICOS: Record<TipoLogico, string> = {
  texto: "texto",
  entero: "entero",
  decimal: "decimal",
  booleano: "sí / no",
  fecha: "fecha",
  fecha_hora: "fecha y hora",
  mes: "mes",
  enumeracion: "opción",
  referencia: "referencia",
  lista: "lista",
};

export const CARDINALIDADES: Record<Cardinalidad, string> = {
  uno_a_uno: "1 : 1",
  uno_a_muchos: "1 : N",
  muchos_a_uno: "N : 1",
  muchos_a_muchos: "N : M",
};

/** Pares `origen|detalle` de cabecera–detalle: composiciones en UML. */
export function composiciones(pim: Pim): Set<string> {
  return new Set(
    pim.operaciones.flatMap((o) =>
      o.entradas
        .filter((e) => e.tipo_logico === "lista" && e.tipo_elemento)
        .map((e) => `${o.entidad_propietaria}|${e.tipo_elemento}`),
    ),
  );
}

/** Multiplicidades de una relación, como en `services/mda/diagramas.py`. */
export function multiplicidades(
  relacion: Pick<Relacion, "origen" | "destino" | "cardinalidad" | "obligatoria">,
  compuestas: Set<string>,
): [string, string, boolean] {
  const { cardinalidad, obligatoria } = relacion;
  if (cardinalidad === "muchos_a_uno" || cardinalidad === "uno_a_uno") {
    return [cardinalidad === "muchos_a_uno" ? "*" : "0..1", obligatoria ? "1" : "0..1", false];
  }
  if (cardinalidad === "uno_a_muchos") {
    const compuesta = compuestas.has(`${relacion.origen}|${relacion.destino}`);
    return [compuesta ? "1" : "0..1", obligatoria ? "1..*" : "*", compuesta];
  }
  return ["*", obligatoria ? "1..*" : "*", false];
}

function tipoDeEntrada(e: Parametro): string {
  if (e.tipo_logico === "lista") return `${e.tipo_elemento ?? "elemento"}[*]`;
  return TIPOS_LOGICOS[e.tipo_logico] ?? e.tipo_logico;
}

/** `(entrada: tipo, …): resultado`, con `[*]` en las colecciones. */
export function firmaOperacion(o: Operacion): string {
  const resultado = o.resultado?.length ? "resultado" : o.entidad_propietaria;
  const entradas = o.entradas.map((e) => `${e.nombre}: ${tipoDeEntrada(e)}`).join(", ");
  return `(${entradas}): ${resultado}${o.salida_es_coleccion ? "[*]" : ""}`;
}

/** Diagrama de clases del PIM; las políticas Strategy añaden su estereotipo. */
export function grafoPim(pim: Pim, politicas: PoliticaPsm[] = []): Grafo {
  const existentes = new Set(pim.entidades.map((e) => e.identificador));
  const compuestas = composiciones(pim);
  const estrategias = new Set(politicas.flatMap((p) => p.operaciones));
  return {
    cajas: pim.entidades.map((e) => {
      const propias = pim.operaciones.filter((o) => o.entidad_propietaria === e.identificador);
      return {
        id: e.identificador,
        titulo: e.identificador,
        estereotipo: propias.some((o) => estrategias.has(o.identificador)) ? "entity, strategy" : "entity",
        descripcion: e.descripcion,
        filas: e.atributos.map((a) => ({
          nombre: a.nombre,
          tipo:
            a.tipo_logico === "enumeracion" && a.valores_admitidos.length
              ? a.valores_admitidos.join(" | ")
              : (TIPOS_LOGICOS[a.tipo_logico] ?? a.tipo_logico),
          obligatorio: a.obligatorio,
          multiplicidad: a.obligatorio ? "1" : "0..1",
          claves: e.identificador_natural.includes(a.nombre) ? (["ID"] as Clave[]) : [],
          descripcion: a.descripcion,
        })),
        operaciones: propias.map((o) => ({ nombre: o.nombre, firma: firmaOperacion(o), descripcion: o.descripcion })),
        notas: (e.invariantes ?? []).map((i) => `{inv ${i.origen_cim}: ${i.ocl}}`),
      };
    }),
    // Una relación hacia una entidad inexistente la rechaza el Micro-QA; aquí solo
    // se evita que el diagrama falle mientras se edita.
    lineas: pim.relaciones
      .filter((r) => existentes.has(r.origen) && existentes.has(r.destino))
      .map((r) => {
        const [multOrigen, multDestino, compuesta] = multiplicidades(r, compuestas);
        return {
          id: r.identificador,
          origen: r.origen,
          destino: r.destino,
          etiqueta: r.identificador,
          obligatoria: r.obligatoria,
          multOrigen,
          multDestino,
          composicion: compuesta ? ("origen" as const) : null,
          descripcion: `${r.descripcion} (${CARDINALIDADES[r.cardinalidad] ?? r.cardinalidad})`,
        };
      }),
  };
}

/** `VARCHAR(120)`, `NUMERIC(12,2)` o el tipo solo. */
export function tipoSql(c: Columna): string {
  if (c.longitud) return `${c.tipo_sql}(${c.longitud})`;
  if (c.precision) return `${c.tipo_sql}(${c.precision})`;
  return c.tipo_sql;
}

/** Multiplicidad de una clave foránea, como el `erDiagram` del backend. */
export function multiplicidadesClave(tabla: Tabla, clave: ClaveForanea): [string, string] {
  const columna = tabla.columnas.find((c) => c.nombre === clave.columna);
  const unica = tabla.restricciones.some((r) => r.tipo === "unica" && r.expresion.trim() === clave.columna);
  return [unica ? "0..1" : "*", columna?.nulable ? "0..1" : "1"];
}

/** Tablas del PSM como clases `«table»`; la cascada es composición y los CHECK son notas. */
export function grafoPsm(psm: Psm): Grafo {
  const existentes = new Set(psm.tablas.map((t) => t.nombre));
  return {
    cajas: psm.tablas.map((t) => {
      const foraneas = new Set(t.claves_foraneas.map((f) => f.columna));
      return {
        id: t.nombre,
        titulo: t.nombre,
        estereotipo: "table",
        descripcion: `origen PIM: ${t.origen_pim}`,
        filas: t.columnas.map((c) => ({
          nombre: c.nombre,
          tipo: tipoSql(c),
          obligatorio: !c.nulable,
          multiplicidad: c.nulable ? "0..1" : "1",
          claves: [
            ...(c.clave_primaria ? (["PK"] as const) : []),
            ...(foraneas.has(c.nombre) ? (["FK"] as const) : []),
          ],
          descripcion: c.descripcion,
        })),
        operaciones: [],
        notas: t.restricciones.filter((r) => r.tipo === "verificacion").map((r) => `{check: ${r.expresion}}`),
      };
    }),
    lineas: psm.tablas.flatMap((t) =>
      t.claves_foraneas
        .filter((f) => existentes.has(f.tabla_referenciada))
        .map((f) => {
          const columna = t.columnas.find((c) => c.nombre === f.columna);
          const [multOrigen, multDestino] = multiplicidadesClave(t, f);
          return {
            id: `${t.nombre}.${f.columna}`,
            origen: t.nombre,
            destino: f.tabla_referenciada,
            filaOrigen: f.columna,
            filaDestino: f.columna_referenciada,
            etiqueta: f.al_borrar === "CASCADE" ? "cascada" : "",
            obligatoria: columna ? !columna.nulable : true,
            multOrigen,
            multDestino,
            composicion: f.al_borrar === "CASCADE" ? ("destino" as const) : null,
            descripcion: `${t.nombre}.${f.columna} → ${f.tabla_referenciada}.${f.columna_referenciada} (al borrar: ${f.al_borrar})`,
          };
        }),
    ),
  };
}

/** Rutas agrupadas por su primer segmento (`/sales/{id}` -> `sales`), en orden. */
export function rutasPorRecurso(rutas: Ruta[]): [string, Ruta[]][] {
  const grupos = new Map<string, Ruta[]>();
  for (const r of rutas) {
    const recurso = r.ruta.split("/").filter(Boolean)[0] ?? "/";
    grupos.set(recurso, [...(grupos.get(recurso) ?? []), r]);
  }
  return [...grupos.entries()];
}
