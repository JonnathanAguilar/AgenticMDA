"use client";

import { Check, Plus, Trash2, X } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { nuevoAtributo, tiposDeMarca } from "@/lib/modelo-edicion";
import {
  CARDINALIDADES,
  TIPOS_LOGICOS,
  type Atributo,
  type Cardinalidad,
  type ClaveForanea,
  type Columna,
  type Entidad,
  type Relacion,
  type Tabla,
  type TipoLogico,
} from "@/lib/modelo-visual";
import { cn } from "@/lib/utils";

/** Paneles de edición: trabajan sobre un borrador y lo entregan al pulsar «Aplicar». */

const SELECT =
  "h-7 w-full rounded-md border bg-background px-1.5 text-xs focus-visible:ring-3 focus-visible:ring-ring/50";
const CAMPO = "h-7 text-xs";

const ACCIONES = ["RESTRICT", "CASCADE", "SET NULL", "NO ACTION"] as const;
const DESCRIPCION_ACCION: Record<string, string> = {
  RESTRICT: "impedir el borrado",
  CASCADE: "borrar también estas filas",
  "SET NULL": "dejar la referencia vacía",
  "NO ACTION": "no hacer nada",
};
const DESCRIPCION_CARDINALIDAD: Record<Cardinalidad, string> = {
  uno_a_uno: "uno a uno",
  uno_a_muchos: "uno a muchos",
  muchos_a_uno: "muchos a uno",
  muchos_a_muchos: "muchos a muchos",
};

export function PanelEdicion({
  titulo,
  subtitulo,
  onCerrar,
  children,
}: {
  titulo: string;
  subtitulo?: string;
  onCerrar: () => void;
  children: React.ReactNode;
}) {
  return (
    <aside className="flex max-h-full min-h-0 flex-col rounded-lg border bg-card shadow-lg">
      <div className="flex items-start justify-between gap-2 border-b p-3">
        <div>
          <p className="font-mono text-sm font-semibold">{titulo}</p>
          {subtitulo && <p className="text-xs text-muted-foreground">{subtitulo}</p>}
        </div>
        <Button type="button" size="icon-sm" variant="ghost" aria-label="Cerrar" onClick={onCerrar}>
          <X className="size-4" />
        </Button>
      </div>
      <div className="flex flex-col gap-3 overflow-y-auto p-3">{children}</div>
    </aside>
  );
}

/** Cómo editar, en una línea: el editor solo aparece, sobre el diagrama, al elegir algo. */
export function AyudaEdicion({ variante }: { variante: "entidad" | "tabla" }) {
  return variante === "entidad" ? (
    <p className="text-xs text-muted-foreground">
      Pulsa una entidad o una línea para editarla; arrastra desde el borde derecho de una entidad hasta otra para
      relacionarlas. El Micro-QA valida al aprobar.
    </p>
  ) : (
    <p className="text-xs text-muted-foreground">
      El PSM se deriva del PIM: pulsa una tabla para ajustar tipos y longitudes, o una línea para decidir qué pasa al
      borrar. Nombres, columnas y relaciones se cambian en el PIM.
    </p>
  );
}

function Acciones({
  onAplicar,
  onEliminar,
  etiquetaEliminar,
  deshabilitado,
}: {
  onAplicar: () => void;
  onEliminar?: () => void;
  etiquetaEliminar?: string;
  deshabilitado?: boolean;
}) {
  return (
    <div className="sticky -bottom-3 -mb-3 flex flex-wrap gap-2 border-t bg-card py-3">
      <Button type="button" size="sm" onClick={onAplicar} disabled={deshabilitado}>
        <Check className="size-4" /> Aplicar
      </Button>
      {onEliminar && (
        <Button type="button" size="sm" variant="ghost" className="text-destructive" onClick={onEliminar}>
          <Trash2 className="size-4" /> {etiquetaEliminar ?? "Eliminar"}
        </Button>
      )}
    </div>
  );
}

function Casilla({
  etiqueta,
  marcada,
  onCambio,
}: {
  etiqueta: string;
  marcada: boolean;
  onCambio: (valor: boolean) => void;
}) {
  return (
    <label className="flex items-center gap-1 text-xs whitespace-nowrap">
      <input type="checkbox" checked={marcada} onChange={(e) => onCambio(e.target.checked)} />
      {etiqueta}
    </label>
  );
}

const esIdentificador = (s: string) => /^[a-z][a-z0-9_]*$/.test(s);

// --------------------------------------------------------------------------
// PIM
// --------------------------------------------------------------------------

export function EditorEntidad({
  entidad,
  onAplicar,
}: {
  entidad: Entidad;
  onAplicar: (entidad: Entidad) => void;
}) {
  const [descripcion, setDescripcion] = useState(entidad.descripcion);
  const [atributos, setAtributos] = useState<Atributo[]>(entidad.atributos);
  const cambiar = (i: number, cambios: Partial<Atributo>) =>
    setAtributos((lista) => lista.map((a, j) => (j === i ? { ...a, ...cambios } : a)));
  const invalidos = atributos.filter((a) => !esIdentificador(a.nombre)).map((a) => a.nombre);

  return (
    <>
      <p className="text-xs text-muted-foreground">
        El nombre de la entidad viene del glosario del CIM y no se cambia aquí.
      </p>
      <div className="flex flex-col gap-1">
        <Label className="text-xs">Descripción</Label>
        <Textarea value={descripcion} onChange={(e) => setDescripcion(e.target.value)} className="min-h-14 text-xs" />
      </div>
      <div className="flex flex-col gap-2">
        <Label className="text-xs">Atributos</Label>
        {atributos.map((a, i) => (
          <div key={i} className="flex flex-col gap-1 rounded-md border p-2">
            <div className="flex gap-1">
              <Input
                value={a.nombre}
                onChange={(e) => cambiar(i, { nombre: e.target.value })}
                aria-invalid={!esIdentificador(a.nombre)}
                className={cn(CAMPO, "font-mono")}
                aria-label="Nombre del atributo"
              />
              <select
                value={a.tipo_logico}
                onChange={(e) => {
                  const tipo = e.target.value as TipoLogico;
                  // La longitud solo aplica a los textos: el Micro-QA rechaza el resto.
                  cambiar(i, tipo === "texto" ? { tipo_logico: tipo } : { tipo_logico: tipo, longitud_minima: null, longitud_maxima: null });
                }}
                className={cn(SELECT, "w-28 shrink-0")}
                aria-label="Tipo"
              >
                {(Object.keys(TIPOS_LOGICOS) as TipoLogico[]).map((t) => (
                  <option key={t} value={t}>
                    {TIPOS_LOGICOS[t]}
                  </option>
                ))}
              </select>
              <Button
                type="button"
                size="icon-sm"
                variant="ghost"
                aria-label={`Quitar ${a.nombre}`}
                onClick={() => setAtributos((lista) => lista.filter((_, j) => j !== i))}
              >
                <Trash2 className="size-3.5" />
              </Button>
            </div>
            {a.tipo_logico === "enumeracion" && (
              <Input
                value={a.valores_admitidos.join(", ")}
                onChange={(e) =>
                  cambiar(i, {
                    valores_admitidos: e.target.value
                      .split(",")
                      .map((v) => v.trim())
                      .filter(Boolean),
                  })
                }
                placeholder="valores posibles, separados por coma"
                className={CAMPO}
              />
            )}
            {a.tipo_logico === "texto" && (
              <div className="flex items-center gap-1">
                <Input
                  type="number"
                  min={1}
                  value={a.longitud_minima ?? ""}
                  onChange={(e) => cambiar(i, { longitud_minima: e.target.value ? Number(e.target.value) : null })}
                  placeholder="mín. caracteres"
                  className={CAMPO}
                  aria-label="Longitud mínima"
                />
                <Input
                  type="number"
                  min={1}
                  value={a.longitud_maxima ?? ""}
                  onChange={(e) => cambiar(i, { longitud_maxima: e.target.value ? Number(e.target.value) : null })}
                  placeholder="máx. caracteres"
                  className={CAMPO}
                  aria-label="Longitud máxima"
                />
              </div>
            )}
            {a.tipo_logico !== "referencia" && a.tipo_logico !== "lista" && (
              <Input
                value={a.valor_inicial ?? ""}
                onChange={(e) => cambiar(i, { valor_inicial: e.target.value || null })}
                placeholder={a.tipo_logico.startsWith("fecha") ? "valor inicial (opcional, 'ahora')" : "valor inicial (opcional)"}
                className={CAMPO}
                aria-label="Valor inicial del atributo"
              />
            )}
            <div className="flex items-center gap-2">
              <Input
                value={a.descripcion}
                onChange={(e) => cambiar(i, { descripcion: e.target.value })}
                placeholder="qué representa"
                className={CAMPO}
                aria-label="Descripción del atributo"
              />
              <Casilla etiqueta="obligatorio" marcada={a.obligatorio} onCambio={(v) => cambiar(i, { obligatorio: v })} />
            </div>
          </div>
        ))}
        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={() => setAtributos((lista) => [...lista, nuevoAtributo(lista)])}
        >
          <Plus className="size-4" /> Agregar atributo
        </Button>
      </div>
      {invalidos.length > 0 && (
        <p className="text-xs text-destructive">
          Los nombres van en snake_case (minúsculas, números y _): {invalidos.join(", ") || "(vacío)"}
        </p>
      )}
      <Acciones
        deshabilitado={invalidos.length > 0}
        onAplicar={() => onAplicar({ ...entidad, descripcion: descripcion.trim(), atributos })}
      />
    </>
  );
}

export function EditorRelacion({
  relacion,
  entidades,
  onAplicar,
  onEliminar,
}: {
  relacion: Relacion;
  entidades: string[];
  onAplicar: (cambios: Partial<Relacion>) => void;
  onEliminar: () => void;
}) {
  const [borrador, setBorrador] = useState(relacion);
  const cambiar = (cambios: Partial<Relacion>) => setBorrador((r) => ({ ...r, ...cambios }));

  return (
    <>
      <div className="grid grid-cols-2 gap-2">
        {(["origen", "destino"] as const).map((lado) => (
          <div key={lado} className="flex flex-col gap-1">
            <Label className="text-xs capitalize">{lado}</Label>
            <select value={borrador[lado]} onChange={(e) => cambiar({ [lado]: e.target.value })} className={SELECT}>
              {entidades.map((e) => (
                <option key={e} value={e}>
                  {e}
                </option>
              ))}
            </select>
          </div>
        ))}
      </div>
      <div className="flex flex-col gap-1">
        <Label className="text-xs">Cardinalidad</Label>
        <select
          value={borrador.cardinalidad}
          onChange={(e) => cambiar({ cardinalidad: e.target.value as Cardinalidad })}
          className={SELECT}
        >
          {(Object.keys(CARDINALIDADES) as Cardinalidad[]).map((c) => (
            <option key={c} value={c}>
              {CARDINALIDADES[c]} · {DESCRIPCION_CARDINALIDAD[c]}
            </option>
          ))}
        </select>
        <p className="text-xs text-muted-foreground">
          Se lee de origen a destino: «{CARDINALIDADES[borrador.cardinalidad]}» significa que cada{" "}
          {borrador.origen} se relaciona con {borrador.cardinalidad.endsWith("_uno") ? "un" : "varios"}{" "}
          {borrador.destino}.
        </p>
      </div>
      <Casilla etiqueta="obligatoria" marcada={borrador.obligatoria} onCambio={(v) => cambiar({ obligatoria: v })} />
      <div className="flex flex-col gap-1">
        <Label className="text-xs">Descripción</Label>
        <Textarea
          value={borrador.descripcion}
          onChange={(e) => cambiar({ descripcion: e.target.value })}
          className="min-h-14 text-xs"
        />
      </div>
      <Acciones
        onAplicar={() => onAplicar({ ...borrador, descripcion: borrador.descripcion.trim() })}
        onEliminar={onEliminar}
        etiquetaEliminar="Eliminar relación"
      />
    </>
  );
}

// --------------------------------------------------------------------------
// PSM
// --------------------------------------------------------------------------

/** Detalle físico de las columnas, guardado como marcas del PSM (ADR-029). */
export function EditorMarcasTabla({
  tabla,
  onAplicar,
}: {
  tabla: Tabla;
  onAplicar: (columna: string, cambios: Pick<Columna, "tipo_sql" | "longitud" | "precision">) => void;
}) {
  const [columnas, setColumnas] = useState<Columna[]>(tabla.columnas);
  const cambiar = (i: number, cambios: Partial<Columna>) =>
    setColumnas((lista) => lista.map((c, j) => (j === i ? { ...c, ...cambios } : c)));
  const cambiadas = columnas.filter((c, i) => {
    const original = tabla.columnas[i];
    return c.tipo_sql !== original.tipo_sql || c.longitud !== original.longitud || c.precision !== original.precision;
  });

  return (
    <>
      <p className="text-xs text-muted-foreground">
        Origen en el PIM: <span className="font-mono">{tabla.origen_pim}</span>. Los nombres y las columnas se
        editan en el PIM; aquí solo se ajusta el detalle físico.
      </p>
      {columnas.map((c, i) => {
        const tipos = tiposDeMarca(tabla, tabla.columnas[i]);
        return (
          <div key={c.nombre} className="flex flex-col gap-1 rounded-md border p-2">
            <div className="flex items-center gap-2">
              <span className="min-w-0 flex-1 truncate font-mono text-xs">{c.nombre}</span>
              {tipos.length > 1 ? (
                <select
                  value={c.tipo_sql}
                  onChange={(e) => {
                    const tipo = e.target.value;
                    cambiar(i, {
                      tipo_sql: tipo,
                      longitud: tipo === "VARCHAR" ? (c.longitud ?? 255) : null,
                      precision: tipo === "NUMERIC" ? (c.precision ?? "12,2") : null,
                    });
                  }}
                  className={cn(SELECT, "w-28 shrink-0")}
                  aria-label={`Tipo de ${c.nombre}`}
                >
                  {tipos.map((tipo) => (
                    <option key={tipo} value={tipo}>
                      {tipo}
                    </option>
                  ))}
                </select>
              ) : (
                <span className="font-mono text-xs text-muted-foreground">{c.tipo_sql}</span>
              )}
            </div>
            {tipos.length > 0 && c.tipo_sql === "VARCHAR" && (
              <Input
                type="number"
                min={1}
                value={c.longitud ?? ""}
                onChange={(e) => cambiar(i, { longitud: e.target.value ? Number(e.target.value) : null })}
                className={cn(CAMPO, "w-24")}
                aria-label={`Longitud de ${c.nombre}`}
              />
            )}
            {tipos.length > 0 && c.tipo_sql === "NUMERIC" && (
              <Input
                value={c.precision ?? ""}
                onChange={(e) => cambiar(i, { precision: e.target.value || null })}
                placeholder="12,2"
                className={cn(CAMPO, "w-24")}
                aria-label={`Precisión de ${c.nombre}`}
              />
            )}
            {tipos.length === 0 && (
              <span className="text-xs text-muted-foreground">
                {c.clave_primaria ? "clave primaria" : tabla.claves_foraneas.some((f) => f.columna === c.nombre) ? "clave foránea" : "sin ajustes físicos"}
              </span>
            )}
          </div>
        );
      })}
      <Acciones
        deshabilitado={cambiadas.length === 0}
        onAplicar={() => cambiadas.forEach((c) => onAplicar(c.nombre, c))}
      />
    </>
  );
}

/** Qué pasa al borrar la fila referenciada: la única marca de una clave foránea. */
export function EditorMarcaClave({
  clave,
  onAplicar,
}: {
  clave: ClaveForanea;
  onAplicar: (alBorrar: string) => void;
}) {
  const [alBorrar, setAlBorrar] = useState(clave.al_borrar);

  return (
    <>
      <p className="text-xs text-muted-foreground">
        <span className="font-mono">{clave.columna}</span> referencia a{" "}
        <span className="font-mono">
          {clave.tabla_referenciada}.{clave.columna_referenciada}
        </span>
        . La relación se edita en el PIM.
      </p>
      <div className="flex flex-col gap-1">
        <Label className="text-xs">Al borrar la fila referenciada</Label>
        <select value={alBorrar} onChange={(e) => setAlBorrar(e.target.value)} className={SELECT}>
          {ACCIONES.map((a) => (
            <option key={a} value={a}>
              {a} · {DESCRIPCION_ACCION[a]}
            </option>
          ))}
        </select>
      </div>
      <Acciones deshabilitado={alBorrar === clave.al_borrar} onAplicar={() => onAplicar(alBorrar)} />
    </>
  );
}
