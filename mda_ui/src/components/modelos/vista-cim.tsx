"use client";

import {
  AlertTriangle,
  BookOpen,
  Check,
  ChevronRight,
  CircleCheck,
  Gauge,
  KeyRound,
  ListChecks,
  Pencil,
  Plus,
  Scale,
  Trash2,
  UserRound,
  Users,
  X,
} from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import {
  agregar,
  aIdentificador,
  avisos,
  CATEGORIAS_CALIDAD,
  eliminar,
  lineas,
  permisosPorActor,
  reemplazar,
  siguienteId,
  TIPOS_REGLA,
  type Actor,
  type CategoriaCalidad,
  categoriaCalidad,
  type Cim,
  type HistoriaUsuario,
  type ListaCim,
  type ReglaNegocio,
  type RequisitoFuncional,
  type RequisitoNoFuncional,
  type TerminoGlosario,
  type TipoRegla,
} from "@/lib/cim";
import { cn } from "@/lib/utils";

import { SeccionFrontera } from "./vista-frontera";

/** El CIM en términos del negocio; editable si hay `onCambio`. */
export function VistaCim({
  cim,
  onCambio,
}: {
  cim: Cim;
  onCambio?: (cim: Cim) => void;
}) {
  const editable = Boolean(onCambio);
  const cambiar = onCambio ?? (() => {});
  const nombreActor = new Map(
    cim.actores.map((a) => [a.identificador, a.nombre]),
  );
  const termino = new Map(
    cim.glosario.map((t) => [t.identificador, t.termino]),
  );
  const listaAvisos = editable ? avisos(cim) : [];

  return (
    <div className="flex flex-col gap-6">
      <Encabezado cim={cim} editable={editable} onCambio={cambiar} />

      {listaAvisos.length > 0 && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm">
          <p className="flex items-center gap-2 font-medium">
            <AlertTriangle className="size-4 text-amber-600" /> Revisa estas
            referencias antes de aprobar
          </p>
          <ul className="mt-1 list-disc pl-6">
            {listaAvisos.map((a) => (
              <li key={`${a.lista}-${a.identificador}-${a.mensaje}`}>
                <span className="font-mono">{a.identificador}</span> {a.mensaje}
              </li>
            ))}
          </ul>
        </div>
      )}

      {cim.requisitos_funcionales && (
        <Seccion
          icono={<ListChecks className="size-4" />}
          titulo="Requisitos funcionales"
          descripcion={
            editable
              ? "Aprobados en el paso de requisitos: aquí solo se eligen las historias que realizan cada uno"
              : "Lo que el sistema debe hacer; cada uno lo realizan una o más historias"
          }
          cantidad={cim.requisitos_funcionales.length}
          editable={editable}
          plegada
        >
          <div className="flex flex-col gap-2">
            {cim.requisitos_funcionales.map((requisito, i) => (
              <Elemento
                key={`${requisito.identificador}-${i}`}
                editable={editable}
                etiquetaEditar="Elegir historias"
                vista={
                  <TarjetaRequisito
                    requisito={requisito}
                    historias={cim.historias_usuario}
                  />
                }
                formulario={(cerrar) => (
                  <FormularioRequisito
                    requisito={requisito}
                    historias={cim.historias_usuario}
                    onGuardar={(r) => {
                      cambiar(reemplazar(cim, "requisitos_funcionales", i, r));
                      cerrar();
                    }}
                    onCancelar={cerrar}
                  />
                )}
              />
            ))}
          </div>
        </Seccion>
      )}

      {cim.requisitos_no_funcionales && (
        <Seccion
          icono={<Gauge className="size-4" />}
          titulo="Requisitos no funcionales"
          descripcion="Cualidades que el sistema debe tener, según ISO/IEC 25010:2023"
          cantidad={cim.requisitos_no_funcionales.length}
          editable={false}
          plegada
        >
          <div className="grid gap-2 md:grid-cols-2">
            {cim.requisitos_no_funcionales.map((requisito) => (
              <TarjetaNoFuncional
                key={requisito.identificador}
                requisito={requisito}
              />
            ))}
          </div>
        </Seccion>
      )}

      {cim.fuera_de_alcance && cim.fuera_de_alcance.length > 0 && (
        <SeccionFrontera
          exclusiones={cim.fuera_de_alcance}
          descripcion="Lo que el negocio pidió y el sistema no hace: no se modela"
          plegada
        />
      )}

      <Seccion
        icono={<Users className="size-4" />}
        titulo="Actores"
        descripcion="Quiénes usan el sistema"
        cantidad={cim.actores.length}
        editable={editable}
        onAgregar={() =>
          cambiar(
            agregar(cim, "actores", {
              identificador: "nuevo_actor",
              nombre: "Nuevo actor",
              descripcion: "",
              responsabilidades: [],
            }),
          )
        }
      >
        <div className="grid gap-3 md:grid-cols-2">
          {cim.actores.map((actor, i) => (
            <Elemento
              key={`${actor.identificador}-${i}`}
              editable={editable}
              nuevo={actor.identificador === "nuevo_actor"}
              onEliminar={() => cambiar(eliminar(cim, "actores", i))}
              vista={<TarjetaActor actor={actor} />}
              formulario={(cerrar) => (
                <FormularioActor
                  actor={actor}
                  onGuardar={(a) => {
                    cambiar(reemplazar(cim, "actores", i, a));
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
        icono={<UserRound className="size-4" />}
        titulo="Historias de usuario"
        descripcion="Lo que cada actor necesita hacer"
        cantidad={cim.historias_usuario.length}
        editable={editable}
        onAgregar={() =>
          cambiar(
            agregar(cim, "historias_usuario", {
              identificador: siguienteId(
                "HU",
                cim.historias_usuario.map((h) => h.identificador),
              ),
              actor: cim.actores[0]?.identificador ?? "",
              necesidad: "",
              beneficio: "",
              criterios_aceptacion: [],
            }),
          )
        }
      >
        <div className="flex flex-col gap-3">
          {cim.historias_usuario.map((historia, i) => (
            <Elemento
              key={`${historia.identificador}-${i}`}
              editable={editable}
              nuevo={!historia.necesidad}
              onEliminar={() => cambiar(eliminar(cim, "historias_usuario", i))}
              vista={
                <TarjetaHistoria
                  historia={historia}
                  actor={nombreActor.get(historia.actor)}
                  nombreActor={nombreActor}
                />
              }
              formulario={(cerrar) => (
                <FormularioHistoria
                  historia={historia}
                  actores={cim.actores}
                  onGuardar={(h) => {
                    cambiar(reemplazar(cim, "historias_usuario", i, h));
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
        icono={<KeyRound className="size-4" />}
        titulo="Quién puede hacer qué"
        descripcion="Los permisos de la aplicación generada: cada actor es un rol y puede ejecutar las operaciones de sus historias. Para cambiarlos, edita el actor de la historia o pídelo en el chat."
        cantidad={cim.actores.length}
        editable={false}
      >
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-sm">
            <thead className="bg-muted/40 text-left text-xs text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">Rol</th>
                <th className="px-3 py-2 font-medium">Sus historias</th>
                <th className="px-3 py-2 font-medium">También puede</th>
              </tr>
            </thead>
            <tbody>
              {permisosPorActor(cim).map(({ actor, propias, tambien }) => (
                <tr key={actor.identificador} className="border-t align-top">
                  <td className="px-3 py-2 font-medium">{actor.nombre}</td>
                  <td className="px-3 py-2 font-mono text-xs">
                    {propias.join(", ") || "—"}
                  </td>
                  <td className="px-3 py-2 font-mono text-xs text-muted-foreground">
                    {tambien.join(", ") || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Seccion>

      <Seccion
        icono={<Scale className="size-4" />}
        titulo="Reglas de negocio"
        descripcion="Lo que el sistema debe calcular, validar o impedir"
        cantidad={cim.reglas_negocio.length}
        editable={editable}
        onAgregar={() =>
          cambiar(
            agregar(cim, "reglas_negocio", {
              identificador: siguienteId(
                "RN",
                cim.reglas_negocio.map((r) => r.identificador),
              ),
              enunciado: "",
              tipo: "restriccion",
              terminos_glosario: [],
            }),
          )
        }
      >
        <div className="flex flex-col gap-2">
          {cim.reglas_negocio.map((regla, i) => (
            <Elemento
              key={`${regla.identificador}-${i}`}
              editable={editable}
              nuevo={!regla.enunciado}
              onEliminar={() => cambiar(eliminar(cim, "reglas_negocio", i))}
              vista={<TarjetaRegla regla={regla} termino={termino} />}
              formulario={(cerrar) => (
                <FormularioRegla
                  regla={regla}
                  glosario={cim.glosario}
                  onGuardar={(r) => {
                    cambiar(reemplazar(cim, "reglas_negocio", i, r));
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
        icono={<BookOpen className="size-4" />}
        titulo="Glosario"
        descripcion="El vocabulario del negocio: cada término será una entidad del sistema"
        cantidad={cim.glosario.length}
        editable={editable}
        onAgregar={() =>
          cambiar(
            agregar(cim, "glosario", {
              termino: "",
              identificador: "",
              definicion: "",
              sinonimos: [],
            }),
          )
        }
      >
        <Glosario cim={cim} editable={editable} onCambio={cambiar} />
      </Seccion>
    </div>
  );
}

// --------------------------------------------------------------------------
// Estructura
// --------------------------------------------------------------------------

export function Seccion({
  icono,
  titulo,
  descripcion,
  cantidad,
  editable,
  onAgregar,
  plegada = false,
  children,
}: {
  icono: React.ReactNode;
  titulo: string;
  descripcion: string;
  cantidad: number;
  editable: boolean;
  /** Sin él la sección no admite elementos nuevos. */
  onAgregar?: () => void;
  /** Empieza cerrada y se abre con el título: lo heredado de otra capa, que aquí es contexto. */
  plegada?: boolean;
  children: React.ReactNode;
}) {
  if (plegada) {
    return (
      <details className="group flex flex-col gap-3">
        <summary className="flex cursor-pointer list-none flex-col border-b pb-2 [&::-webkit-details-marker]:hidden">
          <h3 className="flex items-center gap-2 font-semibold">
            <ChevronRight
              className="size-4 transition-transform group-open:rotate-90"
              aria-hidden
            />
            {icono} {titulo}
            <Badge variant="secondary" className="tabular-nums">
              {cantidad}
            </Badge>
          </h3>
          <p className="text-xs text-muted-foreground">{descripcion}</p>
        </summary>
        <div className="pt-3">{children}</div>
      </details>
    );
  }
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-2 border-b pb-2">
        <div>
          <h3 className="flex items-center gap-2 font-semibold">
            {icono} {titulo}
            <Badge variant="secondary" className="tabular-nums">
              {cantidad}
            </Badge>
          </h3>
          <p className="text-xs text-muted-foreground">{descripcion}</p>
        </div>
        {editable && onAgregar && (
          <Button type="button" size="sm" variant="outline" onClick={onAgregar}>
            <Plus className="size-4" /> Agregar
          </Button>
        )}
      </div>
      {children}
    </section>
  );
}

/** Un elemento con su vista y, al pulsar el lápiz, su formulario. */
export function Elemento({
  vista,
  formulario,
  editable,
  nuevo,
  onEliminar,
  etiquetaEditar = "Editar",
}: {
  vista: React.ReactNode;
  formulario: (cerrar: () => void) => React.ReactNode;
  editable: boolean;
  nuevo?: boolean;
  /** Sin él el elemento no se puede borrar. */
  onEliminar?: () => void;
  etiquetaEditar?: string;
}) {
  // Un elemento recién agregado se abre directamente en edición.
  const [editando, setEditando] = useState(Boolean(nuevo) && editable);
  if (editando) {
    return (
      <div className="rounded-lg border border-primary/40 bg-muted/30 p-3">
        {formulario(() => setEditando(false))}
      </div>
    );
  }
  return (
    <div className="group relative">
      {vista}
      {editable && (
        <div className="absolute top-2 right-2 flex gap-1 opacity-60 transition-opacity group-hover:opacity-100">
          <Button
            type="button"
            size="icon-sm"
            variant="ghost"
            aria-label={etiquetaEditar}
            title={etiquetaEditar}
            onClick={() => setEditando(true)}
          >
            <Pencil className="size-3.5" />
          </Button>
          {onEliminar && (
            <Button
              type="button"
              size="icon-sm"
              variant="ghost"
              aria-label="Eliminar"
              onClick={onEliminar}
            >
              <Trash2 className="size-3.5" />
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

export function Acciones({
  onCancelar,
  deshabilitado,
}: {
  onCancelar: () => void;
  deshabilitado?: boolean;
}) {
  return (
    <div className="flex gap-2">
      <Button type="submit" size="sm" disabled={deshabilitado}>
        <Check className="size-4" /> Guardar
      </Button>
      <Button type="button" size="sm" variant="ghost" onClick={onCancelar}>
        <X className="size-4" /> Cancelar
      </Button>
    </div>
  );
}

export function Campo({
  etiqueta,
  children,
}: {
  etiqueta: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1">
      <Label className="text-xs text-muted-foreground">{etiqueta}</Label>
      {children}
    </div>
  );
}

export const SELECT =
  "h-8 rounded-lg border bg-background px-2 text-sm focus-visible:ring-3 focus-visible:ring-ring/50";

// --------------------------------------------------------------------------
// Encabezado
// --------------------------------------------------------------------------

function Encabezado({
  cim,
  editable,
  onCambio,
}: {
  cim: Cim;
  editable: boolean;
  onCambio: (cim: Cim) => void;
}) {
  const [editando, setEditando] = useState(false);
  const [dominio, setDominio] = useState(cim.dominio);
  const [resumen, setResumen] = useState(cim.resumen);

  if (editando) {
    return (
      <form
        className="flex flex-col gap-3 rounded-lg border border-primary/40 bg-muted/30 p-3"
        onSubmit={(e) => {
          e.preventDefault();
          onCambio({
            ...cim,
            dominio: dominio.trim(),
            resumen: resumen.trim(),
          });
          setEditando(false);
        }}
      >
        <Campo etiqueta="Dominio del negocio">
          <Input value={dominio} onChange={(e) => setDominio(e.target.value)} />
        </Campo>
        <Campo etiqueta="Resumen">
          <Textarea
            value={resumen}
            onChange={(e) => setResumen(e.target.value)}
            className="min-h-24"
          />
        </Campo>
        <Acciones onCancelar={() => setEditando(false)} />
      </form>
    );
  }

  return (
    <div className="group relative rounded-lg bg-muted/40 p-4">
      <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
        Dominio
      </p>
      <h2 className="text-lg font-semibold first-letter:uppercase">
        {cim.dominio}
      </h2>
      <p className="mt-2 text-sm leading-relaxed">{cim.resumen}</p>
      {editable && (
        <Button
          type="button"
          size="icon-sm"
          variant="ghost"
          aria-label="Editar dominio y resumen"
          className="absolute top-2 right-2 opacity-60 group-hover:opacity-100"
          onClick={() => {
            setDominio(cim.dominio);
            setResumen(cim.resumen);
            setEditando(true);
          }}
        >
          <Pencil className="size-3.5" />
        </Button>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------
// Actores
// --------------------------------------------------------------------------

function TarjetaActor({ actor }: { actor: Actor }) {
  return (
    <div className="h-full rounded-lg border bg-card p-3 pr-16">
      <div className="flex items-center gap-2">
        <span className="flex size-8 items-center justify-center rounded-full bg-primary/10 text-primary">
          <UserRound className="size-4" />
        </span>
        <div>
          <p className="font-medium">{actor.nombre}</p>
          <p className="font-mono text-[11px] text-muted-foreground">
            {actor.identificador}
          </p>
        </div>
      </div>
      <p className="mt-2 text-sm text-muted-foreground">{actor.descripcion}</p>
      {actor.responsabilidades.length > 0 && (
        <ul className="mt-2 flex flex-wrap gap-1">
          {actor.responsabilidades.map((r) => (
            <li key={r}>
              <Badge variant="outline" className="font-normal">
                {r}
              </Badge>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function FormularioActor({
  actor,
  onGuardar,
  onCancelar,
}: {
  actor: Actor;
  onGuardar: (actor: Actor) => void;
  onCancelar: () => void;
}) {
  const [nombre, setNombre] = useState(actor.nombre);
  const [identificador, setIdentificador] = useState(actor.identificador);
  const [descripcion, setDescripcion] = useState(actor.descripcion);
  const [responsabilidades, setResponsabilidades] = useState(
    actor.responsabilidades.join("\n"),
  );

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        onGuardar({
          nombre: nombre.trim(),
          identificador: identificador.trim() || aIdentificador(nombre),
          descripcion: descripcion.trim(),
          responsabilidades: lineas(responsabilidades),
        });
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Campo etiqueta="Nombre">
          <Input
            value={nombre}
            onChange={(e) => setNombre(e.target.value)}
            autoFocus
          />
        </Campo>
        <Campo etiqueta="Identificador (snake_case)">
          <Input
            value={identificador}
            onChange={(e) => setIdentificador(e.target.value)}
            className="font-mono"
          />
        </Campo>
      </div>
      <Campo etiqueta="Descripción">
        <Textarea
          value={descripcion}
          onChange={(e) => setDescripcion(e.target.value)}
        />
      </Campo>
      <Campo etiqueta="Responsabilidades (una por línea)">
        <Textarea
          value={responsabilidades}
          onChange={(e) => setResponsabilidades(e.target.value)}
        />
      </Campo>
      <Acciones onCancelar={onCancelar} deshabilitado={!nombre.trim()} />
    </form>
  );
}

// --------------------------------------------------------------------------
// Historias
// --------------------------------------------------------------------------

function TarjetaHistoria({
  historia,
  actor,
  nombreActor,
}: {
  historia: HistoriaUsuario;
  actor?: string;
  nombreActor: Map<string, string>;
}) {
  return (
    <div className="rounded-lg border bg-card p-3 pr-16">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="secondary" className="font-mono">
          {historia.identificador}
        </Badge>
        <Badge
          variant="outline"
          className={cn(
            "gap-1",
            !actor && "border-destructive text-destructive",
          )}
        >
          <UserRound className="size-3" /> {actor ?? historia.actor}
        </Badge>
        {(historia.otros_actores ?? []).length > 0 && (
          <span className="text-xs text-muted-foreground">
            también:{" "}
            {(historia.otros_actores ?? [])
              .map((a) => nombreActor.get(a) ?? a)
              .join(", ")}
          </span>
        )}
      </div>
      <p className="mt-2 text-sm font-medium">{historia.necesidad}</p>
      <p className="text-sm text-muted-foreground">{historia.beneficio}</p>
      {historia.criterios_aceptacion.length > 0 && (
        <div className="mt-2">
          <p className="text-xs font-medium text-muted-foreground">
            Criterios de aceptación
          </p>
          <ul className="mt-1 flex flex-col gap-1">
            {historia.criterios_aceptacion.map((c) => (
              <li key={c} className="flex items-start gap-2 text-sm">
                <CircleCheck className="mt-0.5 size-3.5 shrink-0 text-emerald-600" />{" "}
                {c}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function FormularioHistoria({
  historia,
  actores,
  onGuardar,
  onCancelar,
}: {
  historia: HistoriaUsuario;
  actores: Actor[];
  onGuardar: (historia: HistoriaUsuario) => void;
  onCancelar: () => void;
}) {
  const [actor, setActor] = useState(historia.actor);
  const [otros, setOtros] = useState<string[]>(historia.otros_actores ?? []);
  const [necesidad, setNecesidad] = useState(historia.necesidad);
  const [beneficio, setBeneficio] = useState(historia.beneficio);
  const [criterios, setCriterios] = useState(
    historia.criterios_aceptacion.join("\n"),
  );

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        onGuardar({
          ...historia,
          actor,
          otros_actores: otros.filter((a) => a !== actor),
          necesidad: necesidad.trim(),
          beneficio: beneficio.trim(),
          criterios_aceptacion: lineas(criterios),
        });
      }}
    >
      <div className="flex flex-wrap items-center gap-3">
        <Badge variant="secondary" className="font-mono">
          {historia.identificador}
        </Badge>
        <Campo etiqueta="Actor">
          <select
            value={actor}
            onChange={(e) => setActor(e.target.value)}
            className={SELECT}
          >
            {actores.map((a) => (
              <option key={a.identificador} value={a.identificador}>
                {a.nombre}
              </option>
            ))}
            {!actores.some((a) => a.identificador === actor) && (
              <option value={actor}>{actor} (no existe)</option>
            )}
          </select>
        </Campo>
        {actores.length > 1 && (
          <Campo etiqueta="También pueden hacerlo">
            <div className="flex flex-wrap gap-3 text-sm">
              {actores
                .filter((a) => a.identificador !== actor)
                .map((a) => (
                  <label
                    key={a.identificador}
                    className="flex items-center gap-1.5"
                  >
                    <input
                      type="checkbox"
                      checked={otros.includes(a.identificador)}
                      onChange={(e) =>
                        setOtros((v) =>
                          e.target.checked
                            ? [...v, a.identificador]
                            : v.filter((x) => x !== a.identificador),
                        )
                      }
                    />
                    {a.nombre}
                  </label>
                ))}
            </div>
          </Campo>
        )}
      </div>
      <Campo etiqueta="Necesidad («Quiero…»)">
        <Textarea
          value={necesidad}
          onChange={(e) => setNecesidad(e.target.value)}
          autoFocus
        />
      </Campo>
      <Campo etiqueta="Beneficio («Para…»)">
        <Textarea
          value={beneficio}
          onChange={(e) => setBeneficio(e.target.value)}
        />
      </Campo>
      <Campo etiqueta="Criterios de aceptación (uno por línea)">
        <Textarea
          value={criterios}
          onChange={(e) => setCriterios(e.target.value)}
          className="min-h-24"
        />
      </Campo>
      <Acciones onCancelar={onCancelar} deshabilitado={!necesidad.trim()} />
    </form>
  );
}

// --------------------------------------------------------------------------
// Reglas
// --------------------------------------------------------------------------

const TONO_REGLA: Record<TipoRegla, string> = {
  restriccion: "bg-red-500/15 text-red-700 dark:text-red-300",
  calculo: "bg-blue-500/15 text-blue-700 dark:text-blue-300",
  derivacion: "bg-violet-500/15 text-violet-700 dark:text-violet-300",
  validacion: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
};

function TarjetaRegla({
  regla,
  termino,
}: {
  regla: ReglaNegocio;
  termino: Map<string, string>;
}) {
  return (
    <div className="flex flex-col gap-2 rounded-lg border bg-card p-3 pr-16 sm:flex-row sm:items-start">
      <div className="flex shrink-0 gap-2 sm:w-44 sm:flex-col sm:items-start">
        <Badge variant="secondary" className="font-mono">
          {regla.identificador}
        </Badge>
        <Badge
          className={cn("border-transparent", TONO_REGLA[regla.tipo])}
          title={TIPOS_REGLA[regla.tipo]?.ayuda}
        >
          {TIPOS_REGLA[regla.tipo]?.etiqueta ?? regla.tipo}
        </Badge>
      </div>
      <div className="flex flex-col gap-1">
        <p className="text-sm">{regla.enunciado}</p>
        <div className="flex flex-wrap gap-1">
          {regla.terminos_glosario.map((t) => (
            <Badge
              key={t}
              variant="outline"
              className={cn(
                "font-normal",
                !termino.has(t) && "border-destructive text-destructive",
              )}
            >
              {termino.get(t) ?? t}
            </Badge>
          ))}
        </div>
      </div>
    </div>
  );
}

function FormularioRegla({
  regla,
  glosario,
  onGuardar,
  onCancelar,
}: {
  regla: ReglaNegocio;
  glosario: TerminoGlosario[];
  onGuardar: (regla: ReglaNegocio) => void;
  onCancelar: () => void;
}) {
  const [enunciado, setEnunciado] = useState(regla.enunciado);
  const [tipo, setTipo] = useState<TipoRegla>(regla.tipo);
  const [terminos, setTerminos] = useState<string[]>(regla.terminos_glosario);
  const alternar = (id: string) =>
    setTerminos((actuales) =>
      actuales.includes(id)
        ? actuales.filter((t) => t !== id)
        : [...actuales, id],
    );

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        onGuardar({
          ...regla,
          enunciado: enunciado.trim(),
          tipo,
          terminos_glosario: terminos,
        });
      }}
    >
      <div className="flex flex-wrap items-end gap-3">
        <Badge variant="secondary" className="font-mono">
          {regla.identificador}
        </Badge>
        <Campo etiqueta="Tipo">
          <select
            value={tipo}
            onChange={(e) => setTipo(e.target.value as TipoRegla)}
            className={SELECT}
          >
            {(Object.keys(TIPOS_REGLA) as TipoRegla[]).map((t) => (
              <option key={t} value={t}>
                {TIPOS_REGLA[t].etiqueta} — {TIPOS_REGLA[t].ayuda}
              </option>
            ))}
          </select>
        </Campo>
      </div>
      <Campo etiqueta="Enunciado">
        <Textarea
          value={enunciado}
          onChange={(e) => setEnunciado(e.target.value)}
          autoFocus
        />
      </Campo>
      <Campo etiqueta="Términos del glosario que usa">
        <div className="flex flex-wrap gap-1">
          {glosario.map((t) => {
            const elegido = terminos.includes(t.identificador);
            return (
              <button
                key={t.identificador}
                type="button"
                aria-pressed={elegido}
                onClick={() => alternar(t.identificador)}
                className={cn(
                  "rounded-full border px-2 py-0.5 text-xs",
                  elegido
                    ? "border-primary bg-primary text-primary-foreground"
                    : "hover:bg-muted",
                )}
              >
                {t.termino}
              </button>
            );
          })}
        </div>
      </Campo>
      <Acciones
        onCancelar={onCancelar}
        deshabilitado={!enunciado.trim() || terminos.length === 0}
      />
    </form>
  );
}

// --------------------------------------------------------------------------
// Requisitos funcionales
// --------------------------------------------------------------------------

function TarjetaRequisito({
  requisito,
  historias,
}: {
  requisito: RequisitoFuncional;
  historias: HistoriaUsuario[];
}) {
  const existentes = new Map(
    historias.map((h) => [h.identificador, h.necesidad]),
  );
  return (
    <div className="flex flex-col gap-2 rounded-lg border bg-card p-3 pr-16 sm:flex-row sm:items-start">
      <Badge variant="secondary" className="shrink-0 font-mono">
        {requisito.identificador}
      </Badge>
      <div className="flex flex-col gap-1">
        <p className="text-sm">{requisito.enunciado}</p>
        <CriteriosAceptacion criterios={requisito.criterios_aceptacion ?? []} />
        <div className="flex flex-wrap gap-1">
          {requisito.historias.map((hu) => (
            <Badge
              key={hu}
              variant="outline"
              title={existentes.get(hu)}
              className={cn(
                "font-mono font-normal",
                !existentes.has(hu) && "border-destructive text-destructive",
              )}
            >
              {hu}
            </Badge>
          ))}
        </div>
      </div>
    </div>
  );
}

function FormularioRequisito({
  requisito,
  historias,
  onGuardar,
  onCancelar,
}: {
  requisito: RequisitoFuncional;
  historias: HistoriaUsuario[];
  onGuardar: (requisito: RequisitoFuncional) => void;
  onCancelar: () => void;
}) {
  const [elegidas, setElegidas] = useState<string[]>(requisito.historias);
  const alternar = (id: string) =>
    setElegidas((actuales) =>
      actuales.includes(id)
        ? actuales.filter((h) => h !== id)
        : [...actuales, id],
    );

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        onGuardar({ ...requisito, historias: elegidas });
      }}
    >
      <div className="flex items-start gap-2">
        <Badge variant="secondary" className="shrink-0 font-mono">
          {requisito.identificador}
        </Badge>
        <p className="text-sm">{requisito.enunciado}</p>
      </div>
      <Campo etiqueta="Historias que lo realizan">
        <div className="flex flex-col gap-1">
          {historias.map((h) => {
            const elegida = elegidas.includes(h.identificador);
            return (
              <button
                key={h.identificador}
                type="button"
                aria-pressed={elegida}
                onClick={() => alternar(h.identificador)}
                className={cn(
                  "flex items-start gap-2 rounded-md border px-2 py-1 text-left text-xs",
                  elegida ? "border-primary bg-primary/10" : "hover:bg-muted",
                )}
              >
                <span className="font-mono font-medium">{h.identificador}</span>
                <span className="text-muted-foreground">{h.necesidad}</span>
              </button>
            );
          })}
        </div>
      </Campo>
      <Acciones onCancelar={onCancelar} deshabilitado={elegidas.length === 0} />
    </form>
  );
}

/** Los criterios de aceptación de un requisito: lo que después se prueba. */
export function CriteriosAceptacion({ criterios }: { criterios: string[] }) {
  if (criterios.length === 0) return null;
  return (
    <ul className="flex flex-col gap-0.5 text-xs text-muted-foreground">
      {criterios.map((criterio, i) => (
        <li key={i} className="flex items-start gap-1.5">
          <CircleCheck className="mt-0.5 size-3 shrink-0 text-emerald-600" />
          {criterio}
        </li>
      ))}
    </ul>
  );
}

// --------------------------------------------------------------------------
// Requisitos no funcionales
// --------------------------------------------------------------------------

export function TarjetaNoFuncional({
  requisito,
}: {
  requisito: RequisitoNoFuncional;
}) {
  const categoria = CATEGORIAS_CALIDAD[categoriaCalidad(requisito.categoria)];
  return (
    <div className="h-full rounded-lg border bg-card p-3 pr-16">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="secondary" className="font-mono">
          {requisito.identificador}
        </Badge>
        <Badge variant="outline" title={categoria?.ayuda}>
          {categoria?.etiqueta ?? requisito.categoria}
        </Badge>
      </div>
      <p className="mt-2 text-sm">{requisito.enunciado}</p>
      <p className="mt-1 text-xs text-muted-foreground">
        {requisito.criterio_medible ? (
          <>
            <span className="font-medium">Se comprueba:</span>{" "}
            {requisito.criterio_medible}
          </>
        ) : (
          "Sin criterio medible: el negocio no dio una cifra."
        )}
      </p>
    </div>
  );
}

export function FormularioNoFuncional({
  requisito,
  onGuardar,
  onCancelar,
}: {
  requisito: RequisitoNoFuncional;
  onGuardar: (requisito: RequisitoNoFuncional) => void;
  onCancelar: () => void;
}) {
  const [categoria, setCategoria] = useState<CategoriaCalidad>(
    categoriaCalidad(requisito.categoria),
  );
  const [enunciado, setEnunciado] = useState(requisito.enunciado);
  const [criterio, setCriterio] = useState(requisito.criterio_medible ?? "");

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        onGuardar({
          ...requisito,
          categoria,
          enunciado: enunciado.trim(),
          criterio_medible: criterio.trim() || null,
        });
      }}
    >
      <div className="flex flex-wrap items-end gap-3">
        <Badge variant="secondary" className="font-mono">
          {requisito.identificador}
        </Badge>
        <Campo etiqueta="Categoría (ISO/IEC 25010:2023)">
          <select
            value={categoria}
            onChange={(e) => setCategoria(e.target.value as CategoriaCalidad)}
            className={SELECT}
          >
            {(Object.keys(CATEGORIAS_CALIDAD) as CategoriaCalidad[]).map(
              (c) => (
                <option key={c} value={c}>
                  {CATEGORIAS_CALIDAD[c].etiqueta} —{" "}
                  {CATEGORIAS_CALIDAD[c].ayuda}
                </option>
              ),
            )}
          </select>
        </Campo>
      </div>
      <Campo etiqueta="Enunciado">
        <Textarea
          value={enunciado}
          onChange={(e) => setEnunciado(e.target.value)}
          autoFocus
        />
      </Campo>
      <Campo etiqueta="Criterio medible (opcional: solo si el negocio dio una cifra)">
        <Input
          value={criterio}
          onChange={(e) => setCriterio(e.target.value)}
          placeholder="Ej.: menos de 2 segundos con 3 cajas a la vez"
        />
      </Campo>
      <Acciones onCancelar={onCancelar} deshabilitado={!enunciado.trim()} />
    </form>
  );
}

// --------------------------------------------------------------------------
// Glosario
// --------------------------------------------------------------------------

function Glosario({
  cim,
  editable,
  onCambio,
}: {
  cim: Cim;
  editable: boolean;
  onCambio: (cim: Cim) => void;
}) {
  const [editando, setEditando] = useState<number | null>(() => {
    // Un término recién agregado (vacío) se abre directamente en edición.
    const vacio = cim.glosario.findIndex((t) => !t.termino);
    return editable && vacio >= 0 ? vacio : null;
  });

  return (
    <div className="overflow-x-auto rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead className="w-44">Término</TableHead>
            <TableHead>Definición</TableHead>
            <TableHead className="w-48">Sinónimos</TableHead>
            {editable && <TableHead className="w-20" />}
          </TableRow>
        </TableHeader>
        <TableBody>
          {cim.glosario.map((t, i) =>
            editando === i ? (
              <FilaTerminoEditable
                key={`${t.identificador}-${i}`}
                termino={t}
                onGuardar={(nuevo) => {
                  onCambio(reemplazar(cim, "glosario", i, nuevo));
                  setEditando(null);
                }}
                onCancelar={() => setEditando(null)}
              />
            ) : (
              <TableRow key={`${t.identificador}-${i}`}>
                <TableCell className="align-top">
                  <p className="font-medium">{t.termino}</p>
                  <p className="font-mono text-[11px] text-muted-foreground">
                    {t.identificador}
                  </p>
                </TableCell>
                <TableCell className="align-top whitespace-normal">
                  {t.definicion}
                </TableCell>
                <TableCell className="align-top whitespace-normal text-muted-foreground">
                  {t.sinonimos.join(", ") || "—"}
                </TableCell>
                {editable && (
                  <TableCell className="align-top">
                    <div className="flex gap-1">
                      <Button
                        type="button"
                        size="icon-sm"
                        variant="ghost"
                        aria-label={`Editar ${t.termino}`}
                        onClick={() => setEditando(i)}
                      >
                        <Pencil className="size-3.5" />
                      </Button>
                      <Button
                        type="button"
                        size="icon-sm"
                        variant="ghost"
                        aria-label={`Eliminar ${t.termino}`}
                        onClick={() =>
                          onCambio(eliminar(cim, "glosario" as ListaCim, i))
                        }
                      >
                        <Trash2 className="size-3.5" />
                      </Button>
                    </div>
                  </TableCell>
                )}
              </TableRow>
            ),
          )}
        </TableBody>
      </Table>
    </div>
  );
}

function FilaTerminoEditable({
  termino,
  onGuardar,
  onCancelar,
}: {
  termino: TerminoGlosario;
  onGuardar: (termino: TerminoGlosario) => void;
  onCancelar: () => void;
}) {
  const [nombre, setNombre] = useState(termino.termino);
  const [identificador, setIdentificador] = useState(termino.identificador);
  const [definicion, setDefinicion] = useState(termino.definicion);
  const [sinonimos, setSinonimos] = useState(termino.sinonimos.join(", "));

  const guardar = () =>
    onGuardar({
      termino: nombre.trim(),
      // El identificador es el nombre de la entidad del PIM: en inglés y snake_case.
      identificador: identificador.trim() || aIdentificador(nombre),
      definicion: definicion.trim(),
      sinonimos: sinonimos
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
    });

  return (
    <TableRow className="bg-muted/30">
      <TableCell className="align-top">
        <div className="flex flex-col gap-1">
          <Input
            value={nombre}
            onChange={(e) => setNombre(e.target.value)}
            placeholder="Término"
            autoFocus
          />
          <Input
            value={identificador}
            onChange={(e) => setIdentificador(e.target.value)}
            placeholder="identificador"
            className="font-mono text-xs"
          />
        </div>
      </TableCell>
      <TableCell className="align-top">
        <Textarea
          value={definicion}
          onChange={(e) => setDefinicion(e.target.value)}
          className="min-h-16"
        />
      </TableCell>
      <TableCell className="align-top">
        <Input
          value={sinonimos}
          onChange={(e) => setSinonimos(e.target.value)}
          placeholder="separados por coma"
        />
      </TableCell>
      <TableCell className="align-top">
        <div className="flex gap-1">
          <Button
            type="button"
            size="icon-sm"
            aria-label="Guardar"
            disabled={!nombre.trim()}
            onClick={guardar}
          >
            <Check className="size-3.5" />
          </Button>
          <Button
            type="button"
            size="icon-sm"
            variant="ghost"
            aria-label="Cancelar"
            onClick={onCancelar}
          >
            <X className="size-3.5" />
          </Button>
        </div>
      </TableCell>
    </TableRow>
  );
}
