"use client";

import { AlertTriangle, CircleHelp, Gauge, ListChecks } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import { contarRespondidas } from "@/lib/aclaraciones";
import { exclusionesDe, quitarExclusion } from "@/lib/alcance";
import { lineas } from "@/lib/cim";
import {
  agregarFuncional,
  agregarNoFuncional,
  avisosLista,
  eliminarDe,
  normalizar,
  reemplazarEn,
  type ListaRequisitos,
  type RequisitoFuncionalAprobado,
} from "@/lib/requisitos";

import { VistaAclaraciones } from "./vista-aclaraciones";
import { SeccionFrontera } from "./vista-frontera";
import {
  Acciones,
  Campo,
  CriteriosAceptacion,
  Elemento,
  FormularioNoFuncional,
  Seccion,
  TarjetaNoFuncional,
} from "./vista-cim";

/** Requisitos que aprueba el usuario (ADR-027). */
export function VistaRequisitos({
  lista: original,
  onCambio,
  onResponderDuda,
}: {
  lista: ListaRequisitos;
  onCambio?: (lista: ListaRequisitos) => void;
  /** Abre una duda en el chat del proyecto, donde se contesta. */
  onResponderDuda?: (identificador: string) => void;
}) {
  const lista = normalizar(original);
  const editable = Boolean(onCambio);
  const cambiar = onCambio ?? (() => {});
  const listaAvisos = editable ? avisosLista(lista) : [];
  const respondidas = contarRespondidas(lista);

  return (
    <div className="flex flex-col gap-6">
      {editable && (
        <p className="text-sm text-muted-foreground">
          Esta lista es el contrato del sistema: el modelo del negocio se construye sobre ella y, al
          final, cada criterio de aceptación se comprueba contra la aplicación generada. Revisa también
          lo que queda fuera de alcance; si tienes dudas sobre qué cubre el sistema, pregúntalo en el
          chat. Añade lo que falte, corrige o borra lo que sobre y apruébala.
        </p>
      )}

      {listaAvisos.length > 0 && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm">
          <p className="flex items-center gap-2 font-medium">
            <AlertTriangle className="size-4 text-amber-600" /> Revisa esto antes de aprobar
          </p>
          <ul className="mt-1 list-disc pl-6">
            {listaAvisos.map((a) => (
              <li key={`${a.identificador}-${a.mensaje}`}>
                <span className="font-mono">{a.identificador}</span> {a.mensaje}
              </li>
            ))}
          </ul>
        </div>
      )}

      <Seccion
        icono={<ListChecks className="size-4" />}
        titulo="Requisitos funcionales"
        descripcion="Lo que el sistema debe hacer, y cómo se comprueba que lo hace"
        cantidad={lista.requisitos_funcionales.length}
        editable={editable}
        onAgregar={() => cambiar(agregarFuncional(lista))}
      >
        <div className="flex flex-col gap-2">
          {lista.requisitos_funcionales.map((requisito, i) => (
            <Elemento
              key={`${requisito.identificador}-${i}`}
              editable={editable}
              nuevo={!requisito.enunciado}
              onEliminar={() => cambiar(eliminarDe(lista, "requisitos_funcionales", i))}
              vista={<TarjetaFuncional requisito={requisito} />}
              formulario={(cerrar) => (
                <FormularioFuncional
                  requisito={requisito}
                  onGuardar={(r) => {
                    cambiar(reemplazarEn(lista, "requisitos_funcionales", i, r));
                    cerrar();
                  }}
                  onCancelar={cerrar}
                />
              )}
            />
          ))}
        </div>
      </Seccion>

      <Seccion
        icono={<Gauge className="size-4" />}
        titulo="Requisitos no funcionales"
        descripcion="Cualidades que el sistema debe tener, según ISO/IEC 25010:2023"
        cantidad={lista.requisitos_no_funcionales.length}
        editable={editable}
        onAgregar={() => cambiar(agregarNoFuncional(lista))}
      >
        <div className="grid gap-2 md:grid-cols-2">
          {lista.requisitos_no_funcionales.map((requisito, i) => (
            <Elemento
              key={`${requisito.identificador}-${i}`}
              editable={editable}
              nuevo={!requisito.enunciado}
              onEliminar={() => cambiar(eliminarDe(lista, "requisitos_no_funcionales", i))}
              vista={<TarjetaNoFuncional requisito={requisito} />}
              formulario={(cerrar) => (
                <FormularioNoFuncional
                  requisito={requisito}
                  onGuardar={(r) => {
                    cambiar(reemplazarEn(lista, "requisitos_no_funcionales", i, r));
                    cerrar();
                  }}
                  onCancelar={cerrar}
                />
              )}
            />
          ))}
        </div>
      </Seccion>

      <SeccionFrontera
        exclusiones={exclusionesDe(lista)}
        descripcion="Lo que pidió el negocio y este sistema no hará, con lo que hace en su lugar. Se acuerda aquí, antes del modelo del negocio"
        onQuitar={editable ? (i) => cambiar(quitarExclusion(lista, i)) : undefined}
      />

      {lista.preguntas.length > 0 && (
        <section className="flex flex-col gap-3">
          <div className="border-b pb-2">
            <h3 className="flex items-center gap-2 font-semibold">
              <CircleHelp className="size-4" /> Dudas del agente
              <Badge variant="secondary" className="tabular-nums">
                {respondidas}/{lista.preguntas.length}
              </Badge>
            </h3>
          </div>
          {editable && (
            <p className="-mt-1 text-sm text-muted-foreground">
              Respóndelas en el chat del proyecto, eligiendo una de las opciones del agente o con tus
              palabras. El agente anota tus respuestas y ajusta la lista; la que no contestes queda omitida.
            </p>
          )}
          {/* M6f: las dudas se responden conversando; aquí se leen. */}
          <VistaAclaraciones datos={lista} onResponder={onResponderDuda} />
        </section>
      )}
    </div>
  );
}

function TarjetaFuncional({ requisito }: { requisito: RequisitoFuncionalAprobado }) {
  return (
    <div className="flex flex-col gap-2 rounded-lg border bg-card p-3 pr-16 sm:flex-row sm:items-start">
      <Badge variant="secondary" className="shrink-0 font-mono">
        {requisito.identificador}
      </Badge>
      <div className="flex flex-col gap-1">
        <p className="text-sm">{requisito.enunciado}</p>
        {requisito.criterios_aceptacion.length > 0 ? (
          <CriteriosAceptacion criterios={requisito.criterios_aceptacion} />
        ) : (
          <p className="text-xs text-destructive">Sin criterios de aceptación</p>
        )}
      </div>
    </div>
  );
}

function FormularioFuncional({
  requisito,
  onGuardar,
  onCancelar,
}: {
  requisito: RequisitoFuncionalAprobado;
  onGuardar: (requisito: RequisitoFuncionalAprobado) => void;
  onCancelar: () => void;
}) {
  const [enunciado, setEnunciado] = useState(requisito.enunciado);
  const [criterios, setCriterios] = useState(requisito.criterios_aceptacion.join("\n"));

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        onGuardar({
          ...requisito,
          enunciado: enunciado.trim(),
          criterios_aceptacion: lineas(criterios),
        });
      }}
    >
      <Badge variant="secondary" className="w-fit font-mono">
        {requisito.identificador}
      </Badge>
      <Campo etiqueta="Enunciado («El sistema debe…»)">
        <Textarea value={enunciado} onChange={(e) => setEnunciado(e.target.value)} autoFocus />
      </Campo>
      <Campo etiqueta="Criterios de aceptación (uno por línea: qué se hace y qué se observa)">
        <Textarea
          value={criterios}
          onChange={(e) => setCriterios(e.target.value)}
          placeholder="Ej.: Si la membresía está vencida, el ingreso se rechaza y se informa el motivo"
          className="min-h-24"
        />
      </Campo>
      <Acciones
        onCancelar={onCancelar}
        deshabilitado={!enunciado.trim() || lineas(criterios).length === 0}
      />
    </form>
  );
}
