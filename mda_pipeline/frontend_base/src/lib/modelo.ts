/** Modelo que interpreta la app, generado desde el PSM y el PIM (`services/modelo_frontend.py`). */

export type TipoCampo =
  | "texto"
  | "entero"
  | "decimal"
  | "booleano"
  | "fecha"
  | "fecha_hora"
  | "mes"
  | "opcion"
  | "json"
  | "lista";

export interface Referencia {
  entidad: string;
  /** Ruta de listado de la entidad destino, si la API tiene una. */
  ruta?: string;
  campo_valor?: string;
  campo_etiqueta?: string;
  /** OE4: los campos que nombran cada fila (su identificador natural: nombre, talla, color). */
  campos_etiqueta?: string[];
  /** OE4 (F10): una línea se elige desde su cabecera (la venta) y luego entre sus líneas. */
  cabecera?: CabeceraDeLinea;
}

export interface CabeceraDeLinea {
  entidad: string;
  ruta: string;
  campo_valor?: string;
  campos_etiqueta?: string[];
  /** La consulta de la cabecera, que devuelve sus líneas (`/sales/{sale_id}`). */
  consulta: string;
  parametro: string;
  campo_lineas: string;
}

/** Límites sacados de los CHECK del PSM (C6): la pantalla avisa antes de enviar. */
export interface Validacion {
  min?: number;
  min_exclusivo?: boolean;
  max?: number;
  max_exclusivo?: boolean;
  no_vacio?: boolean;
  /** Caracteres que fija el negocio (`char_length(tax_id) = 13`): un RUC tiene 13. */
  longitud_minima?: number;
  longitud_maxima?: number;
}

/** Un atributo de la línea que calcula el sistema: `line_amount = quantity * unit_price`. */
export interface Calculado {
  campo: string;
  etiqueta?: string;
  operador: "*" | "+" | "-";
  operandos: string[];
}

export interface Campo {
  nombre: string;
  tipo: TipoCampo;
  obligatorio: boolean;
  opciones: string[];
  descripcion: string;
  referencia: Referencia | null;
  /** Campos de cada elemento, si es una lista de una entidad (las líneas de una venta). */
  elementos?: Campo[];
  /** De una lista de líneas: lo que el sistema calcula en cada línea. */
  calculados?: Calculado[];
  validacion?: Validacion | null;
  /** Si falta, el sistema lo copia de la fila referenciada (el precio del producto). */
  copia_de?: { foranea: string; atributo: string } | null;
  /** OE4: el nombre del campo en el idioma del negocio («Precio de venta»). */
  etiqueta?: string;
  /** OE4 (F2/F3): lo pone el sistema; la pantalla lo muestra pero no lo envía. */
  solo_lectura?: boolean;
  /** OE4 (F13): cómo se muestra cada opción, con la palabra del CIM («galón»). */
  opciones_etiquetas?: Record<string, string>;
}

export type Metodo = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export type Naturaleza = "creacion" | "consulta" | "listado" | "actualizacion" | "eliminacion" | "accion";

export interface Operacion {
  identificador: string;
  nombre: string;
  /** C6: qué hace con su entidad; agrupa el menú. */
  naturaleza?: Naturaleza;
  /** C6: lo que dice el menú, en el idioma del negocio. */
  etiqueta?: string;
  /** C6: una lectura que devuelve cifras calculadas: tabla y gráfico. */
  informe?: boolean;
  origen_cim: string | null;
  descripcion: string;
  metodo: Metodo;
  ruta: string;
  parametros_ruta: string[];
  envio: "query" | "cuerpo";
  coleccion: boolean;
  codigo_exito: number;
  entrada: Campo[];
  salida: Campo[];
}

export interface Entidad {
  id: string;
  /** C6: el término del glosario del CIM («Venta»). */
  nombre?: string;
  descripcion: string;
  operaciones: Operacion[];
}

/** Acceso por roles (C5): los actores del CIM y las operaciones de cada uno. */
export interface Acceso {
  roles: { identificador: string; nombre: string }[];
  /** operación -> roles que la pueden ejecutar */
  permisos: Record<string, string[]>;
  /** El rol que administra las cuentas (ADR-054). */
  administrador?: string | null;
}

export interface Modelo {
  version: number;
  titulo: string;
  resumen: string;
  estilo: string;
  api_base: string;
  /** Null si el sistema no pide sesión. */
  acceso?: Acceso | null;
  entidades: Entidad[];
}

/** Una consulta sin entradas obligatorias se ejecuta sola al abrir la página. */
export function seCargaSola(op: Operacion): boolean {
  return op.metodo === "GET" && !op.entrada.some((c) => c.obligatorio);
}
