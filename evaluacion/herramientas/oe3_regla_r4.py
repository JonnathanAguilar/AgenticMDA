"""OE3: la regla de selección propuesta en la reunión 04 aplicada a los datos ya generados de oe3-v3."""

from __future__ import annotations

import json
import random
import statistics
import sys
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PIPELINE = RAIZ / "mda_pipeline"
sys.path.insert(0, str(PIPELINE))
sys.path.insert(0, str(RAIZ / "evaluacion" / "herramientas"))

from oe3_reproceso import CASOS, MODELOS, REPETICIONES, _cobertura, _estado, _f1, _leer, aceptacion_de_los_logs  # noqa: E402

JUICIOS = PIPELINE / "benchmarks" / "resultados" / "juicios" / "oe3-v3--principal.json"
DESTINO = RAIZ / "evaluacion" / "oe3"
AGENTES = ("CIM", "PIM", "CODE")
MARGEN = 0.02
VALIDEZ_MIN = 0.90
SEMILLA = 20261110
REMUESTREOS = 10_000


def _f1_solo_rf(juicio: dict) -> float | None:
    v = juicio.get("juicio") or {}
    cob = _cobertura(v.get("cobertura") or [], "RF")
    decididos = [_estado(x) for x in v.get("fidelidad") or []]
    decididos = [e for e in decididos if e in ("trazado", "inventado", "contradice")]
    fid = (sum(e == "trazado" for e in decididos) / len(decididos)) if decididos else None
    return _f1(cob, fid)


def exactitudes() -> dict[str, dict[tuple, float]]:
    """(agente o 'CIM_RF') -> {(modelo, caso, rep): exactitud} para los ensayos válidos."""
    salida: dict[str, dict[tuple, float]] = defaultdict(dict)
    for j in _leer(JUICIOS):
        if j["modelo"] == "ancla" or j["agente"] not in ("CIM", "PIM"):
            continue
        clave = (j["modelo"], j["caso"], j["repeticion"])
        f1 = (j.get("puntaje") or {}).get("f1")
        if f1 is not None:
            salida[j["agente"]][clave] = f1
        if j["agente"] == "CIM":
            rf = _f1_solo_rf(j)
            if rf is not None:
                salida["CIM_RF"][clave] = rf
    acept, anclas = aceptacion_de_los_logs()
    for (_, modelo, caso, rep), valor in acept.items():
        ancla = anclas.get(caso)
        if ancla:
            salida["CODE"][(modelo, caso, rep)] = min(1.0, valor / ancla)
    return salida


def ensayos_atlas() -> dict[tuple, dict]:
    from services import ensayos_repository

    return {(e["agente"], e["modelo"], e["caso"], e["repeticion"]): e
            for e in ensayos_repository.listar("oe3-v3", sin_artefacto=True)}


def _media_por_caso(valores: dict[tuple, float], modelo: str) -> dict[str, float]:
    por_caso: dict[str, list[float]] = defaultdict(list)
    for (m, caso, _), v in valores.items():
        if m == modelo:
            por_caso[caso].append(v)
    return {c: statistics.fmean(v) for c, v in por_caso.items()}


def _ic_bootstrap(por_caso: dict[str, float], rng: random.Random) -> list[float] | None:
    casos = list(por_caso)
    if len(casos) < 2:
        return None
    medias = sorted(statistics.fmean(por_caso[rng.choice(casos)] for _ in casos) for _ in range(REMUESTREOS))
    return [round(medias[int(0.025 * REMUESTREOS)], 4), round(medias[int(0.975 * REMUESTREOS) - 1], 4)]


def _diferencia(a: dict[str, float], b: dict[str, float], rng: random.Random) -> dict:
    comunes = sorted(set(a) & set(b))
    dif = {c: a[c] - b[c] for c in comunes}
    media = statistics.fmean(dif.values()) if dif else None
    return {"casos_comunes": len(comunes), "diferencia": None if media is None else round(media, 4),
            "ic95": _ic_bootstrap(dif, rng)}


def analizar(agente: str, valores: dict[tuple, float], atlas: dict[tuple, dict], rng: random.Random) -> dict:
    base = "CIM" if agente == "CIM_RF" else agente
    filas = {}
    for modelo in MODELOS:
        claves = [(base, modelo, c, r) for c in CASOS for r in REPETICIONES]
        ensayos = [atlas[k] for k in claves if k in atlas]
        validos = [e for e in ensayos if e.get("estado") == "valido"]
        costo_total = sum(e.get("costo_usd") or 0 for e in ensayos)
        por_caso = _media_por_caso(valores, modelo)
        exact = [v for (m, _, _), v in valores.items() if m == modelo]
        segundos = [e["segundos"] for e in validos if e.get("segundos") is not None]
        filas[modelo] = {
            "ensayos": len(ensayos), "validos": len(validos),
            "validez": round(len(validos) / len(ensayos), 4) if ensayos else None,
            "exactitud": round(statistics.fmean(exact), 4) if exact else None,
            "exactitud_ic95": _ic_bootstrap(por_caso, rng),
            "exactitud_min_caso": round(min(por_caso.values()), 4) if por_caso else None,
            "costo_por_valido_usd": round(costo_total / len(validos), 5) if validos else None,
            "latencia_mediana_s": round(statistics.median(segundos), 1) if segundos else None,
            "_por_caso": por_caso,
        }
    costos = [f["costo_por_valido_usd"] for f in filas.values() if f["costo_por_valido_usd"]]
    barato = min(costos) if costos else None
    for f in filas.values():
        c = f["costo_por_valido_usd"]
        f["multiplo_del_mas_barato"] = round(c / barato, 2) if c and barato else None

    validos = [m for m, f in filas.items() if (f["validez"] or 0) >= VALIDEZ_MIN and f["exactitud"] is not None]
    mejor = max(validos, key=lambda m: filas[m]["exactitud"]) if validos else None
    comparaciones = {}
    empatados = [mejor] if mejor else []
    for m in validos:
        if m == mejor:
            continue
        d = _diferencia(filas[mejor]["_por_caso"], filas[m]["_por_caso"], rng)
        ic = d["ic95"]
        no_concluyente = (ic is not None and ic[0] <= 0 <= ic[1]) or abs(d["diferencia"] or 0) < MARGEN
        d["empate"] = no_concluyente
        comparaciones[f"{mejor} - {m}"] = d
        if no_concluyente:
            empatados.append(m)
    elegido = (min(empatados, key=lambda m: (filas[m]["costo_por_valido_usd"] or 1e9,
                                              filas[m]["latencia_mediana_s"] or 1e9))
               if empatados else None)
    for f in filas.values():
        f.pop("_por_caso")
    return {"filas": filas, "viables_por_validez": validos, "mayor_exactitud": mejor,
            "empatados_con_el_mejor": empatados, "elegido_sin_tope_de_costo": elegido,
            "comparaciones": comparaciones}


def _md(resultado: dict) -> str:
    lineas = ["# OE3 con la regla de la reunión 04 (análisis posterior, sin tope de costo aún)", ""]
    for agente, r in resultado.items():
        lineas += [f"## {agente}", "",
                   "| Modelo | Válidos | Exactitud | IC95 | Mín. caso | USD/válido | × más barato | Latencia (s) |",
                   "|---|---|---|---|---|---|---|---|"]
        for m, f in r["filas"].items():
            lineas.append(f"| {m} | {f['validos']}/{f['ensayos']} | {f['exactitud']} | {f['exactitud_ic95']} | "
                          f"{f['exactitud_min_caso']} | {f['costo_por_valido_usd']} | {f['multiplo_del_mas_barato']} | "
                          f"{f['latencia_mediana_s']} |")
        lineas += ["", f"Mayor exactitud: **{r['mayor_exactitud']}**. Empatados con él: {r['empatados_con_el_mejor']}. "
                       f"Elegido sin tope: **{r['elegido_sin_tope_de_costo']}**.", ""]
        for k, d in r["comparaciones"].items():
            lineas.append(f"- {k}: diferencia {d['diferencia']}, IC95 {d['ic95']}, empate={d['empate']}")
        lineas.append("")
    return "\n".join(lineas)


def main() -> int:
    rng = random.Random(SEMILLA)
    valores = exactitudes()
    atlas = ensayos_atlas()
    resultado = {a: analizar(a, valores[a], atlas, rng) for a in ("CIM", "CIM_RF", "PIM", "CODE")}
    DESTINO.mkdir(parents=True, exist_ok=True)
    (DESTINO / "regla_r4.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    (DESTINO / "regla_r4.md").write_text(_md(resultado), encoding="utf-8")
    print(_md(resultado))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
