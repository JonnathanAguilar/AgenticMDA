import { useEffect, useMemo, useState } from "react";

import { consultar, listar } from "../lib/api";
import { etiquetaDeNombre, formatearValor, humanizar, nombreCampo, nombreDeEntidad } from "../lib/formato";
import { calcularLinea, totalDe, valorSugerido, type Catalogo, type Fila } from "../lib/lineas";
import type { Campo, Modelo } from "../lib/modelo";
import type { FilaLista, ValorFormulario } from "../lib/peticion";

const CONTROL =
  "w-full rounded-lg border bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 focus:outline-none";

type AlCambiar = (valor: ValorFormulario) => void;

const borde = (error?: string) => (error ? "border-red-400" : "border-slate-300");

/** Un campo del formulario, con el control que corresponde a su tipo y su error. */
const plano = (texto: string) =>
  texto
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[.\s]+$/, "")
    .trim();

/** La ayuda bajo el campo, solo si dice algo más que su nombre («Nombre del producto.» no). */
function ayudaDe(campo: Campo): string | null {
  const descripcion = campo.descripcion?.trim();
  if (!descripcion) return null;
  return plano(descripcion) === plano(nombreCampo(campo)) ? null : descripcion;
}

export function CampoFormulario({
  modelo,
  campo,
  valor,
  onCambio,
  errores = {},
  ruta,
}: {
  modelo: Modelo;
  campo: Campo;
  valor: ValorFormulario;
  onCambio: AlCambiar;
  /** Errores del formulario por ruta (`lines.0.quantity`). */
  errores?: Record<string, string>;
  ruta?: string;
}) {
  const id = `campo-${ruta ?? campo.nombre}`;
  const error = errores[ruta ?? campo.nombre];
  // Un sí o no se lee mejor con la casilla delante de la frase, que ya dice la pregunta.
  if (campo.tipo === "booleano" && !campo.referencia) {
    return (
      <div className="flex flex-col gap-1 sm:col-span-2">
        <label htmlFor={id} className="flex items-start gap-3 rounded-lg border border-slate-200 px-3 py-2.5 text-sm hover:bg-slate-50">
          <input
            id={id}
            type="checkbox"
            className="mt-0.5 size-4 shrink-0 accent-indigo-600"
            checked={valor === true}
            onChange={(e) => onCambio(e.target.checked)}
          />
          <span className="font-medium">
            {nombreCampo(campo)}
            {campo.obligatorio && <span className="text-red-600"> *</span>}
          </span>
        </label>
        {error && <p className="text-xs text-red-700">{error}</p>}
      </div>
    );
  }
  return (
    <div className={`flex flex-col gap-1 ${campo.tipo === "lista" ? "sm:col-span-2" : ""}`}>
      <label htmlFor={id} className="text-sm font-medium">
        {nombreCampo(campo)}
        {campo.obligatorio && <span className="text-red-600"> *</span>}
      </label>
      {campo.tipo === "lista" ? (
        <EditorLineas
          modelo={modelo}
          campo={campo}
          filas={Array.isArray(valor) ? valor : []}
          onCambio={onCambio}
          errores={errores}
        />
      ) : (
        <Control id={id} modelo={modelo} campo={campo} valor={valor} onCambio={onCambio} error={error} />
      )}
      {error ? (
        <p className="text-xs text-red-700">{error}</p>
      ) : (
        ayudaDe(campo) && <p className="text-xs text-slate-500">{ayudaDe(campo)}</p>
      )}
    </div>
  );
}

function Control({
  id,
  modelo,
  campo,
  valor,
  onCambio,
  error,
  sugerencia,
}: {
  id: string;
  modelo: Modelo;
  campo: Campo;
  valor: ValorFormulario;
  onCambio: AlCambiar;
  error?: string;
  sugerencia?: string;
}) {
  const texto = typeof valor === "string" ? valor : "";

  if (campo.referencia?.ruta) {
    return <SelectorReferencia id={id} modelo={modelo} campo={campo} valor={texto} onCambio={onCambio} error={error} />;
  }
  if (campo.referencia?.cabecera) {
    return <SelectorDeLinea id={id} modelo={modelo} campo={campo} valor={texto} onCambio={onCambio} error={error} />;
  }
  switch (campo.tipo) {
    case "booleano":
      return (
        <input id={id} type="checkbox" className="size-4" checked={valor === true} onChange={(e) => onCambio(e.target.checked)} />
      );
    case "opcion":
      return (
        <select id={id} className={`${CONTROL} ${borde(error)}`} value={texto} onChange={(e) => onCambio(e.target.value)}>
          <option value="">— elegir —</option>
          {campo.opciones.map((o) => (
            <option key={o} value={o}>
              {humanizar(campo.opciones_etiquetas?.[o] ?? o)}
            </option>
          ))}
        </select>
      );
    case "json":
      return (
        <textarea
          id={id}
          className={`${CONTROL} ${borde(error)} font-mono`}
          rows={3}
          value={texto}
          onChange={(e) => onCambio(e.target.value)}
        />
      );
    default:
      return (
        <input
          id={id}
          className={`${CONTROL} ${borde(error)}`}
          value={texto}
          aria-invalid={Boolean(error)}
          onChange={(e) => onCambio(e.target.value)}
          {...atributosDeEntrada(campo)}
          {...(sugerencia ? { placeholder: sugerencia } : {})}
        />
      );
  }
}

function atributosDeEntrada(campo: Campo): React.InputHTMLAttributes<HTMLInputElement> {
  const regla = campo.validacion;
  switch (campo.tipo) {
    case "entero":
      return {
        type: "number",
        step: 1,
        inputMode: "numeric",
        min: regla?.min !== undefined ? (regla.min_exclusivo ? regla.min + 1 : regla.min) : undefined,
        max: regla?.max !== undefined ? (regla.max_exclusivo ? regla.max - 1 : regla.max) : undefined,
      };
    case "decimal":
      return { type: "text", inputMode: "decimal", placeholder: "0.00" };
    case "fecha":
      return { type: "date" };
    case "fecha_hora":
      return { type: "datetime-local" };
    case "mes":
      // AAAA-MM, el formato que valida la API generada.
      return { type: "month", placeholder: "2026-10" };
    default:
      // La longitud que fija el negocio (un RUC: 13 caracteres) también se avisa al escribir.
      return { type: "text", minLength: regla?.longitud_minima, maxLength: regla?.longitud_maxima };
  }
}

/** Las filas de la entidad referenciada (para elegir y para copiar su precio). */
function useFilas(modelo: Modelo, ruta: string | undefined): Fila[] | null {
  const [filas, setFilas] = useState<Fila[] | null>(null);
  useEffect(() => {
    if (ruta) void listar(modelo, ruta).then(setFilas);
  }, [modelo, ruta]);
  return ruta ? filas : [];
}

/** Selector cargado desde el listado de la entidad referenciada (`product_id` -> productos). */
function SelectorReferencia({
  id,
  modelo,
  campo,
  valor,
  onCambio,
  error,
}: {
  id: string;
  modelo: Modelo;
  campo: Campo;
  valor: string;
  onCambio: AlCambiar;
  error?: string;
}) {
  const referencia = campo.referencia!;
  const opciones = useFilas(modelo, referencia.ruta);
  const clave = referencia.campo_valor ?? "id";
  return (
    <select id={id} className={`${CONTROL} ${borde(error)}`} value={valor} onChange={(e) => onCambio(e.target.value)}>
      <option value="">
        {opciones === null ? "Cargando…" : opciones.length ? `— elegir ${nombreCampo(campo).toLowerCase()} —` : "— no hay registros —"}
      </option>
      {(opciones ?? []).map((o) => (
        <option key={String(o[clave])} value={String(o[clave])}>
          {nombreDeFila(o, referencia.campos_etiqueta ?? [referencia.campo_etiqueta ?? clave], clave)}
        </option>
      ))}
    </select>
  );
}

/** «Camiseta · L · azul (#10)»: los campos que distinguen la fila, sin los vacíos. */
function nombreDeFila(fila: Fila, campos: string[], clave: string): string {
  const partes = campos.map((c) => fila[c]).filter((v) => v !== null && v !== undefined && v !== "");
  return `${partes.length ? partes.map(String).join(" · ") : String(fila[clave])} (#${String(fila[clave])})`;
}

/**
 * La línea de un documento (OE4, F10): primero la venta, luego una de sus líneas. Antes la
 * devolución pedía un «Sale line id» que ninguna pantalla mostraba.
 */
function SelectorDeLinea({
  id,
  modelo,
  campo,
  valor,
  onCambio,
  error,
}: {
  id: string;
  modelo: Modelo;
  campo: Campo;
  valor: string;
  onCambio: AlCambiar;
  error?: string;
}) {
  const cabecera = campo.referencia!.cabecera!;
  const documentos = useFilas(modelo, cabecera.ruta);
  const clave = cabecera.campo_valor ?? "id";
  const [documento, setDocumento] = useState("");
  const [lineas, setLineas] = useState<Fila[] | null>(null);
  const catalogos = useCatalogos(modelo, lineas);
  useEffect(() => {
    if (!documento) {
      setLineas(null);
      return;
    }
    const ruta = cabecera.consulta.replace(`{${cabecera.parametro}}`, encodeURIComponent(documento));
    void consultar(modelo, ruta).then((fila) => {
      const valor = fila?.[cabecera.campo_lineas];
      setLineas(Array.isArray(valor) ? (valor as Fila[]) : []);
    });
  }, [modelo, documento, cabecera.consulta, cabecera.parametro, cabecera.campo_lineas]);
  return (
    <div className="flex flex-col gap-2">
      <select
        id={`${id}-cabecera`}
        className={`${CONTROL} border-slate-300`}
        value={documento}
        onChange={(e) => {
          setDocumento(e.target.value);
          onCambio("");
        }}
      >
        <option value="">
          {documentos === null ? "Cargando…" : documentos.length ? `— elegir ${nombreDeEntidad(cabecera.entidad).toLowerCase()} —` : "— no hay registros —"}
        </option>
        {(documentos ?? []).map((o) => (
          <option key={String(o[clave])} value={String(o[clave])}>
            {nombreDeFila(o, cabecera.campos_etiqueta ?? [clave], clave)}
          </option>
        ))}
      </select>
      <select
        id={id}
        className={`${CONTROL} ${borde(error)}`}
        value={valor}
        disabled={!documento}
        onChange={(e) => onCambio(e.target.value)}
      >
        <option value="">{!documento ? "— primero elige el documento —" : lineas === null ? "Cargando…" : "— elegir la línea —"}</option>
        {(lineas ?? []).map((l) => (
          <option key={String(l.id)} value={String(l.id)}>
            {descripcionDeLinea(l, catalogos)}
          </option>
        ))}
      </select>
    </div>
  );
}

/** Los nombres de las filas que las líneas referencian (el producto de cada línea). */
function useCatalogos(modelo: Modelo, lineas: Fila[] | null): Record<string, Record<string, Fila>> {
  const [catalogos, setCatalogos] = useState<Record<string, Record<string, Fila>>>({});
  const entidades = useMemo(() => {
    const claves = new Set<string>();
    for (const l of lineas ?? []) for (const k of Object.keys(l)) if (k.endsWith("_id")) claves.add(k);
    return [...claves];
  }, [lineas]);
  useEffect(() => {
    for (const foranea of entidades) {
      const entidad = foranea.slice(0, -3);
      const ref = referenciaDe(modelo, entidad);
      if (!ref?.ruta) continue;
      void listar(modelo, ref.ruta).then((filas) =>
        setCatalogos((c) => ({
          ...c,
          [foranea]: Object.fromEntries(
            filas.map((f) => [String(f[ref.campo_valor ?? "id"]), { ...f, __nombre: nombreDeFila(f, ref.campos_etiqueta ?? [ref.campo_etiqueta ?? "id"], ref.campo_valor ?? "id") }]),
          ),
        })),
      );
    }
  }, [modelo, entidades]);
  return catalogos;
}

/** La referencia a `entidad` que declara algún campo del modelo (para nombrar sus filas). */
function referenciaDe(modelo: Modelo, entidad: string) {
  for (const e of modelo.entidades) {
    for (const op of e.operaciones) {
      for (const c of [...op.entrada, ...op.entrada.flatMap((x) => x.elementos ?? [])]) {
        if (c.referencia?.entidad === entidad && c.referencia.ruta) return c.referencia;
      }
    }
  }
  return undefined;
}

/** «Arroz · cantidad 10 · 1.50» para elegir qué se devuelve. */
function descripcionDeLinea(linea: Fila, catalogos: Record<string, Record<string, Fila>>): string {
  const referencias = Object.entries(linea)
    .filter(([k]) => k.endsWith("_id") && catalogos[k])
    .map(([k, v]) => String(catalogos[k][String(v)]?.__nombre ?? `#${String(v)}`).replace(/ \(#\d+\)$/, ""));
  const cantidad = linea.quantity ?? linea.cantidad;
  const precio = linea.unit_price ?? linea.precio_unitario;
  return [
    ...referencias,
    cantidad !== undefined ? `cantidad ${String(cantidad)}` : null,
    precio !== undefined ? `a ${String(precio)}` : null,
    `(línea #${String(linea.id)})`,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** Editor de líneas de una venta o compra, con importes y total según el PIM. */
function EditorLineas({
  modelo,
  campo,
  filas,
  onCambio,
  errores,
}: {
  modelo: Modelo;
  campo: Campo;
  filas: FilaLista[];
  onCambio: AlCambiar;
  errores: Record<string, string>;
}) {
  const elementos = campo.elementos ?? [];
  const calculados = campo.calculados ?? [];
  const referencias = elementos.filter((e) => e.referencia?.ruta);
  // Una consulta por entidad referenciada, compartida por todas las líneas.
  const rutas = useMemo(() => [...new Set(referencias.map((r) => r.referencia!.ruta!))], [referencias]);
  const [catalogo, setCatalogo] = useState<Catalogo>({});
  useEffect(() => {
    for (const r of referencias) {
      const { entidad, ruta, campo_valor } = r.referencia!;
      void listar(modelo, ruta!).then((lista) =>
        setCatalogo((c) => ({ ...c, [entidad]: Object.fromEntries(lista.map((f) => [String(f[campo_valor ?? "id"]), f])) })),
      );
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modelo, rutas.join("|")]);

  if (elementos.length === 0) {
    return <p className="text-sm text-slate-500">Lista de valores sin estructura conocida.</p>;
  }
  const actualizar = (indice: number, nombre: string, valor: ValorFormulario) =>
    onCambio(filas.map((f, i) => (i === indice ? { ...f, [nombre]: valor as string | boolean } : f)));
  const totales = calculados.map((c) => ({ campo: c.campo, valor: totalDe(c.campo, filas, elementos, calculados, catalogo) }));

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table className="w-full text-sm">
        <thead className="bg-slate-50 text-left text-xs text-slate-500">
          <tr>
            <th className="w-8 px-2 py-2 font-medium">#</th>
            {elementos.map((e) => (
              <th key={e.nombre} className="px-2 py-2 font-medium">
                {nombreCampo(e)}
                {e.obligatorio && <span className="text-red-600"> *</span>}
              </th>
            ))}
            {calculados.map((c) => (
              <th key={c.campo} className="px-2 py-2 text-right font-medium">
                {c.etiqueta ?? etiquetaDeNombre(c.campo)}
              </th>
            ))}
            <th className="w-10" />
          </tr>
        </thead>
        <tbody>
          {filas.length === 0 && (
            <tr>
              <td colSpan={elementos.length + calculados.length + 2} className="px-3 py-4 text-center text-slate-500">
                Todavía no hay líneas.
              </td>
            </tr>
          )}
          {filas.map((fila, indice) => {
            const calculado = calcularLinea(fila, elementos, calculados, catalogo);
            return (
              <tr key={indice} className="border-t border-slate-100 align-top">
                <td className="px-2 py-2 text-slate-400">{indice + 1}</td>
                {elementos.map((e) => {
                  const ruta = `${campo.nombre}.${indice}.${e.nombre}`;
                  const sugerido = valorSugerido(e, fila, elementos, catalogo);
                  if (e.solo_lectura) {
                    // Lo pone el sistema (el precio vigente): se muestra, no se escribe.
                    return (
                      <td key={e.nombre} className="min-w-24 px-2 py-2 text-right tabular-nums text-slate-600" title={e.descripcion}>
                        {sugerido !== undefined && sugerido !== null ? formatearValor(sugerido, e) : "—"}
                      </td>
                    );
                  }
                  return (
                    <td key={e.nombre} className="min-w-32 px-2 py-2">
                      <Control
                        id={`campo-${ruta}`}
                        modelo={modelo}
                        campo={e}
                        valor={fila[e.nombre]}
                        error={errores[ruta]}
                        sugerencia={sugerido !== undefined && sugerido !== null ? `${formatearValor(sugerido, e)} (del catálogo)` : undefined}
                        onCambio={(valor) => actualizar(indice, e.nombre, valor)}
                      />
                      {errores[ruta] && <p className="mt-1 text-xs text-red-700">{errores[ruta]}</p>}
                    </td>
                  );
                })}
                {calculados.map((c) => (
                  <td key={c.campo} className="px-2 py-2 text-right tabular-nums">
                    {calculado[c.campo] === null ? "—" : formatearValor(String(calculado[c.campo]), { tipo: "decimal" } as Campo)}
                  </td>
                ))}
                <td className="px-2 py-2">
                  <button
                    type="button"
                    aria-label={`Quitar la línea ${indice + 1}`}
                    className="text-slate-400 hover:text-red-600"
                    onClick={() => onCambio(filas.filter((_, i) => i !== indice))}
                  >
                    ✕
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
        <tfoot className="border-t border-slate-200 bg-slate-50">
          <tr>
            <td colSpan={elementos.length + 1} className="px-2 py-2">
              <button
                type="button"
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm hover:bg-slate-100"
                onClick={() => onCambio([...filas, {}])}
              >
                + Agregar línea
              </button>
            </td>
            {totales.map((t) => (
              <td key={t.campo} className="px-2 py-2 text-right font-semibold tabular-nums">
                {t.valor === null || filas.length === 0 ? "—" : formatearValor(String(t.valor), { tipo: "decimal" } as Campo)}
              </td>
            ))}
            <td />
          </tr>
        </tfoot>
      </table>
    </div>
  );
}
