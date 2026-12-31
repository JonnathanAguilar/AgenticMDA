"""ADR-060: selección del modelo de REQUISITOS, ARQ y PATRONES (experimento oe3-aux). Sin llamadas a modelos."""

from __future__ import annotations

import argparse
import itertools
import json
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PIPELINE = RAIZ / "mda_pipeline"
sys.path.insert(0, str(PIPELINE))
sys.path.insert(0, str(RAIZ / "evaluacion" / "herramientas"))

from oe3_regla_r4 import MARGEN, _diferencia, _ic_bootstrap  # noqa: E402

EXPERIMENTO = "oe3-aux"
AGENTES = ("REQUISITOS", "ARQ", "PATRONES")
MODELOS = ("gpt-6-luna", "deepseek-flash", "deepseek-v4-pro", "gpt-6.1-sol")
JUICIOS = PIPELINE / "benchmarks" / "resultados" / "juicios"
DESTINO = RAIZ / "evaluacion" / "oe3"
VALIDEZ_MIN = 0.90
TOPE_COSTO = 5.0
KAPPA_MIN = 0.60
SEMILLA = 20261111


def _ensayos() -> list[dict]:
    import oe3_ensayos

    return [e for e in oe3_ensayos.listar(EXPERIMENTO, sin_artefacto=False) if e["agente"] in AGENTES]


def _juicios(rol: str) -> list[dict]:
    ruta = JUICIOS / f"{EXPERIMENTO}--{rol}.json"
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else []


# --------------------------------------------------------------------------
# Muestra y acuerdo entre jueces (REQUISITOS)
# --------------------------------------------------------------------------


def muestra(_: argparse.Namespace) -> int:
    """20 % de los ensayos válidos de REQUISITOS, estratificado por modelo, más las anclas."""
    rng = random.Random(SEMILLA)
    por_modelo: dict[str, list[dict]] = defaultdict(list)
    for e in _ensayos():
        if e["agente"] == "REQUISITOS" and e.get("estado") == "valido":
            por_modelo[e["modelo"]].append(e)
    elegidos = []
    for modelo, ensayos in sorted(por_modelo.items()):
        k = max(1, round(0.2 * len(ensayos)))
        elegidos += rng.sample(sorted(ensayos, key=lambda e: (e["caso"], e["repeticion"])), k)
    artefactos = [{"experimento": EXPERIMENTO, "clave": ["REQUISITOS", e["modelo"], e["caso"], e["repeticion"]]}
                  for e in elegidos]
    casos = sorted({e["caso"] for e in elegidos})
    artefactos += [{"experimento": EXPERIMENTO, "clave": ["REQUISITOS", "ancla", c, 0]} for c in casos]
    ruta = JUICIOS / f"muestra-{EXPERIMENTO}.json"
    if ruta.exists():
        raise SystemExit(f"{ruta} ya existe: la muestra no se rehace.")
    ruta.write_text(json.dumps({"semilla": SEMILLA, "artefactos": artefactos}, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    print(f"{len(artefactos)} artefactos en {ruta}")
    return 0


def acuerdo(_: argparse.Namespace) -> dict:
    from benchmarks.juez import _estado, kappa_ponderada

    def por_clave(juicios: list[dict]) -> dict[tuple, dict]:
        return {(j["agente"], j["modelo"], j["caso"], j["repeticion"]): j for j in juicios}

    opus, sonnet = por_clave(_juicios("principal")), por_clave(_juicios("secundario"))
    pares, contexto = [], [0, 0]
    for clave in sorted(set(opus) & set(sonnet)):
        for bloque in ("cobertura", "fidelidad"):
            a = {v["identificador"]: _estado(v) for v in opus[clave]["juicio"][bloque]}
            b = {v["identificador"]: _estado(v) for v in sonnet[clave]["juicio"][bloque]}
            for ident in sorted(set(a) & set(b)):
                if "contexto" in (a[ident], b[ident]):
                    contexto[0] += a[ident] == b[ident]
                    contexto[1] += 1
                else:
                    pares.append((a[ident], b[ident]))
    resultado = {"artefactos": len(set(opus) & set(sonnet)), "pares_ordinales": len(pares),
                 "kappa_ponderada": kappa_ponderada(pares),
                 "acuerdo_en_contexto": round(contexto[0] / contexto[1], 4) if contexto[1] else None}
    resultado["juez_en_la_regla"] = (resultado["kappa_ponderada"] or 0) >= KAPPA_MIN
    print(json.dumps(resultado, ensure_ascii=False, indent=1))
    return resultado


# --------------------------------------------------------------------------
# Exactitud por capa
# --------------------------------------------------------------------------


def _por_caso(ensayos: list[dict]) -> dict[tuple, list[dict]]:
    grupos: dict[tuple, list[dict]] = defaultdict(list)
    for e in ensayos:
        if e.get("estado") == "valido" and e.get("artefacto"):
            grupos[(e["modelo"], e["caso"])].append(e)
    return grupos


def exactitud_requisitos(ensayos: list[dict], con_juez: bool) -> dict[tuple, float]:
    if con_juez:
        return {(j["modelo"], j["caso"], j["repeticion"]): j["puntaje"]["f1"]
                for j in _juicios("principal")
                if j["agente"] == "REQUISITOS" and j["modelo"] != "ancla" and j["puntaje"].get("f1") is not None}
    salida = {}
    for (modelo, caso), grupo in _por_caso([e for e in ensayos if e["agente"] == "REQUISITOS"]).items():
        n = [len(e["artefacto"].get("requisitos_funcionales", [])) for e in grupo]
        if len(n) >= 2 and statistics.fmean(n):
            salida[(modelo, caso, 0)] = max(0.0, 1 - statistics.pstdev(n) / statistics.fmean(n))
    return salida


def exactitud_arq(ensayos: list[dict]) -> dict[tuple, float]:
    return {(modelo, caso, 0): float(len({e["artefacto"].get("estilo_recomendado") for e in grupo}) == 1)
            for (modelo, caso), grupo in _por_caso([e for e in ensayos if e["agente"] == "ARQ"]).items()
            if len(grupo) >= 2}


def exactitud_patrones(ensayos: list[dict]) -> dict[tuple, float]:
    salida = {}
    for (modelo, caso), grupo in _por_caso([e for e in ensayos if e["agente"] == "PATRONES"]).items():
        conjuntos = [{s["regla"] for s in e["artefacto"].get("estrategias", [])} for e in grupo]
        pares = [len(a & b) / len(a | b) if a | b else 1.0 for a, b in itertools.combinations(conjuntos, 2)]
        if pares:
            salida[(modelo, caso, 0)] = statistics.fmean(pares)
    return salida


def consenso_arq(ensayos: list[dict]) -> tuple[dict[str, float], list[str]]:
    """Informativo: acuerdo de cada modelo con el estilo mayoritario de los 12 ensayos del caso.

    Un caso con empate no tiene estilo mayoritario: se informa aparte y no entra en el promedio.
    """
    por_caso: dict[str, list[dict]] = defaultdict(list)
    for e in ensayos:
        if e["agente"] == "ARQ" and e.get("estado") == "valido" and e.get("artefacto"):
            por_caso[e["caso"]].append(e)
    aciertos: dict[str, list[int]] = defaultdict(list)
    sin_mayoria = []
    for caso, grupo in sorted(por_caso.items()):
        estilos = [e["artefacto"].get("estilo_recomendado") for e in grupo]
        frecuentes = Counter(estilos).most_common(2)
        if len(frecuentes) == 2 and frecuentes[0][1] == frecuentes[1][1]:
            sin_mayoria.append(caso)
            continue
        for e, estilo in zip(grupo, estilos):
            aciertos[e["modelo"]].append(int(estilo == frecuentes[0][0]))
    return {m: round(statistics.fmean(v), 4) for m, v in sorted(aciertos.items())}, sin_mayoria


# --------------------------------------------------------------------------
# Regla (ADR-060)
# --------------------------------------------------------------------------


def aplicar_regla(agente: str, ensayos: list[dict], exactitud: dict[tuple, float], rng: random.Random) -> dict:
    filas = {}
    for modelo in MODELOS:
        propios = [e for e in ensayos if e["agente"] == agente and e["modelo"] == modelo]
        validos = [e for e in propios if e.get("estado") == "valido"]
        por_caso: dict[str, list[float]] = defaultdict(list)
        for (m, caso, _), v in exactitud.items():
            if m == modelo:
                por_caso[caso].append(v)
        medias = {c: statistics.fmean(v) for c, v in por_caso.items()}
        segundos = [e["segundos"] for e in validos if e.get("segundos") is not None]
        filas[modelo] = {
            "ensayos": len(propios), "validos": len(validos),
            "validez": round(len(validos) / len(propios), 4) if propios else None,
            "exactitud": round(statistics.fmean(medias.values()), 4) if medias else None,
            "exactitud_ic95": _ic_bootstrap(medias, rng),
            "costo_por_valido_usd": round(sum(e.get("costo_usd") or 0 for e in propios) / len(validos), 5)
            if validos else None,
            "latencia_mediana_s": round(statistics.median(segundos), 1) if segundos else None,
            "_por_caso": medias,
        }
    costos = [f["costo_por_valido_usd"] for f in filas.values() if f["costo_por_valido_usd"]]
    barato = min(costos) if costos else None
    for f in filas.values():
        c = f["costo_por_valido_usd"]
        f["multiplo_del_mas_barato"] = round(c / barato, 2) if c and barato else None
        f["viable"] = bool((f["validez"] or 0) >= VALIDEZ_MIN and f["multiplo_del_mas_barato"] is not None
                           and f["multiplo_del_mas_barato"] <= TOPE_COSTO and f["exactitud"] is not None)
    viables = [m for m, f in filas.items() if f["viable"]]
    mejor = max(viables, key=lambda m: filas[m]["exactitud"]) if viables else None
    empatados, comparaciones = ([mejor] if mejor else []), {}
    for m in viables:
        if m == mejor:
            continue
        d = _diferencia(filas[mejor]["_por_caso"], filas[m]["_por_caso"], rng)
        ic = d["ic95"]
        d["empate"] = (ic is not None and ic[0] <= 0 <= ic[1]) or abs(d["diferencia"] or 0) < MARGEN
        comparaciones[f"{mejor} - {m}"] = d
        if d["empate"]:
            empatados.append(m)
    elegido = min(empatados, key=lambda m: (filas[m]["costo_por_valido_usd"], filas[m]["latencia_mediana_s"] or 1e9)) \
        if empatados else None
    for f in filas.values():
        f.pop("_por_caso")
    return {"filas": filas, "viables": viables, "mayor_exactitud": mejor, "empatados": empatados,
            "comparaciones": comparaciones, "elegido": elegido,
            "advertencia": None if mejor and len(empatados) == 1 else
            "Diferencias no concluyentes entre los empatados: decide el costo." if empatados else
            "Ningún candidato es viable."}


def seleccionar(_: argparse.Namespace) -> int:
    rng = random.Random(SEMILLA)
    ensayos = _ensayos()
    hay_sonnet = bool(_juicios("secundario"))
    estado_juez = acuerdo(_) if hay_sonnet else {"juez_en_la_regla": False, "motivo": "sin juicios de Sonnet"}
    resultado = {
        "REQUISITOS": aplicar_regla("REQUISITOS", ensayos,
                                    exactitud_requisitos(ensayos, estado_juez["juez_en_la_regla"]), rng),
        "ARQ": aplicar_regla("ARQ", ensayos, exactitud_arq(ensayos), rng),
        "PATRONES": aplicar_regla("PATRONES", ensayos, exactitud_patrones(ensayos), rng),
    }
    resultado["REQUISITOS"]["juez"] = estado_juez
    acuerdo_arq, sin_mayoria = consenso_arq(ensayos)
    resultado["ARQ"]["acuerdo_con_el_consenso"] = acuerdo_arq
    resultado["ARQ"]["casos_sin_mayoria"] = sin_mayoria
    DESTINO.mkdir(parents=True, exist_ok=True)
    (DESTINO / "seleccion_aux.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    for agente, r in resultado.items():
        print(f"\n## {agente}: elegido {r['elegido']} ({r['advertencia'] or 'diferencia concluyente'})")
        for m, f in r["filas"].items():
            print(f"  {m:<16} {f['validos']}/{f['ensayos']} exact {f['exactitud']} {f['exactitud_ic95']} "
                  f"USD {f['costo_por_valido_usd']} x{f['multiplo_del_mas_barato']} lat {f['latencia_mediana_s']} "
                  f"viable={f['viable']}")
        for k, d in r["comparaciones"].items():
            print(f"  {k}: {d['diferencia']} {d['ic95']} empate={d['empate']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="comando", required=True)
    for nombre, f in (("muestra", muestra), ("acuerdo", acuerdo), ("seleccionar", seleccionar)):
        sub.add_parser(nombre).set_defaults(f=f)
    args = ap.parse_args()
    salida = args.f(args)
    return salida if isinstance(salida, int) else 0


if __name__ == "__main__":
    raise SystemExit(main())
