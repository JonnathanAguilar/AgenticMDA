import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { Tono } from "@/lib/api";
import {
  type InformeDocker as Informe,
  type SondaInforme,
  desgloseMedicion,
  resumenPostcondiciones,
} from "@/lib/artefactos";
import { NOMBRE_TACTICA } from "@/lib/modelo-visual";

import { AceptacionUsuario } from "./aceptacion-usuario";
import { Tonal, tonoVeredicto } from "./etiquetas";

export const TONO_SONDA: Record<SondaInforme["clasificacion"], Tono> = {
  conforme: "exito",
  codigo_inesperado: "aviso",
  rechazo_4xx: "aviso",
  // El servicio aplicó una regla del PIM a los datos de la sonda (verificada): no es un fallo.
  rechazo_regla: "neutro",
  rechazo_contrato: "error",
  // Un 422 «de negocio» que no se traza al PIM: un defecto (C1).
  rechazo_no_trazable: "error",
  error_5xx: "error",
  sin_respuesta: "error",
  // No se envió: ninguna sonda anterior creó la fila que necesitaba.
  sin_dependencia: "neutro",
};

export const ETIQUETA_SONDA: Record<SondaInforme["clasificacion"], string> = {
  conforme: "conforme",
  codigo_inesperado: "código inesperado",
  rechazo_4xx: "rechazo 4xx",
  rechazo_regla: "regla verificada",
  rechazo_contrato: "contrato de entrada",
  rechazo_no_trazable: "rechazo sin traza",
  error_5xx: "error 5xx",
  sin_respuesta: "sin respuesta",
  sin_dependencia: "sin dependencia",
};

const NIVELES = [
  "la imagen no se construyó",
  "la imagen se construyó",
  "el servicio arrancó y /health responde",
  "PostgreSQL aceptó el DDL",
  "todas las rutas respondieron su código de éxito",
];

/** Informe de la Macro-QA (ADR-012): ejecución, contratos del PIM y criterios del usuario. */
export function InformeDocker({ informe }: { informe: Informe }) {
  const m = informe.metricas;
  const d = desgloseMedicion(m);
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <Tonal tono={tonoVeredicto(informe.veredicto, informe.nivel_alcanzado)}>
          {informe.veredicto}
        </Tonal>
        <span className="text-sm">
          Nivel <b>{informe.nivel_alcanzado}</b> de 4: {NIVELES[informe.nivel_alcanzado]}
        </span>
        <span className="text-sm text-muted-foreground">
          {informe.segundos_totales.toFixed(1)} s
        </span>
      </div>
      <p className="text-sm text-muted-foreground">{informe.motivo}</p>

      {informe.atribucion_arranque && (
        <p className="text-sm">
          Arranque fallido atribuido a <b>{informe.atribucion_arranque}</b>
          {informe.archivo_del_fallo_arranque && ` (${informe.archivo_del_fallo_arranque})`}
          {informe.excepcion_arranque && (
            <code className="mt-1 block text-xs text-red-700 dark:text-red-300">
              {informe.excepcion_arranque}
            </code>
          )}
        </p>
      )}

      {(informe.permisos?.length ?? 0) > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">Permisos por rol</h3>
          <p className="text-sm text-muted-foreground">
            {informe.permisos!.filter((p) => p.conforme).length} de {informe.permisos!.length} operaciones
            restringidas rechazaron con 403 a un rol sin permiso.
          </p>
          {informe.permisos!.some((p) => !p.conforme) && (
            <ul className="text-sm">
              {informe.permisos!
                .filter((p) => !p.conforme)
                .map((p) => (
                  <li key={`${p.origen_pim}-${p.rol}`} className="font-mono text-xs text-destructive">
                    {p.origen_pim} {p.metodo} {p.ruta} · rol {p.rol} → {p.codigo_obtenido ?? "sin respuesta"}
                  </li>
                ))}
            </ul>
          )}
        </section>
      )}

      {(informe.duenos?.length ?? 0) > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">Dueño de su registro</h3>
          <p className="text-sm text-muted-foreground">
            {informe.duenos!.filter((d) => d.conforme).length} de {informe.duenos!.length} veces, quien es dueño de
            su registro intentó actuar sobre otro y la operación quedó sobre el suyo.
          </p>
          <ul className="flex flex-col gap-1 text-sm">
            {informe.duenos!.map((d) => (
              <li key={`${d.origen_pim}-${d.rol}-${d.entrada}`} className="flex flex-wrap items-center gap-2">
                <Tonal tono={d.conforme ? "exito" : "error"}>{d.conforme ? "conforme" : "no conforme"}</Tonal>
                <span className="font-mono text-xs">
                  {d.origen_pim} · rol {d.rol} · {d.entrada}
                </span>
                <span className="text-xs text-muted-foreground">{d.detalle}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {(informe.negativas?.length ?? 0) > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">Reglas del negocio: sondas negativas</h3>
          <p className="text-sm text-muted-foreground">
            {informe.negativas!.filter((n) => n.conforme).length} de {informe.negativas!.length} peticiones que el
            negocio prohíbe (precios negativos, filas dadas de baja o vencidas, topes, valores que pone el sistema)
            fueron rechazadas o ignoradas como corresponde. Se cuentan aparte de la tasa real.
          </p>
          <ul className="flex flex-col gap-1 text-sm">
            {informe.negativas!.map((n, i) => (
              <li key={`${n.origen_pim}-${n.familia}-${i}`} className="flex flex-wrap items-center gap-2">
                <Tonal tono={n.conforme ? "exito" : "error"}>{n.conforme ? "conforme" : "no conforme"}</Tonal>
                <span className="font-mono text-xs">
                  {n.origen_pim} {n.metodo} {n.ruta} · {n.familia.replace(/_/g, " ")}
                </span>
                <span className="text-xs">{n.mutacion}</span>
                <span className="text-xs text-muted-foreground">{n.detalle}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {(informe.tacticas?.length ?? 0) > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">Calidad: tácticas de los requisitos no funcionales</h3>
          <p className="text-sm text-muted-foreground">
            {informe.tacticas!.filter((t) => t.cumple === true).length} de {informe.tacticas!.length} tácticas
            comprobadas sobre la aplicación en marcha
            {informe.tacticas!.some((t) => t.cumple === null) &&
              ` (${informe.tacticas!.filter((t) => t.cumple === null).length} sin poder comprobar)`}
            .
          </p>
          <ul className="flex flex-col gap-1 text-sm">
            {informe.tacticas!.map((t) => (
              <li key={`${t.rnf}-${t.tactica}`} className="flex flex-wrap items-center gap-2">
                <Tonal tono={t.cumple === true ? "exito" : t.cumple === false ? "error" : "neutro"}>
                  {t.cumple === true ? "cumple" : t.cumple === false ? "no cumple" : "sin comprobar"}
                </Tonal>
                <span className="text-xs">
                  <span className="font-mono">{t.rnf}</span> · {NOMBRE_TACTICA[t.tactica] ?? t.tactica}
                </span>
                {t.detalle && <span className="text-xs text-muted-foreground">{t.detalle}</span>}
              </li>
            ))}
          </ul>
        </section>
      )}

      {informe.aceptacion && (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">Lo que pidió el usuario: criterios de aceptación</h3>
          <AceptacionUsuario aceptacion={informe.aceptacion} />
        </section>
      )}

      {(m.postcondiciones_evaluadas ?? 0) + (m.postcondiciones_no_evaluables ?? 0) > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">Contratos del PIM: postcondiciones en la base</h3>
          <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
            <Metrica
              etiqueta="Postcondiciones cumplidas"
              valor={`${m.postcondiciones_cumplidas ?? 0}/${m.postcondiciones_evaluadas ?? 0}`}
            />
            <Metrica
              etiqueta="Conformes que incumplen"
              ayuda="Respondieron su código de éxito pero dejaron un estado distinto del que promete el PIM."
              valor={m.conformes_que_incumplen ?? 0}
            />
            <Metrica
              etiqueta="No evaluables"
              ayuda="Sin OCL, no traducibles o sin respuesta del oráculo."
              valor={m.postcondiciones_no_evaluables ?? 0}
            />
          </div>
        </section>
      )}

      {m.rutas_totales > 0 && (
        <h3 className="text-sm font-semibold">Ejecución: cada ruta con datos de prueba</h3>
      )}
      {m.rutas_totales > 0 && (
        <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
          <Metrica
            etiqueta="Tasa real"
            ayuda="Conformes sobre todas las rutas: la métrica principal."
            valor={`${porcentaje(d.tasaReal)} (${d.conformes}/${d.total})`}
          />
          <Metrica
            etiqueta="Tasa semántica"
            ayuda="Conformes que además dejan el estado que el PIM promete (oráculo OCL), sobre todas las rutas."
            valor={porcentaje(d.tasaSemantica)}
          />
          <Metrica
            etiqueta="Reglas verificadas"
            ayuda="422 trazados a una invariante o precondición del PIM: comportamiento correcto."
            valor={d.reglasVerificadas}
          />
          <Metrica
            etiqueta="Defectos 4xx"
            ayuda="Rechazos sin traza al PIM, contratos de entrada y otros 4xx."
            valor={d.defectos4xx}
          />
          <Metrica
            etiqueta="Errores 5xx"
            ayuda="Por quién escribió el código donde falló: cuerpo del modelo, cuerpo derivado del PIM o plantilla."
            valor={`${d.errores5xx} (modelo ${d.origen5xx.modelo} · derivado ${d.origen5xx.derivado} · plantilla ${d.origen5xx.plantilla})`}
          />
          <Metrica
            etiqueta="Sin dependencia"
            ayuda="No se enviaron: la fila que necesitaban no existe o su alta falló."
            valor={d.sinDependencia}
          />
          <Metrica etiqueta="Sin respuesta" valor={m.sin_respuesta} />
          <Metrica
            etiqueta="Tasa ajustada"
            ayuda="Secundaria: descuenta solo las reglas verificadas."
            valor={porcentaje(m.tasa_conformidad_ajustada ?? m.tasa_conformidad)}
          />
        </div>
      )}

      <div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Etapa</TableHead>
              <TableHead>Resultado</TableHead>
              <TableHead className="text-right">Segundos</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {informe.etapas.map((etapa) => (
              <TableRow key={etapa.nombre}>
                <TableCell>{etapa.nombre}</TableCell>
                <TableCell>
                  <Tonal tono={etapa.exito ? "exito" : "error"}>
                    {etapa.exito ? "correcta" : "fallida"}
                  </Tonal>
                  {!etapa.exito && etapa.detalle && (
                    <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap text-[11px] text-muted-foreground">
                      {etapa.detalle.slice(-1500)}
                    </pre>
                  )}
                </TableCell>
                <TableCell className="text-right tabular-nums">{etapa.segundos.toFixed(1)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      {informe.sondas.length > 0 && (
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Ruta</TableHead>
                <TableHead>Operación</TableHead>
                <TableHead className="text-right">Esperado</TableHead>
                <TableHead className="text-right">Obtenido</TableHead>
                <TableHead>Clasificación</TableHead>
                <TableHead title="Postcondiciones del PIM cumplidas en la base">PIM</TableHead>
                <TableHead>Detalle</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {informe.sondas.map((sonda, i) => (
                <TableRow key={`${sonda.metodo}-${sonda.ruta}-${i}`}>
                  <TableCell className="font-mono text-xs">
                    {sonda.metodo} {sonda.ruta_invocada}
                  </TableCell>
                  <TableCell className="font-mono text-xs">{sonda.origen_pim}</TableCell>
                  <TableCell className="text-right tabular-nums">{sonda.codigo_esperado}</TableCell>
                  <TableCell className="text-right tabular-nums">{sonda.codigo_obtenido ?? "—"}</TableCell>
                  <TableCell>
                    <Tonal tono={TONO_SONDA[sonda.clasificacion] ?? "aviso"}>
                      {ETIQUETA_SONDA[sonda.clasificacion] ?? sonda.clasificacion}
                    </Tonal>
                    {sonda.regla && (
                      <span className="ml-1 font-mono text-xs text-muted-foreground">{sonda.regla}</span>
                    )}
                    {sonda.traza_regla && (
                      <span className="block text-xs text-muted-foreground" title="Traza al PIM">
                        {sonda.traza_regla}
                      </span>
                    )}
                    {sonda.dependencia_faltante && (
                      <span className="block font-mono text-xs text-muted-foreground">
                        {sonda.dependencia_faltante}
                      </span>
                    )}
                  </TableCell>
                  <TableCell className="text-xs whitespace-nowrap">
                    <Postcondiciones sonda={sonda} />
                  </TableCell>
                  <TableCell className="max-w-md text-xs break-words whitespace-normal">
                    {sonda.excepcion ? (
                      <span>
                        <b>[{sonda.atribucion}]</b> {sonda.archivo_del_fallo} {sonda.excepcion}
                      </span>
                    ) : sonda.clasificacion !== "conforme" ? (
                      <span className="text-muted-foreground">{sonda.extracto.slice(0, 200)}</span>
                    ) : null}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}

function Postcondiciones({ sonda }: { sonda: SondaInforme }) {
  const { cumplidas, evaluadas, incumple } = resumenPostcondiciones(sonda.postcondiciones);
  if (!sonda.postcondiciones?.length) return <span className="text-muted-foreground">—</span>;
  const detalle = sonda.postcondiciones
    .map((p) => `${p.cumple === null ? "·" : p.cumple ? "✓" : "✗"} ${p.texto}${p.detalle ? ` (${p.detalle})` : ""}`)
    .join("\n");
  return (
    <span title={detalle}>
      <Tonal tono={incumple ? "error" : evaluadas ? "exito" : "neutro"}>
        {incumple ? "✗" : evaluadas ? "✓" : "·"} {cumplidas}/{evaluadas}
      </Tonal>
    </span>
  );
}

function porcentaje(tasa: number): string {
  return `${(tasa * 100).toFixed(0)} %`;
}

function Metrica({
  etiqueta,
  valor,
  ayuda,
}: {
  etiqueta: string;
  valor: React.ReactNode;
  ayuda?: string;
}) {
  return (
    <div className="rounded-lg border p-2" title={ayuda}>
      <div className="text-xs text-muted-foreground">{etiqueta}</div>
      <div className="font-semibold tabular-nums">{valor}</div>
    </div>
  );
}
