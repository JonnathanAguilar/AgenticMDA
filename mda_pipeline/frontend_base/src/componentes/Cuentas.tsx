import { useCallback, useEffect, useState } from "react";

import { cambiarClave, cambiarCuenta, crearCuenta, listarCuentas, problemaDeClave, type Cuenta } from "../lib/cuentas";
import type { Modelo } from "../lib/modelo";
import type { Sesion } from "../lib/sesion";
import { Campo } from "./Login";

/** Las cuentas de la aplicación: el administrador las crea, desactiva y restablece (ADR-054). */
export function Cuentas({ modelo, sesion }: { modelo: Modelo; sesion: Sesion }) {
  const roles = modelo.acceso?.roles ?? [];
  const [cuentas, setCuentas] = useState<Cuenta[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [usuario, setUsuario] = useState("");
  const [rol, setRol] = useState(roles[0]?.identificador ?? "");
  const [clave, setClave] = useState("");

  const cargar = useCallback(async () => {
    const resultado = await listarCuentas(modelo);
    if (resultado.ok) setCuentas(resultado.datos);
    else setError(resultado.error);
  }, [modelo]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const crear = async (evento: React.FormEvent) => {
    evento.preventDefault();
    setAviso(null);
    const problema = problemaDeClave(clave);
    if (problema) return setError(problema);
    const resultado = await crearCuenta(modelo, { usuario: usuario.trim(), rol, clave });
    if (!resultado.ok) return setError(resultado.error);
    setError(null);
    setAviso(`Cuenta «${resultado.datos.usuario}» creada. Entrégale su clave: podrá cambiarla al entrar.`);
    setUsuario("");
    setClave("");
    cargar();
  };

  const cambiar = async (cuenta: Cuenta, cambio: { rol?: string; activa?: boolean; clave?: string }) => {
    setAviso(null);
    const resultado = await cambiarCuenta(modelo, cuenta.usuario, cambio);
    if (!resultado.ok) return setError(resultado.error);
    setError(null);
    if (cambio.clave) setAviso(`Clave de «${cuenta.usuario}» restablecida.`);
    cargar();
  };

  return (
    <section className="mx-auto max-w-3xl">
      <h2 className="text-lg font-semibold">Cuentas</h2>
      <p className="mt-1 text-sm text-slate-500">
        Quién puede entrar al sistema y con qué rol. Las claves se guardan cifradas: nadie puede verlas, solo
        restablecerlas.
      </p>
      {error && <p className="mt-3 rounded-lg bg-red-50 p-2 text-sm text-red-700">{error}</p>}
      {aviso && <p className="mt-3 rounded-lg bg-emerald-50 p-2 text-sm text-emerald-800">{aviso}</p>}

      <div className="mt-4 overflow-x-auto rounded-xl border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs text-slate-500">
            <tr>
              <th className="px-3 py-2 font-medium">Usuario</th>
              <th className="px-3 py-2 font-medium">Rol</th>
              <th className="px-3 py-2 font-medium">Estado</th>
              <th className="px-3 py-2 font-medium">Acciones</th>
            </tr>
          </thead>
          <tbody>
            {cuentas.map((c) => {
              const propia = c.usuario === sesion.usuario;
              return (
                <tr key={c.usuario} className="border-t border-slate-100">
                  <td className="px-3 py-2 font-medium">
                    {c.usuario}
                    {propia && <span className="ml-1 text-xs font-normal text-slate-400">(tú)</span>}
                  </td>
                  <td className="px-3 py-2">
                    <select
                      value={c.rol}
                      disabled={propia}
                      onChange={(e) => cambiar(c, { rol: e.target.value })}
                      className="rounded-md border border-slate-300 px-2 py-1 text-sm"
                      aria-label={`Rol de ${c.usuario}`}
                    >
                      {roles.map((r) => (
                        <option key={r.identificador} value={r.identificador}>
                          {r.nombre}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="px-3 py-2">
                    <span className={c.activa ? "text-emerald-700" : "text-slate-400"}>
                      {c.activa ? "Activa" : "Desactivada"}
                    </span>
                  </td>
                  <td className="flex flex-wrap gap-2 px-3 py-2">
                    {!propia && (
                      <button
                        type="button"
                        onClick={() => cambiar(c, { activa: !c.activa })}
                        className="rounded-md border border-slate-200 px-2 py-1 text-xs hover:bg-slate-100"
                      >
                        {c.activa ? "Desactivar" : "Activar"}
                      </button>
                    )}
                    <RestablecerClave usuario={c.usuario} onRestablecer={(nueva) => cambiar(c, { clave: nueva })} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <form onSubmit={crear} className="mt-6 rounded-xl border border-slate-200 bg-white p-4">
        <h3 className="font-medium">Nueva cuenta</h3>
        <div className="grid gap-x-4 sm:grid-cols-3">
          <div>
            <Campo id="nueva-usuario" etiqueta="Usuario" valor={usuario} onCambio={setUsuario} />
          </div>
          <div>
            <label className="mt-3 block text-sm font-medium" htmlFor="nueva-rol">
              Rol
            </label>
            <select
              id="nueva-rol"
              value={rol}
              onChange={(e) => setRol(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              {roles.map((r) => (
                <option key={r.identificador} value={r.identificador}>
                  {r.nombre}
                </option>
              ))}
            </select>
          </div>
          <div>
            <Campo id="nueva-clave" etiqueta="Clave inicial" valor={clave} onCambio={setClave} tipo="password" />
          </div>
        </div>
        <button
          type="submit"
          disabled={!usuario.trim() || !clave}
          className="mt-4 rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          Crear cuenta
        </button>
      </form>
    </section>
  );
}

function RestablecerClave({ usuario, onRestablecer }: { usuario: string; onRestablecer: (nueva: string) => void }) {
  const [abierto, setAbierto] = useState(false);
  const [nueva, setNueva] = useState("");
  if (!abierto)
    return (
      <button
        type="button"
        onClick={() => setAbierto(true)}
        className="rounded-md border border-slate-200 px-2 py-1 text-xs hover:bg-slate-100"
      >
        Restablecer clave
      </button>
    );
  return (
    <span className="flex items-center gap-1">
      <input
        type="password"
        value={nueva}
        onChange={(e) => setNueva(e.target.value)}
        placeholder="Clave nueva"
        aria-label={`Clave nueva de ${usuario}`}
        className="w-28 rounded-md border border-slate-300 px-2 py-1 text-xs"
      />
      <button
        type="button"
        disabled={nueva.length < 6}
        onClick={() => {
          onRestablecer(nueva);
          setNueva("");
          setAbierto(false);
        }}
        className="rounded-md bg-indigo-600 px-2 py-1 text-xs text-white disabled:opacity-50"
      >
        Guardar
      </button>
    </span>
  );
}

/** Cada usuario cambia su propia clave. */
export function MiClave({ modelo }: { modelo: Modelo }) {
  const [actual, setActual] = useState("");
  const [nueva, setNueva] = useState("");
  const [confirmacion, setConfirmacion] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [hecho, setHecho] = useState(false);

  const guardar = async (evento: React.FormEvent) => {
    evento.preventDefault();
    setHecho(false);
    const problema = problemaDeClave(nueva, confirmacion);
    if (problema) return setError(problema);
    const resultado = await cambiarClave(modelo, actual, nueva);
    if (!resultado.ok) return setError(resultado.error);
    setError(null);
    setHecho(true);
    setActual("");
    setNueva("");
    setConfirmacion("");
  };

  return (
    <form onSubmit={guardar} className="mx-auto max-w-sm rounded-xl border border-slate-200 bg-white p-6">
      <h2 className="text-lg font-semibold">Cambiar mi clave</h2>
      <Campo id="actual" etiqueta="Clave actual" valor={actual} onCambio={setActual} tipo="password" />
      <Campo id="nueva" etiqueta="Clave nueva" valor={nueva} onCambio={setNueva} tipo="password" />
      <Campo id="confirmar" etiqueta="Repite la clave nueva" valor={confirmacion} onCambio={setConfirmacion} tipo="password" />
      {error && <p className="mt-3 text-sm text-red-700">{error}</p>}
      {hecho && <p className="mt-3 text-sm text-emerald-700">Listo: usa tu clave nueva la próxima vez.</p>}
      <button
        type="submit"
        disabled={!actual || !nueva}
        className="mt-5 w-full rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
      >
        Guardar
      </button>
    </form>
  );
}
