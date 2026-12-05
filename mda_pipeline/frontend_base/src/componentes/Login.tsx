import { useEffect, useState } from "react";

import { iniciarSesion } from "../lib/api";
import { estadoAcceso, pidePrimerIngreso, primerIngreso, problemaDeClave, type EstadoAcceso } from "../lib/cuentas";
import type { Modelo } from "../lib/modelo";
import type { Sesion } from "../lib/sesion";

/** Inicio de sesión; sin cuentas, la primera visita crea la del administrador (ADR-054). */
export function Login({ modelo, onSesion }: { modelo: Modelo; onSesion: (sesion: Sesion) => void }) {
  const [estado, setEstado] = useState<EstadoAcceso | null>(null);

  useEffect(() => {
    estadoAcceso(modelo).then(setEstado);
  }, [modelo]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 p-4">
      <div className="w-full max-w-sm rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <p className="text-xs font-semibold tracking-wide text-indigo-600 uppercase">Sistema</p>
        <h1 className="mt-1 text-lg font-semibold">{modelo.titulo}</h1>
        {pidePrimerIngreso(estado) ? (
          <PrimerIngreso modelo={modelo} estado={estado!} onSesion={onSesion} />
        ) : (
          <Entrar modelo={modelo} demostracion={estado?.demostracion ?? true} onSesion={onSesion} />
        )}
      </div>
    </div>
  );
}

function Entrar({
  modelo,
  demostracion,
  onSesion,
}: {
  modelo: Modelo;
  demostracion: boolean;
  onSesion: (sesion: Sesion) => void;
}) {
  const [usuario, setUsuario] = useState("");
  const [clave, setClave] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const roles = modelo.acceso?.roles ?? [];

  const entrar = async (evento: React.FormEvent) => {
    evento.preventDefault();
    setEnviando(true);
    const resultado = await iniciarSesion(modelo, usuario.trim(), clave);
    setEnviando(false);
    if (resultado.ok) onSesion(resultado.sesion);
    else setError(resultado.error);
  };

  return (
    <form onSubmit={entrar}>
      <p className="mt-1 text-sm text-slate-500">Inicia sesión para continuar.</p>
      <Campo id="usuario" etiqueta="Usuario" valor={usuario} onCambio={setUsuario} autoFocus />
      <Campo id="clave" etiqueta="Clave" valor={clave} onCambio={setClave} tipo="password" />
      {error && <p className="mt-3 text-sm text-red-700">{error}</p>}
      <button
        type="submit"
        disabled={!usuario.trim() || !clave || enviando}
        className="mt-5 w-full rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
      >
        {enviando ? "Entrando…" : "Entrar"}
      </button>
      {demostracion && roles.length > 0 && (
        <div className="mt-5 border-t border-slate-100 pt-4 text-xs text-slate-500">
          <p className="font-medium text-amber-700">Modo demostración</p>
          <p className="mt-0.5">Usuarios de prueba (usuario y clave iguales). En un negocio real se desactivan.</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {roles.map((r) => (
              <button
                key={r.identificador}
                type="button"
                onClick={() => {
                  setUsuario(r.identificador);
                  setClave(r.identificador);
                }}
                className="rounded-full border border-slate-200 px-2 py-0.5 hover:bg-slate-100"
              >
                {r.nombre}
              </button>
            ))}
          </div>
        </div>
      )}
    </form>
  );
}

/** La primera visita sin cuentas: crea la del administrador con su propia clave. */
function PrimerIngreso({
  modelo,
  estado,
  onSesion,
}: {
  modelo: Modelo;
  estado: EstadoAcceso;
  onSesion: (sesion: Sesion) => void;
}) {
  const [usuario, setUsuario] = useState("");
  const [clave, setClave] = useState("");
  const [confirmacion, setConfirmacion] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  const crear = async (evento: React.FormEvent) => {
    evento.preventDefault();
    const problema = problemaDeClave(clave, confirmacion);
    if (problema) return setError(problema);
    setEnviando(true);
    const resultado = await primerIngreso(modelo, usuario.trim(), clave);
    setEnviando(false);
    if (resultado.ok) onSesion(resultado.datos);
    else setError(resultado.error);
  };

  return (
    <form onSubmit={crear}>
      <p className="mt-1 text-sm text-slate-500">
        Es la primera vez que se usa el sistema. Crea tu cuenta de{" "}
        <span className="font-medium text-slate-700">{estado.nombre_administrador}</span>: con ella darás de alta las
        cuentas de las demás personas.
      </p>
      <Campo id="usuario" etiqueta="Usuario" valor={usuario} onCambio={setUsuario} autoFocus />
      <Campo id="clave" etiqueta="Clave" valor={clave} onCambio={setClave} tipo="password" />
      <Campo id="confirmacion" etiqueta="Repite la clave" valor={confirmacion} onCambio={setConfirmacion} tipo="password" />
      {error && <p className="mt-3 text-sm text-red-700">{error}</p>}
      <button
        type="submit"
        disabled={!usuario.trim() || !clave || enviando}
        className="mt-5 w-full rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
      >
        {enviando ? "Creando…" : "Crear mi cuenta y entrar"}
      </button>
    </form>
  );
}

export function Campo({
  id,
  etiqueta,
  valor,
  onCambio,
  tipo = "text",
  autoFocus = false,
}: {
  id: string;
  etiqueta: string;
  valor: string;
  onCambio: (valor: string) => void;
  tipo?: string;
  autoFocus?: boolean;
}) {
  return (
    <>
      <label className="mt-3 block text-sm font-medium" htmlFor={id}>
        {etiqueta}
      </label>
      <input
        id={id}
        type={tipo}
        autoFocus={autoFocus}
        value={valor}
        onChange={(e) => onCambio(e.target.value)}
        className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
      />
    </>
  );
}
