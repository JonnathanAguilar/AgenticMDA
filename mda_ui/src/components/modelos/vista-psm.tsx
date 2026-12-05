"use client";

import { Database, Gauge, Globe, ShieldCheck } from "lucide-react";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { CATEGORIAS_CALIDAD, categoriaCalidad } from "@/lib/cim";
import { actualizarClaveForanea, ajustarColumna, partirIdClave, retirarTactica } from "@/lib/modelo-edicion";
import { grafoPsm, NOMBRE_TACTICA, rutasPorRecurso, type Psm, type Ruta, type TacticaPsm } from "@/lib/modelo-visual";
import { cn } from "@/lib/utils";

import { DescargasModelo } from "./descargas-modelo";
import { Diagrama, LeyendaDiagrama, type Seleccion } from "./diagrama";
import { AyudaEdicion, EditorMarcaClave, EditorMarcasTabla, PanelEdicion } from "./editor-modelo";

const TONO_METODO: Record<Ruta["metodo"], string> = {
  GET: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  POST: "bg-blue-500/15 text-blue-700 dark:text-blue-300",
  PUT: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
  PATCH: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
  DELETE: "bg-red-500/15 text-red-700 dark:text-red-300",
};

const ESTILOS: Record<string, string> = {
  por_capas: "Arquitectura por capas",
  hexagonal: "Arquitectura hexagonal",
};

/** El PSM: esquema de la base, API y restricciones. */
export function VistaPsm({ psm, runId, onCambio }: { psm: Psm; runId?: string; onCambio?: (psm: Psm) => void }) {
  const grafo = useMemo(() => grafoPsm(psm), [psm]);
  const [seleccion, setSeleccion] = useState<Seleccion>(null);
  const restricciones = psm.tablas.flatMap((t) => t.restricciones.map((r) => ({ tabla: t.nombre, ...r })));
  const marcas = Object.keys(psm.marcas?.columnas ?? {}).length + Object.keys(psm.marcas?.claves ?? {}).length;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2 rounded-lg bg-muted/40 p-4">
        <div className="flex flex-wrap gap-2">
          <Badge variant="secondary">{psm.pila === "fastapi_postgresql" ? "FastAPI + PostgreSQL" : psm.pila}</Badge>
          <Badge variant="secondary">{ESTILOS[psm.estilo_arquitectonico] ?? psm.estilo_arquitectonico}</Badge>
        </div>
        {psm.justificacion_pila && <p className="text-sm leading-relaxed">{psm.justificacion_pila}</p>}
        {marcas > 0 && (
          <p className="text-xs text-muted-foreground">
            {marcas} {marcas === 1 ? "ajuste físico tuyo se conserva" : "ajustes físicos tuyos se conservan"} al volver a
            derivar el PSM.
          </p>
        )}
      </div>

      <section className="flex flex-col gap-2">
        <h3 className="flex items-center gap-2 font-semibold">
          <Database className="size-4" /> Base de datos
          <Badge variant="secondary">{psm.tablas.length} tablas</Badge>
        </h3>
        <LeyendaDiagrama variante="tabla" />
        {runId && <DescargasModelo runId={runId} capa="PSM" />}
        {onCambio ? (
          <>
            <AyudaEdicion variante="tabla" />
            <Diagrama
              grafo={grafo}
              variante="tabla"
              seleccion={seleccion}
              onSeleccionar={setSeleccion}
              panel={<PanelPsm psm={psm} seleccion={seleccion} onSeleccionar={setSeleccion} onCambio={onCambio} />}
            />
          </>
        ) : (
          <Diagrama grafo={grafo} variante="tabla" />
        )}
      </section>

      <section className="flex flex-col gap-2">
        <h3 className="flex items-center gap-2 font-semibold">
          <Globe className="size-4" /> API
          <Badge variant="secondary">{psm.rutas.length} rutas</Badge>
        </h3>
        <div className="overflow-x-auto rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-24">Método</TableHead>
                <TableHead>Ruta</TableHead>
                <TableHead>Qué hace</TableHead>
                <TableHead className="w-20">Origen</TableHead>
                <TableHead className="w-16 text-right">Éxito</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rutasPorRecurso(psm.rutas).map(([recurso, rutas]) => (
                <GrupoRutas key={recurso} recurso={recurso} rutas={rutas} />
              ))}
            </TableBody>
          </Table>
        </div>
      </section>

      <Calidad psm={psm} onCambio={onCambio} />

      {restricciones.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="flex items-center gap-2 font-semibold">
            <ShieldCheck className="size-4" /> Restricciones de los datos
            <Badge variant="secondary">{restricciones.length}</Badge>
          </h3>
          <div className="overflow-x-auto rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Tabla</TableHead>
                  <TableHead>Tipo</TableHead>
                  <TableHead>Condición</TableHead>
                  <TableHead>Regla</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {restricciones.map((r) => (
                  <TableRow key={`${r.tabla}-${r.nombre}`}>
                    <TableCell className="font-mono text-xs">{r.tabla}</TableCell>
                    <TableCell>{r.tipo === "unica" ? "Valor único" : "Verificación"}</TableCell>
                    <TableCell className="font-mono text-xs whitespace-normal">{r.expresion}</TableCell>
                    <TableCell className="font-mono text-xs">{r.origen_cim ?? "—"}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </section>
      )}
    </div>
  );
}

const REALIZACION: Record<TacticaPsm["realizacion"], { etiqueta: string; ayuda: string; clase: string }> = {
  derivada: {
    etiqueta: "en el código",
    ayuda: "Cambia el PSM y el código generado; la Macro-QA comprueba que esté.",
    clase: "bg-primary/10 text-primary",
  },
  verificada: {
    etiqueta: "se mide",
    ayuda: "La Macro-QA la mide sobre la aplicación en marcha.",
    clase: "bg-estado-activo/15 text-estado-activo-texto",
  },
  plataforma: {
    etiqueta: "ya incluida",
    ayuda: "Toda aplicación generada la cumple; se cita dónde.",
    clase: "bg-muted text-muted-foreground",
  },
};


/** Tácticas de calidad por RNF (ADR-048); en revisión se pueden retirar. */
function Calidad({ psm, onCambio }: { psm: Psm; onCambio?: (psm: Psm) => void }) {
  const tacticas = psm.tacticas ?? [];
  const sinTactica = psm.rnf_sin_tactica ?? [];
  const retiradas = psm.marcas?.tacticas_retiradas ?? [];
  if (!tacticas.length && !sinTactica.length && !retiradas.length) return null;
  const porRnf = new Map<string, TacticaPsm[]>();
  for (const t of tacticas) porRnf.set(t.rnf, [...(porRnf.get(t.rnf) ?? []), t]);

  return (
    <section className="flex flex-col gap-2">
      <h3 className="flex items-center gap-2 font-semibold">
        <Gauge className="size-4" /> Calidad
        <Badge variant="secondary">
          {porRnf.size} RNF · {tacticas.length} {tacticas.length === 1 ? "táctica" : "tácticas"}
        </Badge>
      </h3>
      <p className="-mt-1 text-xs text-muted-foreground">
        Cada requisito no funcional del CIM se convierte, sin modelo de lenguaje, en tácticas que la
        aplicación cumple. Las marcadas «en el código» y «se mide» las comprueba la Macro-QA.
      </p>
      <div className="grid gap-2 lg:grid-cols-2">
        {[...porRnf.entries()].map(([rnf, lista]) => (
          <div key={rnf} className="flex flex-col gap-2 rounded-lg border bg-card p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="outline" className="font-mono">
                {rnf}
              </Badge>
              <span className="text-xs text-muted-foreground">
                {CATEGORIAS_CALIDAD[categoriaCalidad(lista[0].categoria)]?.etiqueta ?? lista[0].categoria}
              </span>
            </div>
            <ul className="flex flex-col gap-2">
              {lista.map((t) => (
                <li key={t.tactica} className="flex flex-col gap-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{NOMBRE_TACTICA[t.tactica] ?? t.tactica}</span>
                    <span
                      title={REALIZACION[t.realizacion].ayuda}
                      className={cn("rounded-sm px-1.5 text-[11px] font-medium", REALIZACION[t.realizacion].clase)}
                    >
                      {REALIZACION[t.realizacion].etiqueta}
                    </span>
                    {onCambio && t.realizacion !== "plataforma" && (
                      <Button
                        type="button"
                        size="xs"
                        variant="ghost"
                        className="ml-auto"
                        title="La táctica deja de aplicarse; queda como marca del PSM"
                        onClick={() => onCambio(retirarTactica(psm, t.rnf, t.tactica))}
                      >
                        Retirar
                      </Button>
                    )}
                  </div>
                  <p className="text-xs text-muted-foreground">{t.descripcion}</p>
                  {t.elementos.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {t.elementos.map((e) => (
                        <code key={e} className="rounded bg-muted px-1 text-[11px]">
                          {e}
                        </code>
                      ))}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      {sinTactica.length > 0 && (
        <div className="rounded-lg border border-dashed p-3 text-sm">
          <p className="font-medium">Sin táctica en el catálogo</p>
          <ul className="mt-1 flex flex-col gap-1 text-xs text-muted-foreground">
            {sinTactica.map((s) => (
              <li key={s.rnf}>
                <span className="font-mono text-foreground">{s.rnf}</span> ·{" "}
                {CATEGORIAS_CALIDAD[categoriaCalidad(s.categoria)]?.etiqueta ?? s.categoria}: {s.motivo}
              </li>
            ))}
          </ul>
        </div>
      )}
      {retiradas.length > 0 && (
        <p className="text-xs text-muted-foreground">
          Retiraste: {retiradas.map((r) => r.replace(":", " · ").replaceAll("_", " ")).join(", ")}.
        </p>
      )}
    </section>
  );
}

function GrupoRutas({ recurso, rutas }: { recurso: string; rutas: Ruta[] }) {
  return (
    <>
      <TableRow className="bg-muted/40 hover:bg-muted/40">
        <TableCell colSpan={5} className="py-1 font-mono text-xs font-semibold">
          /{recurso}
        </TableCell>
      </TableRow>
      {rutas.map((r) => (
        <TableRow key={`${r.metodo} ${r.ruta}`}>
          <TableCell>
            <Badge className={cn("border-transparent font-mono", TONO_METODO[r.metodo])}>{r.metodo}</Badge>
          </TableCell>
          <TableCell className="font-mono text-xs">{r.ruta}</TableCell>
          <TableCell className="text-sm whitespace-normal">{r.descripcion}</TableCell>
          <TableCell className="font-mono text-xs">{r.origen_pim}</TableCell>
          <TableCell className="text-right tabular-nums">{r.codigo_exito}</TableCell>
        </TableRow>
      ))}
    </>
  );
}

/** Lo que se edita según lo elegido en el diagrama; sin selección, nada. */
function PanelPsm({
  psm,
  seleccion,
  onSeleccionar,
  onCambio,
}: {
  psm: Psm;
  seleccion: Seleccion;
  onSeleccionar: (seleccion: Seleccion) => void;
  onCambio: (psm: Psm) => void;
}) {
  const cerrar = () => onSeleccionar(null);
  if (seleccion?.tipo === "caja") {
    const tabla = psm.tablas.find((t) => t.nombre === seleccion.id);
    if (tabla) {
      return (
        <PanelEdicion titulo={tabla.nombre} subtitulo="Tabla" onCerrar={cerrar}>
          <EditorMarcasTabla
            key={JSON.stringify(tabla)}
            tabla={tabla}
            onAplicar={(columna, cambios) => onCambio(ajustarColumna(psm, tabla.nombre, columna, cambios))}
          />
        </PanelEdicion>
      );
    }
  }
  if (seleccion?.tipo === "linea") {
    const { tabla, columna } = partirIdClave(seleccion.id);
    const clave = psm.tablas
      .find((t) => t.nombre === tabla)
      ?.claves_foraneas.find((f) => f.columna === columna);
    if (clave) {
      return (
        <PanelEdicion titulo={seleccion.id} subtitulo="Clave foránea" onCerrar={cerrar}>
          <EditorMarcaClave
            key={JSON.stringify(clave)}
            clave={clave}
            onAplicar={(alBorrar) => onCambio(actualizarClaveForanea(psm, tabla, columna, { al_borrar: alBorrar }))}
          />
        </PanelEdicion>
      );
    }
  }
  return null;
}
