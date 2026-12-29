/** Qué falló en la Macro-QA y en qué capa se corrige (lógica pura). */

import type { ArtefactoCodigo, InformeDocker, OrigenCuerpo, SondaInforme } from "./artefactos";
import type { Capa } from "./eventos";

export type OrigenFallo =
  | "cuerpo_llm" // lo escribió el agente de código: se regenera en CODE
  | "contrato_pim" // el cuerpo hace lo que dice el PIM: el contrato está incompleto o es incorrecto
  | "regla_sin_traza" // la base o el servicio rechazó algo que el PIM no declara
  | "plantilla" // defecto del motor (prototipo): no lo corrige el usuario
  | "oraculo" // el criterio esperaba un valor mal calculado: el sistema respondió bien (OE4, F11)
  | "regla_sin_cumplir" // una sonda negativa: el sistema aceptó lo que el negocio prohíbe (OE4)
  | "desconocido";

export interface Fallo {
  /** Clave estable para la lista. */
  clave: string;
  tipo: "sonda" | "criterio" | "arranque" | "negativa";
  operacion: string | null;
  nombreOperacion: string | null;
  ruta: string | null;
  titulo: string;
  mensaje: string;
  origen: OrigenFallo;
  /** La capa donde se corrige; null si no la corrige el usuario o no se sabe. */
  capa: Capa | null;
  sugerencia: string;
}

export const ETIQUETA_ORIGEN: Record<OrigenFallo, string> = {
  cuerpo_llm: "cuerpo escrito por el modelo",
  contrato_pim: "contrato del PIM",
  regla_sin_traza: "regla que el PIM no declara",
  plantilla: "plantilla del motor",
  oraculo: "criterio inconsistente (oráculo)",
  regla_sin_cumplir: "regla del negocio que el sistema no hace cumplir",
  desconocido: "origen desconocido",
};

const SUGERENCIA: Record<OrigenFallo, (op: string | null) => string> = {
  cuerpo_llm: (op) =>
    `En el chat de CODE pide regenerar el cuerpo de ${op ?? "la operación"}; si el comportamiento esperado no está en su contrato, corrígelo en el PIM.`,
  contrato_pim: (op) =>
    `El código hace lo que dice el PIM. Revisa las pre y postcondiciones de ${op ?? "la operación"} y usa «Editar y lanzar desde este PIM».`,
  regla_sin_traza: (op) =>
    `El sistema rechazó datos por una regla que el PIM no declara. Agrégala como precondición o invariante de ${op ?? "la operación"} en el PIM.`,
  plantilla: () => "Es un defecto de una plantilla del motor, no del modelo: anótalo como hallazgo; no se corrige desde la ejecución.",
  oraculo: () =>
    "El sistema respondió el resultado correcto de la cuenta que el propio criterio escribe: el valor esperado estaba mal calculado. Corrige el criterio, no el modelo.",
  regla_sin_cumplir: (op) =>
    `El sistema aceptó lo que el negocio prohíbe. Agrega la precondición o la invariante que falta a ${op ?? "la operación"} en el PIM.`,
  desconocido: () => "El informe no permite saber el origen. Revisa el detalle y los logs de Docker.",
};

const CAPA: Record<OrigenFallo, Capa | null> = {
  cuerpo_llm: "CODE",
  contrato_pim: "PIM",
  regla_sin_traza: "PIM",
  plantilla: null,
  oraculo: null,
  regla_sin_cumplir: "PIM",
  desconocido: null,
};

const FALLAN = new Set<SondaInforme["clasificacion"]>([
  "codigo_inesperado",
  "rechazo_4xx",
  "rechazo_contrato",
  "rechazo_no_trazable",
  "error_5xx",
  "sin_respuesta",
]);

function origenDeOperacion(
  operacion: string | null,
  cuerpos: Map<string, OrigenCuerpo>,
  atribucion: SondaInforme["atribucion"] = null,
): OrigenFallo {
  if (atribucion === "plantilla") return "plantilla";
  const cuerpo = operacion ? cuerpos.get(operacion) : undefined;
  if (cuerpo === "llm" || atribucion === "modelo") return "cuerpo_llm";
  if (cuerpo === "ocl" || cuerpo === "plantilla" || atribucion === "derivado") return "contrato_pim";
  return "desconocido";
}

function fallo(base: Omit<Fallo, "capa" | "sugerencia">): Fallo {
  return { ...base, capa: CAPA[base.origen], sugerencia: SUGERENCIA[base.origen](base.operacion) };
}

/** Los fallos del informe, de los que el usuario puede corregir a los que no, y por operación. */
export function diagnosticarFallos(informe: InformeDocker, codigo?: ArtefactoCodigo | null): Fallo[] {
  const cuerpos = new Map((codigo?.cuerpos ?? []).map((c) => [c.operacion, c.origen] as const));
  const nombres = new Map((codigo?.cuerpos ?? []).map((c) => [c.operacion, c.nombre] as const));
  const lista: Fallo[] = [];

  if (informe.excepcion_arranque || informe.atribucion_arranque) {
    lista.push(
      fallo({
        clave: "arranque",
        tipo: "arranque",
        operacion: null,
        nombreOperacion: null,
        ruta: null,
        titulo: "El servicio no arrancó",
        mensaje: [informe.archivo_del_fallo_arranque, informe.excepcion_arranque].filter(Boolean).join(": "),
        origen:
          informe.atribucion_arranque === "plantilla"
            ? "plantilla"
            : informe.atribucion_arranque === "modelo"
              ? "cuerpo_llm"
              : informe.atribucion_arranque === "derivado"
                ? "contrato_pim"
                : "desconocido",
      }),
    );
  }

  informe.sondas.forEach((sonda, i) => {
    const incumplidas = (sonda.postcondiciones ?? []).filter((p) => p.cumple === false);
    if (!FALLAN.has(sonda.clasificacion) && incumplidas.length === 0) return;
    const origen =
      sonda.clasificacion === "rechazo_no_trazable"
        ? "regla_sin_traza"
        : origenDeOperacion(sonda.origen_pim, cuerpos, sonda.atribucion);
    const mensaje = sonda.excepcion
      ? [sonda.archivo_del_fallo, sonda.excepcion].filter(Boolean).join(": ")
      : incumplidas.length > 0 && !FALLAN.has(sonda.clasificacion)
        ? `No se cumple la postcondición: ${incumplidas.map((p) => p.texto).join("; ")}`
        : sonda.extracto.slice(0, 300) || `Respondió ${sonda.codigo_obtenido ?? "sin respuesta"}`;
    lista.push(
      fallo({
        clave: `sonda-${i}`,
        tipo: "sonda",
        operacion: sonda.origen_pim,
        nombreOperacion: nombres.get(sonda.origen_pim) ?? null,
        ruta: `${sonda.metodo} ${sonda.ruta}`,
        titulo: FALLAN.has(sonda.clasificacion)
          ? `Esperaba ${sonda.codigo_esperado}, obtuvo ${sonda.codigo_obtenido ?? "sin respuesta"}`
          : "Respondió bien, pero no deja los datos como dice el PIM",
        mensaje,
        origen,
      }),
    );
  });

  for (const criterio of informe.aceptacion?.criterios ?? []) {
    if (criterio.estado !== "no_cumple") continue;
    const pasos = criterio.pasos ?? [];
    // El paso que falló decide; si ninguno falló (el resultado no era el esperado), el último.
    const operacion = (pasos.find((p) => !p.correcto) ?? pasos.at(-1))?.operacion ?? null;
    lista.push(
      fallo({
        clave: `criterio-${criterio.historia}-${criterio.criterio}`,
        tipo: "criterio",
        operacion,
        nombreOperacion: operacion ? (nombres.get(operacion) ?? null) : null,
        ruta: null,
        titulo: `Criterio ${criterio.criterio} de ${criterio.historia} no se cumple`,
        mensaje: [criterio.texto, criterio.motivo].filter(Boolean).join(" — "),
        // F11 (OE4): si el sistema dio el resultado correcto de la cuenta del criterio, el
        // defecto es del oráculo y no del contrato del PIM.
        origen: criterio.causa === "criterio_inconsistente" ? "oraculo" : origenDeOperacion(operacion, cuerpos),
      }),
    );
  }

  (informe.negativas ?? []).forEach((negativa, i) => {
    if (negativa.conforme) return;
    lista.push(
      fallo({
        clave: `negativa-${i}`,
        tipo: "negativa",
        operacion: negativa.origen_pim,
        nombreOperacion: nombres.get(negativa.origen_pim) ?? null,
        ruta: `${negativa.metodo} ${negativa.ruta}`,
        titulo: `Regla no cumplida (${negativa.familia.replace(/_/g, " ")}): ${negativa.mutacion}`,
        mensaje: negativa.detalle,
        origen: "regla_sin_cumplir",
      }),
    );
  });

  const orden: OrigenFallo[] = [
    "cuerpo_llm",
    "regla_sin_cumplir",
    "contrato_pim",
    "regla_sin_traza",
    "desconocido",
    "oraculo",
    "plantilla",
  ];
  return lista.sort((a, b) => orden.indexOf(a.origen) - orden.indexOf(b.origen));
}
