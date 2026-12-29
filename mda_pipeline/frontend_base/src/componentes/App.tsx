import { useEffect, useMemo, useState } from "react";

import { registrarEtiquetas } from "../lib/formato";
import type { Entidad, Modelo, Operacion } from "../lib/modelo";
import { agrupar, direccion, etiquetaDe, naturalezaDe, nombreDe, operacionInicial, ubicar } from "../lib/navegacion";
import { entidadesDelRol, guardarSesion, leerSesion, SESION_VENCIDA, type Sesion } from "../lib/sesion";
import { Cuentas, MiClave } from "./Cuentas";
import { Login } from "./Login";
import { VistaOperacion } from "./VistaOperacion";

/**
 * Si el sistema tiene acceso por roles (C5), pide sesión primero; después, el menú
 * muestra solo las operaciones que el rol puede ejecutar.
 */
export function App({ modelo: completo }: { modelo: Modelo }) {
  // Las etiquetas en español de todo el modelo, para los campos que no traen la suya.
  useMemo(() => registrarEtiquetas(completo), [completo]);
  const [sesion, setSesion] = useState<Sesion | null>(() => (completo.acceso ? leerSesion() : null));

  useEffect(() => {
    const vencida = () => setSesion(null);
    window.addEventListener(SESION_VENCIDA, vencida);
    return () => window.removeEventListener(SESION_VENCIDA, vencida);
  }, []);

  if (completo.acceso && !sesion) return <Login modelo={completo} onSesion={setSesion} />;
  const modelo = completo.acceso
    ? { ...completo, entidades: entidadesDelRol(completo.entidades, completo.acceso, sesion?.rol ?? null) }
    : completo;
  const salir = () => {
    guardarSesion(null);
    setSesion(null);
  };
  return <Navegacion key={sesion?.rol ?? ""} modelo={modelo} sesion={sesion} onSalir={salir} />;
}

/** Sin dirección (o `#/`), la app abre en la página de inicio. */
const esInicio = (hash: string) => hash === "" || hash === "#" || hash === "#/";

/** Con más registros que esto, el menú ofrece un buscador. */
const ENTIDADES_PARA_BUSCAR = 6;

/** Menú por entidad con sus operaciones agrupadas; en el móvil es un cajón. */
function Navegacion({ modelo, sesion, onSalir }: { modelo: Modelo; sesion: Sesion | null; onSalir: () => void }) {
  const [hash, setHash] = useState(() => window.location.hash);
  const [menuAbierto, setMenuAbierto] = useState(false);
  const [filtro, setFiltro] = useState("");

  useEffect(() => {
    const alCambiar = () => {
      setHash(window.location.hash);
      setMenuAbierto(false);
    };
    window.addEventListener("hashchange", alCambiar);
    return () => window.removeEventListener("hashchange", alCambiar);
  }, []);

  useEffect(() => {
    if (!menuAbierto) return;
    const alTeclear = (e: KeyboardEvent) => e.key === "Escape" && setMenuAbierto(false);
    window.addEventListener("keydown", alTeclear);
    return () => window.removeEventListener("keydown", alTeclear);
  }, [menuAbierto]);

  const inicio = esInicio(hash);
  const { entidad, operacion } = ubicar(modelo, hash);
  // Las cuentas son de la plataforma (ADR-054): el administrador las gestiona; cada uno cambia su clave.
  const administra = Boolean(sesion && modelo.acceso?.administrador === sesion.rol);
  const vistaDeCuenta = hash === "#/cuentas" && administra ? "cuentas" : hash === "#/mi-clave" && sesion ? "clave" : null;
  const entidadActual = inicio || vistaDeCuenta ? undefined : entidad;

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 md:flex-row">
      {/* Barra superior del móvil: nombre del sistema y botón del menú. */}
      <header className="sticky top-0 z-20 flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3 md:hidden">
        <a href="#/" className="min-w-0 leading-snug font-semibold">
          {modelo.titulo}
        </a>
        <button
          type="button"
          className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-1.5 text-sm font-medium focus-visible:outline-2 focus-visible:outline-indigo-600"
          aria-expanded={menuAbierto}
          aria-controls="menu-sistema"
          onClick={() => setMenuAbierto(true)}
        >
          <IconoMenu /> Menú
        </button>
      </header>

      {menuAbierto && (
        <div className="fixed inset-0 z-30 bg-slate-900/40 md:hidden" aria-hidden onClick={() => setMenuAbierto(false)} />
      )}

      <aside
        id="menu-sistema"
        className={`fixed inset-y-0 left-0 z-40 flex w-[min(20rem,85vw)] flex-col border-r border-slate-200 bg-white shadow-xl transition-transform duration-200 motion-reduce:transition-none md:sticky md:top-0 md:z-auto md:h-screen md:w-72 md:shrink-0 md:translate-x-0 md:shadow-none ${
          menuAbierto ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex items-start justify-between gap-2 border-b border-slate-100 p-4">
          <a href="#/" className="min-w-0">
            <span className="block text-xs font-medium text-indigo-600">Sistema</span>
            <span className="mt-0.5 block text-base leading-snug font-semibold">{modelo.titulo}</span>
          </a>
          <button
            type="button"
            className="rounded-lg px-2 py-1 text-sm text-slate-500 hover:bg-slate-100 md:hidden"
            aria-label="Cerrar el menú"
            onClick={() => setMenuAbierto(false)}
          >
            ✕
          </button>
        </div>
        {sesion && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-2 text-xs text-slate-500">
            <span>
              {sesion.usuario}, <span className="font-medium text-slate-700">{sesion.nombre_rol}</span>
            </span>
            <span className="flex gap-3">
              {administra && (
                <a href="#/cuentas" className="text-indigo-600 hover:underline">
                  Cuentas
                </a>
              )}
              <a href="#/mi-clave" className="text-indigo-600 hover:underline">
                Mi clave
              </a>
              <button type="button" onClick={onSalir} className="text-indigo-600 hover:underline">
                Salir
              </button>
            </span>
          </div>
        )}
        <MenuEntidades
          modelo={modelo}
          actual={entidadActual}
          operacion={operacion}
          inicio={inicio}
          filtro={filtro}
          onFiltro={setFiltro}
        />
        <p className="border-t border-slate-100 p-4 text-xs text-slate-400">
          Generado por Agentic MDA, arquitectura {modelo.estilo === "hexagonal" ? "hexagonal" : "por capas"}
        </p>
      </aside>
      <main className="min-w-0 flex-1 p-4 md:p-8">
        {vistaDeCuenta === "cuentas" && sesion ? (
          <Cuentas modelo={modelo} sesion={sesion} />
        ) : vistaDeCuenta === "clave" ? (
          <MiClave modelo={modelo} />
        ) : inicio && modelo.entidades.length > 0 ? (
          <Inicio modelo={modelo} />
        ) : entidad && operacion ? (
          <VistaOperacion key={operacion.identificador} modelo={modelo} entidad={entidad} op={operacion} />
        ) : (
          <div className="mx-auto mt-16 max-w-md rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center">
            <p className="font-medium">No hay operaciones disponibles</p>
            <p className="mt-1 text-sm text-slate-500">
              {sesion ? "Tu rol no tiene operaciones asignadas en este sistema." : "El sistema no tiene operaciones."}
            </p>
          </div>
        )}
      </main>
    </div>
  );
}

function IconoMenu() {
  return (
    <svg viewBox="0 0 20 20" className="size-4" aria-hidden fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M3 5h14M3 10h14M3 15h14" strokeLinecap="round" />
    </svg>
  );
}

function Flecha({ abierta }: { abierta: boolean }) {
  return (
    <svg
      viewBox="0 0 20 20"
      className={`size-4 shrink-0 text-slate-400 transition-transform motion-reduce:transition-none ${abierta ? "rotate-90" : ""}`}
      aria-hidden
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
    >
      <path d="m8 5 5 5-5 5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

const normalizar = (texto: string) =>
  texto
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase();

/**
 * Las entidades como desplegables: la actual se abre sola y el usuario puede abrir o
 * cerrar las demás. Con un filtro escrito, se muestran abiertas las que coinciden.
 */
function MenuEntidades({
  modelo,
  actual,
  operacion,
  inicio,
  filtro,
  onFiltro,
}: {
  modelo: Modelo;
  actual: Entidad | undefined;
  operacion: Operacion | undefined;
  inicio: boolean;
  filtro: string;
  onFiltro: (texto: string) => void;
}) {
  const [abiertas, setAbiertas] = useState<Set<string>>(() => new Set(actual ? [actual.id] : []));
  const [actualVista, setActualVista] = useState(actual?.id);
  if (actual?.id !== actualVista) {
    setActualVista(actual?.id);
    if (actual && !abiertas.has(actual.id)) setAbiertas(new Set([...abiertas, actual.id]));
  }
  const alternar = (id: string) =>
    setAbiertas((previas) => {
      const nuevas = new Set(previas);
      if (nuevas.has(id)) nuevas.delete(id);
      else nuevas.add(id);
      return nuevas;
    });

  const buscado = normalizar(filtro.trim());
  const coincide = (texto: string | undefined) => !buscado || normalizar(texto ?? "").includes(buscado);
  const visibles = modelo.entidades
    .map((e) => {
      const grupos = agrupar(e)
        .map((g) => ({
          ...g,
          operaciones: coincide(nombreDe(e)) ? g.operaciones : g.operaciones.filter((op) => coincide(etiquetaDe(op))),
        }))
        .filter((g) => g.operaciones.length > 0);
      return { entidad: e, grupos };
    })
    .filter((v) => v.grupos.length > 0);

  return (
    <nav aria-label="Menú del sistema" className="flex-1 overflow-y-auto p-2">
      <a
        href="#/"
        aria-current={inicio ? "page" : undefined}
        className={`mb-1 flex items-center rounded-lg px-3 py-2 text-sm ${
          inicio ? "bg-indigo-50 font-medium text-indigo-700" : "text-slate-600 hover:bg-slate-100"
        }`}
      >
        Inicio
      </a>
      {modelo.entidades.length > ENTIDADES_PARA_BUSCAR && (
        <label className="mb-2 block px-1">
          <span className="sr-only">Buscar en el menú</span>
          <input
            type="search"
            value={filtro}
            onChange={(e) => onFiltro(e.target.value)}
            placeholder="Buscar en el menú"
            className="w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-sm outline-none focus:border-indigo-400 focus:bg-white focus:ring-2 focus:ring-indigo-100"
          />
        </label>
      )}
      {visibles.length === 0 && <p className="px-3 py-2 text-sm text-slate-500">Nada coincide con «{filtro}».</p>}
      {visibles.map(({ entidad: e, grupos }) => {
        const abierta = Boolean(buscado) || abiertas.has(e.id);
        const esActual = e.id === actual?.id;
        return (
          <div key={e.id} className="mb-0.5">
            <button
              type="button"
              aria-expanded={abierta}
              onClick={() => alternar(e.id)}
              title={e.descripcion}
              className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm focus-visible:outline-2 focus-visible:outline-indigo-600 ${
                esActual ? "font-semibold text-slate-900" : "text-slate-700 hover:bg-slate-100"
              }`}
            >
              <Flecha abierta={abierta} />
              <span className="min-w-0 flex-1">{nombreDe(e)}</span>
              <span className="text-xs font-normal text-slate-400">{e.operaciones.length}</span>
            </button>
            {abierta && (
              <div className="mb-2 ml-5 border-l border-slate-200 pl-2">
                {grupos.map((grupo) => (
                  <div key={grupo.titulo} className="mt-1">
                    <p className="px-2 pt-1 text-xs font-medium text-slate-400">{grupo.titulo}</p>
                    {grupo.operaciones.map((op) => {
                      const elegida = esActual && op.identificador === operacion?.identificador;
                      return (
                        <a
                          key={op.identificador}
                          href={direccion(e, op)}
                          aria-current={elegida ? "page" : undefined}
                          className={`block rounded-md px-2 py-1.5 text-sm ${
                            elegida ? "bg-indigo-50 font-medium text-indigo-700" : "text-slate-600 hover:bg-slate-100"
                          }`}
                        >
                          {etiquetaDe(op)}
                        </a>
                      );
                    })}
                  </div>
                ))}
              </div>
            )}
          </div>
        );
      })}
    </nav>
  );
}

/**
 * La página de inicio: cada registro del negocio con sus accesos más usados (ver y
 * registrar), para no obligar a recorrer el menú en el mostrador.
 */
function Inicio({ modelo }: { modelo: Modelo }) {
  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6">
      <header>
        <h2 className="text-2xl font-semibold tracking-tight">{modelo.titulo}</h2>
        <p className="mt-1 text-slate-600">Elija qué quiere hacer.</p>
      </header>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {modelo.entidades.map((e) => {
          // Accesos con verbo corto; los demás listados conservan su nombre.
          const operaciones = agrupar(e).flatMap((g) => g.operaciones);
          const registrar = operaciones.find((op) => naturalezaDe(op) === "creacion");
          const [lista, ...otrasListas] = operaciones.filter((op) => naturalezaDe(op) === "listado");
          const accesos: { op: Operacion; texto: string; principal: boolean }[] = [
            ...(registrar ? [{ op: registrar, texto: "Registrar", principal: true }] : []),
            ...(lista ? [{ op: lista, texto: "Ver la lista", principal: false }] : []),
            ...otrasListas.slice(0, 2).map((op) => ({ op, texto: etiquetaDe(op), principal: false })),
          ];
          const primera = operacionInicial(e);
          return (
            <section key={e.id} className="flex flex-col rounded-xl border border-slate-200 bg-white p-4">
              <h3 className="font-semibold">
                {primera ? (
                  <a href={direccion(e, primera)} className="hover:text-indigo-700">
                    {nombreDe(e)}
                  </a>
                ) : (
                  nombreDe(e)
                )}
              </h3>
              {e.descripcion && <p className="mt-1 text-sm text-slate-500">{e.descripcion}</p>}
              {accesos.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {accesos.map(({ op, texto, principal }) => (
                    <a
                      key={op.identificador}
                      href={direccion(e, op)}
                      title={etiquetaDe(op)}
                      className={`max-w-full rounded-lg px-3 py-1.5 text-left text-sm font-medium ${
                        principal
                          ? "bg-indigo-600 text-white hover:bg-indigo-700"
                          : "border border-slate-200 text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      {texto}
                    </a>
                  ))}
                </div>
              )}
            </section>
          );
        })}
      </div>
    </div>
  );
}
