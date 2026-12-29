"""OE4: mide una aplicacion con el mismo instrumento, venga del pipeline o de la generacion directa."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import time
from datetime import date
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from comun_oe4 import (
    CASOS, OE4, carpeta_caso, RESULTADOS, ahora_utc, bajar, costo, escribir_proyecto, guardar_json, levantar,
    sumar_tokens,
)

MODELO_PLAN = "deepseek-flash"
REFERENCIA = re.compile(r"^\$p(\d+)\.([\w.]+)$")
RECHAZOS = {400, 409, 422}
INSTRUMENTO = 3
# Funcionalidad de la hoja cuyos escenarios corren sobre una base vacia (version 2).
FUNCIONALIDAD_BASE_VACIA = "reportes"


# --------------------------------------------------------------------------
# Plan de pruebas sobre el OpenAPI
# --------------------------------------------------------------------------


class PasoHTTP(BaseModel):
    metodo: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    ruta: str = Field(description="Ruta EXACTA del OpenAPI, con sus {parametros} (p. ej. /products/{product_id}).")
    parametros_ruta: dict[str, Any] = Field(default_factory=dict, description="Valor de cada {parametro} de la ruta.")
    query: dict[str, Any] = Field(default_factory=dict)
    cuerpo: dict[str, Any] | list[Any] | None = Field(default=None, description="Cuerpo JSON, o null.")
    formulario: bool = Field(default=False, description="true solo si el OpenAPI pide application/x-www-form-urlencoded.")
    espera: Literal["exito", "rechazo"] = Field(description="'exito' (2xx) o 'rechazo' (el sistema debe negarse con 4xx).")
    campos_esperados: dict[str, Any] = Field(
        default_factory=dict,
        description="Campos de la respuesta y su valor (solo con 'exito'). Si devuelve una lista, alguno debe tenerlos todos.",
    )


class EscenarioHTTP(BaseModel):
    criterio: str = Field(description="Identificador del criterio de la hoja (CA-01).")
    pasos: list[PasoHTTP] = Field(min_length=1)


class NoVerificable(BaseModel):
    criterio: str
    motivo: str = Field(min_length=15, description="Que le falta a ESTA API para comprobarlo.")


class PlanHTTP(BaseModel):
    autenticacion: list[PasoHTTP] = Field(
        default_factory=list,
        description="Pasos para obtener un token si la API lo exige (crear la primera cuenta, iniciar sesion). Vacio si no hace falta.",
    )
    campo_token: str | None = Field(default=None, description="Campo de la respuesta del ultimo paso de autenticacion con el token.")
    escenarios: list[EscenarioHTTP] = Field(default_factory=list)
    no_verificables: list[NoVerificable] = Field(default_factory=list)


SISTEMA_PLAN = """Eres un probador de software. Recibes los criterios de aceptacion que el dueno de un negocio
aprobo y el OpenAPI de una aplicacion. Por cada criterio escribes un escenario de pasos HTTP que lo
comprueba desde fuera, usando SOLO las rutas y los metodos de ese OpenAPI, con sus nombres de campo
exactos. No supones rutas que no existen.

Reglas:
- Un escenario por criterio, o el criterio en 'no_verificables' si a ESTA API le falta lo necesario
  (explica que le falta). No marques como no verificable algo que la API si permite.
- La base empieza vacia: cada escenario crea lo que necesita. Todos los escenarios corren en orden
  sobre la misma base, asi que usa valores unicos por escenario (por ejemplo, agrega el numero del
  criterio a nombres, codigos y documentos de identidad).
- Si la API pide un numero o un codigo que el criterio no da (por ejemplo, un numero de venta), usa un
  valor distinto en cada alta, tambien entre escenarios: nunca envies el mismo valor dos veces.
- Los criterios con "base_vacia": true corren cada uno sobre una base vacia: lo que el informe muestre
  sale solo de lo que crea ese escenario.
- Para reusar un valor de una respuesta anterior escribe exactamente '$p<N>.<campo>' (el campo del
  paso N del mismo escenario; para listas, '$p<N>.0.<campo>').
- 'rechazo' es cuando el criterio pide que el sistema se niegue; 'campos_esperados' solo con 'exito'.
- Si la API exige token, 'autenticacion' lo obtiene una vez para todos los escenarios, y
  'campo_token' dice en que campo viene.
- La fecha de hoy es {hoy}."""


def _openapi_compacto(openapi: dict[str, Any]) -> dict[str, Any]:
    """El OpenAPI sin textos largos: rutas, metodos, parametros, cuerpos y esquemas."""
    def limpiar(nodo: Any) -> Any:
        if isinstance(nodo, dict):
            return {k: limpiar(v) for k, v in nodo.items() if k not in ("description", "example", "examples", "title")}
        if isinstance(nodo, list):
            return [limpiar(v) for v in nodo]
        return nodo

    return {"paths": limpiar(openapi.get("paths", {})),
            "components": limpiar((openapi.get("components") or {}).get("schemas", {}))}


def problemas_del_plan(plan: PlanHTTP, openapi: dict[str, Any], criterios: list[str]) -> list[str]:
    rutas = {ruta: {m.upper() for m in metodos} for ruta, metodos in openapi.get("paths", {}).items()}
    problemas: list[str] = []
    declarados = [e.criterio for e in plan.escenarios] + [n.criterio for n in plan.no_verificables]
    for c in sorted(set(criterios) - set(declarados)):
        problemas.append(f"el criterio {c} no tiene escenario ni motivo")
    for c in sorted({d for d in declarados if declarados.count(d) > 1}):
        problemas.append(f"el criterio {c} aparece mas de una vez")
    for c in sorted(set(declarados) - set(criterios)):
        problemas.append(f"{c} no es un criterio de la hoja")

    def revisar(pasos: list[PasoHTTP], etiqueta: str) -> None:
        for n, paso in enumerate(pasos, start=1):
            if paso.ruta not in rutas:
                problemas.append(f"{etiqueta}, paso {n}: la ruta {paso.ruta} no esta en el OpenAPI")
            elif paso.metodo not in rutas[paso.ruta]:
                problemas.append(f"{etiqueta}, paso {n}: {paso.ruta} no admite {paso.metodo} (admite {sorted(rutas[paso.ruta])})")
            for nombre in re.findall(r"{(\w+)}", paso.ruta):
                if nombre not in paso.parametros_ruta:
                    problemas.append(f"{etiqueta}, paso {n}: falta el parametro de ruta {nombre}")
            if paso.espera == "rechazo" and paso.campos_esperados:
                problemas.append(f"{etiqueta}, paso {n}: un rechazo no lleva campos esperados")
            for ref in _referencias([paso.parametros_ruta, paso.query, paso.cuerpo, paso.campos_esperados]):
                m = REFERENCIA.match(ref)
                if not m or not 1 <= int(m.group(1)) < n:
                    problemas.append(f"{etiqueta}, paso {n}: la referencia {ref} no apunta a un paso anterior "
                                     f"(los pasos se numeran desde 1: el primero es $p1)")

    revisar(plan.autenticacion, "autenticacion")
    for e in plan.escenarios:
        revisar(e.pasos, e.criterio)
    return problemas


def _referencias(nodo: Any) -> list[str]:
    if isinstance(nodo, str):
        return [nodo] if nodo.startswith("$p") else []
    if isinstance(nodo, dict):
        return [r for v in nodo.values() for r in _referencias(v)]
    if isinstance(nodo, list):
        return [r for v in nodo for r in _referencias(v)]
    return []


def planificar(criterios: list[dict[str, Any]], openapi: dict[str, Any]) -> tuple[PlanHTTP | None, dict, list]:
    """El plan del agente, validado; hasta tres intentos con los problemas encontrados."""
    from agents.base import extract_token_usage, invocar_estructurado
    from benchmarks.modelos import catalogo

    llm = catalogo()[MODELO_PLAN].construir()
    ids = [c["identificador"] for c in criterios]
    hoja = [{"identificador": c["identificador"], "criterio": c["texto"],
             **({"base_vacia": True} if c["funcionalidad"] == FUNCIONALIDAD_BASE_VACIA else {})}
            for c in criterios]
    mensajes = [
        ("system", SISTEMA_PLAN.format(hoy=date.today().isoformat())),
        ("human", "<criterios>\n" + json.dumps(hoja, ensure_ascii=False, indent=1) + "\n</criterios>\n\n"
                  "<openapi>\n" + json.dumps(_openapi_compacto(openapi), ensure_ascii=False) + "\n</openapi>"),
    ]
    tokens: dict[str, int] = {}
    historial = []
    for intento in range(1, 4):
        respuesta, _ = invocar_estructurado(llm, PlanHTTP, mensajes)
        tokens = sumar_tokens(tokens, extract_token_usage(respuesta.get("raw")))
        try:
            parsed = respuesta.get("parsed")
            plan = parsed if isinstance(parsed, PlanHTTP) else PlanHTTP.model_validate(parsed or json.loads(
                getattr(respuesta.get("raw"), "content", "") or "{}"))
        except Exception as exc:  # noqa: BLE001
            historial.append({"intento": intento, "problemas": [f"respuesta invalida: {exc}"[:500]]})
            continue
        problemas = problemas_del_plan(plan, openapi, ids)
        historial.append({"intento": intento, "problemas": problemas})
        if not problemas:
            return plan, tokens, historial
        mensajes = mensajes + [("ai", plan.model_dump_json()),
                               ("human", "El plan tiene estos problemas; corrigelos y devuelve el plan completo:\n- "
                                         + "\n- ".join(problemas))]
    return None, tokens, historial


# --------------------------------------------------------------------------
# Ejecucion del plan (sin IA)
# --------------------------------------------------------------------------


def _valor(respuesta: Any, camino: str) -> Any:
    actual = respuesta
    for parte in camino.split("."):
        if isinstance(actual, list) and parte.isdigit() and int(parte) < len(actual):
            actual = actual[int(parte)]
        elif isinstance(actual, dict) and parte in actual:
            actual = actual[parte]
        else:
            return None
    return actual


def _resolver(nodo: Any, respuestas: list[Any]) -> Any:
    if isinstance(nodo, str):
        m = REFERENCIA.match(nodo)
        return _valor(respuestas[int(m.group(1)) - 1], m.group(2)) if m else nodo
    if isinstance(nodo, dict):
        return {k: _resolver(v, respuestas) for k, v in nodo.items()}
    if isinstance(nodo, list):
        return [_resolver(v, respuestas) for v in nodo]
    return nodo


def _igual(esperado: Any, obtenido: Any) -> bool:
    """Igualdad tolerante y recursiva: en una lista, cada elemento esperado esta en la obtenida."""
    from agents.aceptacion_agent import iguales

    if isinstance(esperado, dict):
        return isinstance(obtenido, dict) and all(_igual(v, _valor(obtenido, k)) for k, v in esperado.items())
    if isinstance(esperado, list):
        return isinstance(obtenido, list) and all(any(_igual(e, o) for o in obtenido) for e in esperado)
    return iguales(esperado, obtenido)


def _coincide(esperados: dict[str, Any], cuerpo: Any) -> bool:
    def uno(fila: Any) -> bool:
        return isinstance(fila, dict) and all(_igual(v, _valor(fila, k)) for k, v in esperados.items())

    if isinstance(cuerpo, list):
        return any(uno(f) for f in cuerpo)
    if isinstance(cuerpo, dict) and not uno(cuerpo):
        # Listados envueltos: {"items": [...]} o {"data": [...]}
        return any(isinstance(v, list) and any(uno(f) for f in v) for v in cuerpo.values())
    return uno(cuerpo)


def _llamar(cliente: httpx.Client, paso: PasoHTTP, respuestas: list[Any]) -> tuple[int, Any]:
    ruta = paso.ruta
    for nombre, valor in _resolver(paso.parametros_ruta, respuestas).items():
        ruta = ruta.replace("{" + nombre + "}", str(valor))
    cuerpo = _resolver(paso.cuerpo, respuestas)
    args: dict[str, Any] = {"params": _resolver(paso.query, respuestas) or None}
    if cuerpo is not None:
        args["data" if paso.formulario else "json"] = cuerpo
    r = cliente.request(paso.metodo, ruta, **args)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, r.text[:500]


def _autenticar(cliente: httpx.Client, plan: PlanHTTP) -> tuple[dict[str, Any], int]:
    """Los pasos de autenticacion del plan; deja el token en el cliente."""
    if not plan.autenticacion:
        return {"ok": True}, 0
    respuestas: list[Any] = []
    for paso in plan.autenticacion:
        _, cuerpo = _llamar(cliente, paso, respuestas)
        respuestas.append(cuerpo)
    token = _valor(respuestas[-1], plan.campo_token) if plan.campo_token else None
    if token:
        cliente.headers["Authorization"] = f"Bearer {token}"
        return {"ok": True}, len(respuestas)
    return {"ok": False, "ultima_respuesta": str(respuestas[-1])[:300]}, len(respuestas)


def ejecutar(plan: PlanHTTP, url: str, base_vacia: set[str] | None = None,
             reiniciar: Any = None) -> dict[str, Any]:
    """Corre el plan. Los escenarios de `base_vacia` corren tras `reiniciar()`, que devuelve la URL nueva."""
    llamadas = 0
    reinicios = 0
    errores_5xx: list[dict[str, Any]] = []
    base_vacia = base_vacia or set()
    cliente = httpx.Client(base_url=url, timeout=20)
    try:
        sesion, n = _autenticar(cliente, plan)
        llamadas += n
        resultados = []
        for escenario in plan.escenarios:
            if escenario.criterio in base_vacia and reiniciar is not None:
                cliente.close()
                nueva = reiniciar()
                reinicios += 1
                if nueva is None:
                    resultados.append({"criterio": escenario.criterio, "estado": "error",
                                       "detalle": "la aplicacion no volvio a arrancar sobre una base vacia"})
                    cliente = httpx.Client(base_url=url, timeout=20)
                    continue
                url = nueva
                cliente = httpx.Client(base_url=url, timeout=20)
                _, n = _autenticar(cliente, plan)
                llamadas += n
            respuestas = []
            estado, detalle = "cumple", None
            for n, paso in enumerate(escenario.pasos, start=1):
                try:
                    codigo, cuerpo = _llamar(cliente, paso, respuestas)
                except httpx.HTTPError as exc:
                    estado, detalle = "error", f"paso {n}: {exc}"
                    break
                llamadas += 1
                respuestas.append(cuerpo)
                if codigo >= 500:
                    errores_5xx.append({"criterio": escenario.criterio, "paso": n, "ruta": paso.ruta, "codigo": codigo})
                if paso.espera == "exito":
                    if not 200 <= codigo < 300:
                        estado, detalle = "no_cumple", f"paso {n}: {paso.metodo} {paso.ruta} -> {codigo} {str(cuerpo)[:200]}"
                        break
                    if paso.campos_esperados and not _coincide(_resolver(paso.campos_esperados, respuestas), cuerpo):
                        estado, detalle = "no_cumple", f"paso {n}: campos distintos de {paso.campos_esperados}; recibio {str(cuerpo)[:300]}"
                        break
                elif codigo not in RECHAZOS:
                    estado, detalle = "no_cumple", f"paso {n}: se esperaba un rechazo 4xx y llego {codigo}"
                    break
            resultados.append({"criterio": escenario.criterio, "estado": estado, "detalle": detalle})
        for n in plan.no_verificables:
            resultados.append({"criterio": n.criterio, "estado": "no_verificable", "detalle": n.motivo})
    finally:
        cliente.close()
    return {"sesion": sesion, "llamadas": llamadas, "reinicios": reinicios, "errores_5xx": errores_5xx,
            "resultados": sorted(resultados, key=lambda r: r["criterio"])}


# --------------------------------------------------------------------------
# Mantenibilidad estatica
# --------------------------------------------------------------------------


def estaticas(carpeta: Path) -> dict[str, Any]:
    from radon.complexity import cc_visit
    from radon.metrics import mi_visit
    from radon.raw import analyze

    archivos = [p for p in carpeta.rglob("*.py") if "tests" not in p.parts and "node_modules" not in p.parts]
    sloc = 0
    complejidades: list[int] = []
    mis: list[float] = []
    for p in archivos:
        codigo = p.read_text(encoding="utf-8", errors="replace")
        try:
            sloc += analyze(codigo).sloc
            complejidades.extend(b.complexity for b in cc_visit(codigo))
            mis.append(mi_visit(codigo, multi=True))
        except SyntaxError:
            continue
    return {
        "archivos_py": len(archivos),
        "sloc": sloc,
        "bloques": len(complejidades),
        "cc_media": round(sum(complejidades) / len(complejidades), 2) if complejidades else None,
        "cc_max": max(complejidades) if complejidades else None,
        "bloques_cc_mayor_10": sum(c > 10 for c in complejidades),
        "mi_media": round(sum(mis) / len(mis), 2) if mis else None,
    }


# --------------------------------------------------------------------------
# Proyecto del pipeline
# --------------------------------------------------------------------------


def proyecto_del_pipeline(corrida: Path, destino: Path) -> Path:
    """El proyecto autonomo que entrega el pipeline: su codigo y su despliegue, sin cuentas de prueba."""
    from services.m2t_service import render_docker

    code = json.loads((corrida / "code.json").read_text(encoding="utf-8"))
    psm = json.loads((corrida / "psm.json").read_text(encoding="utf-8"))
    archivos = list(code.get("archivos") or [])
    docker = render_docker(psm.get("pila", "fastapi_postgresql"), destino.name, clave_etiqueta="mda.oe4",
                           autonomo=True, usuarios_de_prueba=False)
    archivos += [{"ruta": r, "contenido": c} for r, c in docker.items()]
    if destino.exists():
        shutil.rmtree(destino)
    return escribir_proyecto(archivos, destino)


# --------------------------------------------------------------------------


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("caso")
    grupo = ap.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--directo", help="Carpeta de una corrida de generar_directo.py.")
    grupo.add_argument("--pipeline", help="Carpeta de una corrida de evaluacion/herramientas/run_e2e.py.")
    ap.add_argument("--plan", help="Plan ya validado (plan.json de una medicion anterior): no se llama al LLM.")
    args = ap.parse_args()

    from services.aceptacion_congelada import leer

    hoja = leer(carpeta_caso(args.caso) / "aceptacion.json")
    criterios = [c.model_dump(mode="json") for c in hoja.criterios]
    if args.directo:
        corrida = Path(args.directo)
        proyecto, servicios, enfoque = corrida / "proyecto", None, "directo"
        salida = corrida
    else:
        corrida = Path(args.pipeline)
        salida = RESULTADOS / args.caso / f"pipeline-{corrida.name}"
        proyecto = proyecto_del_pipeline(corrida, salida / "proyecto")
        servicios, enfoque = ["db", "app"], "pipeline"

    inicio = ahora_utc()
    nombre_compose = f"oe4-medir-{salida.name}".lower().replace("_", "-").replace(".", "-")
    t0 = time.perf_counter()
    arranque = levantar(proyecto, nombre_compose, servicios)
    medicion: dict[str, Any] = {"enfoque": enfoque, "caso": args.caso, "corrida": str(corrida),
                                "inicio_utc": inicio.isoformat(), "arranca": arranque["arranca"],
                                "arranque": {k: arranque[k] for k in ("etapa", "log")},
                                "instrumento": INSTRUMENTO,
                                "hoja": {"version": hoja.version, "sha256": hoja.sha256, "criterios": len(criterios)}}
    try:
        if arranque["arranca"]:
            openapi = httpx.get(f"{arranque['url']}/openapi.json", timeout=10).json()
            guardar_json(salida / "openapi.json", openapi)
            if args.plan:
                plan = PlanHTTP.model_validate_json(Path(args.plan).read_text(encoding="utf-8"))
                problemas = problemas_del_plan(plan, openapi, [c["identificador"] for c in criterios])
                if problemas:
                    raise SystemExit(f"El plan {args.plan} no sirve para este OpenAPI: {problemas[:5]}")
                medicion["plan"] = {"reutilizado": str(args.plan), "costo_usd": 0.0, "intentos": [], "valido": True}
            else:
                plan, tokens, historial = planificar(criterios, openapi)
                medicion["plan"] = {"modelo": MODELO_PLAN, "tokens": tokens, "costo_usd": costo(MODELO_PLAN, tokens, inicio),
                                    "intentos": historial, "valido": plan is not None}
            if plan is not None:
                guardar_json(salida / "plan.json", plan.model_dump(mode="json"))
                # Version 3: todos los escenarios sobre una base vacia.
                base_vacia = {c["identificador"] for c in criterios}

                def reiniciar() -> str | None:
                    bajar(proyecto, nombre_compose)
                    otra = levantar(proyecto, nombre_compose, servicios)
                    return otra["url"] if otra["arranca"] else None

                ejecucion = ejecutar(plan, arranque["url"], base_vacia, reiniciar)
                medicion.update(ejecucion)
                estados = [r["estado"] for r in ejecucion["resultados"]]
                medicion["aceptacion"] = round(estados.count("cumple") / len(criterios), 4)
                medicion["conteo"] = {e: estados.count(e) for e in ("cumple", "no_cumple", "no_verificable", "error")}
    finally:
        bajar(proyecto, nombre_compose)
    medicion["estaticas"] = estaticas(proyecto)
    medicion["segundos"] = round(time.perf_counter() - t0, 1)
    guardar_json(salida / "medicion.json", medicion)
    print(json.dumps({k: medicion.get(k) for k in ("enfoque", "arranca", "aceptacion", "conteo")}, ensure_ascii=False))
    print("5xx:", len(medicion.get("errores_5xx") or []), "| estaticas:", medicion["estaticas"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
