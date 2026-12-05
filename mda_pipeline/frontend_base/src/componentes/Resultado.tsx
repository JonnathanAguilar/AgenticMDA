import { useState } from "react";

import { etiquetaDeNombre, formatearValor, nombreCampo } from "../lib/formato";
import { graficoDe, type Grafico } from "../lib/informe";
import type { Campo, Operacion } from "../lib/modelo";

/**
 * La respuesta de una operación: una tabla si es una colección (con gráfico si es un
 * informe), una ficha si es un objeto.
 */
export function Resultado({ op, datos, exito = false }: { op: Operacion; datos: unknown; exito?: boolean }) {
  const campos = new Map<string, Campo>(op.salida.map((c) => [c.nombre, c]));

  if (Array.isArray(datos)) {
    if (datos.length === 0) {
      return (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center">
          <p className="font-medium">No hay registros</p>
          <p className="mt-1 text-sm text-slate-500">Cuando se registren, aparecerán aquí.</p>
        </div>
      );
    }
    const columnas = op.salida.length ? op.salida.map((c) => c.nombre) : Object.keys(datos[0] ?? {});
    const grafico = graficoDe(op, datos);
    return (
      <div className="flex flex-col gap-4">
        {grafico && <Barras grafico={grafico} campo={campos.get(grafico.columnaValor)} />}
        <Registros filas={datos as Record<string, unknown>[]} columnas={columnas} campos={campos} />
      </div>
    );
  }

  if (datos && typeof datos === "object") {
    return (
      <div className={`rounded-xl border p-4 ${exito ? "border-emerald-200 bg-emerald-50" : "border-slate-200 bg-white shadow-sm"}`}>
        {exito && <p className="mb-3 text-sm font-medium text-emerald-800">✓ Operación completada</p>}
        <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          {Object.entries(datos as Record<string, unknown>)
            .filter(([, valor]) => !Array.isArray(valor))
            .map(([clave, valor]) => (
              <div key={clave} className="flex justify-between gap-3 border-b border-slate-100 pb-1">
                <dt className="text-slate-600">{nombreCampo(campos.get(clave), clave)}</dt>
                <dd className="text-right font-medium">{formatearValor(valor, campos.get(clave))}</dd>
              </div>
            ))}
        </dl>
        {Object.entries(datos as Record<string, unknown>)
          .filter(([, valor]) => Array.isArray(valor))
          .map(([clave, valor]) => (
            <Lineas key={clave} titulo={nombreCampo(campos.get(clave), clave)} campo={campos.get(clave)} filas={valor as Record<string, unknown>[]} />
          ))}
      </div>
    );
  }

  return <p className="text-sm text-emerald-700">✓ Operación completada.</p>;
}

/** Con más filas que esto, el listado ofrece un buscador. */
const FILAS_PARA_BUSCAR = 5;

const sinTildes = (texto: string) =>
  texto
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase();

/**
 * Un listado: tabla en pantallas anchas y tarjetas en el móvil, donde una tabla de
 * muchas columnas obliga a desplazarse de lado. Con muchas filas, se puede buscar.
 */
function Registros({
  filas,
  columnas,
  campos,
}: {
  filas: Record<string, unknown>[];
  columnas: string[];
  campos: Map<string, Campo>;
}) {
  const [busqueda, setBusqueda] = useState("");
  const buscado = sinTildes(busqueda.trim());
  const visibles = buscado
    ? filas.filter((fila) => columnas.some((c) => sinTildes(formatearValor(fila[c], campos.get(c))).includes(buscado)))
    : filas;
  const numerico = (c: string) => campos.get(c)?.tipo === "decimal" || campos.get(c)?.tipo === "entero";
  const conteo = buscado
    ? `${visibles.length} de ${filas.length} registros`
    : `${filas.length} ${filas.length === 1 ? "registro" : "registros"}`;

  return (
    <div className="flex flex-col gap-3">
      {filas.length > FILAS_PARA_BUSCAR && (
        <label className="block">
          <span className="sr-only">Buscar en el listado</span>
          <input
            type="search"
            value={busqueda}
            onChange={(e) => setBusqueda(e.target.value)}
            placeholder="Buscar en el listado"
            className="w-full max-w-sm rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100"
          />
        </label>
      )}

      {/* Tarjetas en el móvil. */}
      <ul className="flex flex-col gap-2 sm:hidden">
        {visibles.map((fila, i) => (
          <li key={i} className="rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
            <dl className="flex flex-col gap-1 text-sm">
              {columnas.map((c) => (
                <div key={c} className="flex justify-between gap-3">
                  <dt className="text-slate-500">{nombreCampo(campos.get(c), c)}</dt>
                  <dd className={`text-right font-medium ${numerico(c) ? "tabular-nums" : ""}`}>
                    {formatearValor(fila[c], campos.get(c))}
                  </dd>
                </div>
              ))}
            </dl>
          </li>
        ))}
      </ul>

      {/* Tabla en pantallas anchas, con la cabecera fija al desplazarse. */}
      <div className="hidden max-h-[70vh] overflow-auto rounded-xl border border-slate-200 bg-white shadow-sm sm:block">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-slate-50 text-left text-xs text-slate-500">
            <tr>
              {columnas.map((c) => (
                <th key={c} className={`px-3 py-2 font-medium ${numerico(c) ? "text-right" : ""}`}>
                  {nombreCampo(campos.get(c), c)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visibles.map((fila, i) => (
              <tr key={i} className="border-t border-slate-100 hover:bg-slate-50">
                {columnas.map((c) => (
                  <td key={c} className={`px-3 py-2 ${numerico(c) ? "text-right tabular-nums" : ""}`}>
                    {formatearValor(fila[c], campos.get(c))}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {buscado && visibles.length === 0 ? (
        <p className="text-sm text-slate-500">Ningún registro coincide con «{busqueda}».</p>
      ) : (
        <p className="text-xs text-slate-500">{conteo}</p>
      )}
    </div>
  );
}

/** Las líneas de un documento dentro de su ficha (OE4, F10): la venta con lo que se vendió. */
function Lineas({ titulo, campo, filas }: { titulo: string; campo?: Campo; filas: Record<string, unknown>[] }) {
  const elementos = campo?.elementos ?? [];
  const columnas = elementos.length ? elementos.map((e) => e.nombre) : Object.keys(filas[0] ?? {});
  const porNombre = new Map(elementos.map((e) => [e.nombre, e]));
  return (
    <div className="mt-4">
      <p className="mb-2 text-sm font-medium text-slate-700">{titulo}</p>
      {filas.length === 0 ? (
        <p className="text-sm text-slate-500">Sin líneas.</p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500">
              <tr>
                {columnas.map((c) => (
                  <th key={c} className="px-3 py-2 font-medium">
                    {nombreCampo(porNombre.get(c), c)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filas.map((fila, i) => (
                <tr key={i} className="border-t border-slate-100">
                  {columnas.map((c) => (
                    <td key={c} className="px-3 py-2">
                      {formatearValor(fila[c], porNombre.get(c))}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** Barras horizontales en SVG: sin librerías, legibles en cualquier tamaño. */
function Barras({ grafico, campo }: { grafico: Grafico; campo?: Campo }) {
  const maximo = Math.max(...grafico.barras.map((b) => Math.abs(b.valor)), 1);
  return (
    <figure className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <figcaption className="mb-3 text-sm font-medium">
        {nombreCampo(campo, grafico.columnaValor)} por {etiquetaDeNombre(grafico.columnaEtiqueta).toLowerCase()}
      </figcaption>
      <div className="flex flex-col gap-1.5">
        {grafico.barras.map((b, i) => (
          <div key={`${b.etiqueta}-${i}`} className="grid grid-cols-[minmax(6rem,12rem)_1fr_auto] items-center gap-3 text-sm">
            <span className="break-words text-slate-600">
              {b.etiqueta}
            </span>
            <svg viewBox="0 0 100 8" preserveAspectRatio="none" className="h-4 w-full" role="img" aria-label={`${b.etiqueta}: ${b.valor}`}>
              <rect x="0" y="0" width="100" height="8" rx="1.5" className="fill-slate-100" />
              <rect x="0" y="0" width={(Math.abs(b.valor) / maximo) * 100} height="8" rx="1.5" className="fill-indigo-500" />
            </svg>
            <span className="text-right tabular-nums">{formatearValor(b.valor, campo)}</span>
          </div>
        ))}
      </div>
    </figure>
  );
}
