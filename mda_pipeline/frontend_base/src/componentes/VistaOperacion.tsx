import { useCallback, useEffect, useState } from "react";

import { ejecutar, type Respuesta } from "../lib/api";
import { textoDelBoton } from "../lib/formato";
import { seCargaSola, type Entidad, type Modelo, type Operacion } from "../lib/modelo";
import { descripcionExtra, etiquetaDe, naturalezaDe, nombreDe } from "../lib/navegacion";
import type { Valores } from "../lib/peticion";
import { erroresDelFormulario, resumenDeErrores } from "../lib/validacion";
import { CampoFormulario } from "./Campos";
import { Resultado } from "./Resultado";

/**
 * Una operación del sistema a pantalla completa: su formulario y su resultado. Un
 * listado o una consulta sin datos obligatorios se cargan solos al abrir.
 */
export function VistaOperacion({ modelo, entidad, op }: { modelo: Modelo; entidad: Entidad; op: Operacion }) {
  const [valores, setValores] = useState<Valores>({});
  const [respuesta, setRespuesta] = useState<Respuesta | null>(null);
  const [cargando, setCargando] = useState(false);
  const [errores, setErrores] = useState<Record<string, string>>({});
  const naturaleza = naturalezaDe(op);

  const enviar = useCallback(
    async (valoresActuales: Valores) => {
      setCargando(true);
      setRespuesta(await ejecutar(modelo, op, valoresActuales));
      setCargando(false);
    },
    [modelo, op],
  );

  useEffect(() => {
    if (seCargaSola(op)) void enviar({});
  }, [op, enviar]);

  const cambiar = (nombre: string, valor: Valores[string]) => {
    setValores((actuales) => ({ ...actuales, [nombre]: valor }));
    if (Object.keys(errores).length) setErrores({});
  };

  const alEnviar = (evento: React.FormEvent) => {
    evento.preventDefault();
    const encontrados = erroresDelFormulario(op, valores);
    setErrores(encontrados);
    if (Object.keys(encontrados).length) {
      setRespuesta({ ok: false, error: `Revisa el formulario. ${resumenDeErrores(op, encontrados)}` });
      return;
    }
    if (naturaleza === "eliminacion" && !window.confirm("¿Confirmas esta operación? No se puede deshacer.")) return;
    void enviar(valores);
  };

  const exito = respuesta?.ok && naturaleza !== "listado" && naturaleza !== "consulta";
  const peligrosa = naturaleza === "eliminacion";

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-5">
      <header>
        <nav aria-label="Ubicación" className="flex flex-wrap items-center gap-1.5 text-sm text-slate-500">
          <a href="#/" className="hover:text-indigo-700 hover:underline">
            Inicio
          </a>
          <span aria-hidden>/</span>
          <span>{nombreDe(entidad)}</span>
        </nav>
        <h2 className="mt-1 text-2xl font-semibold tracking-tight text-balance">{etiquetaDe(op)}</h2>
        {descripcionExtra(op) && <p className="mt-1 max-w-3xl text-slate-600">{descripcionExtra(op)}</p>}
        <details className="mt-2 text-xs text-slate-400">
          <summary className="w-fit cursor-pointer select-none hover:text-slate-600">Detalles técnicos</summary>
          <p className="mt-1 font-mono" title="Trazabilidad: historia de usuario → operación">
            {op.origen_cim} → {op.identificador} · {op.metodo} {op.ruta}
          </p>
        </details>
      </header>

      {(op.entrada.length > 0 || !seCargaSola(op)) && (
        <form onSubmit={alEnviar} noValidate className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          {op.entrada.length > 0 && (
            <div className="grid gap-4 sm:grid-cols-2">
              {op.entrada.map((campo) => (
                <CampoFormulario
                  key={campo.nombre}
                  modelo={modelo}
                  campo={campo}
                  valor={valores[campo.nombre]}
                  errores={errores}
                  ruta={campo.nombre}
                  onCambio={(valor) => cambiar(campo.nombre, valor)}
                />
              ))}
            </div>
          )}
          <div className={op.entrada.length > 0 ? "mt-5 flex items-center gap-3" : "flex items-center gap-3"}>
            <button
              type="submit"
              disabled={cargando}
              className={`rounded-lg px-4 py-2 text-sm font-medium text-white disabled:opacity-60 ${
                peligrosa ? "bg-red-600 hover:bg-red-700" : "bg-indigo-600 hover:bg-indigo-700"
              }`}
            >
              {cargando ? "Procesando…" : textoDelBoton(op)}
            </button>
            {seCargaSola(op) && <span className="text-xs text-slate-500">Se actualiza al abrir la página.</span>}
          </div>
        </form>
      )}

      {cargando && !respuesta && <p className="text-sm text-slate-500">Cargando…</p>}
      {respuesta &&
        (respuesta.ok ? (
          <Resultado op={op} datos={respuesta.datos} exito={Boolean(exito)} />
        ) : (
          <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            {respuesta.error}
          </p>
        ))}
    </div>
  );
}
