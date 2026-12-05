"""Consolida la medición oficial del OE4 (12 aplicaciones) en una tabla por corrida y un resumen."""
from __future__ import annotations

import json
import re
import statistics as st
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
OE4 = RAIZ / "evaluacion" / "oe4" / "resultados"
sys.path.insert(0, str(RAIZ / "mda_pipeline"))
from benchmarks.modelos import costo_o_nada  # noqa: E402

PIPELINE = {
    "tienda_rural": ["b61824", "01f702", "d93496"],
    "ferreteria": ["07c384", "353320", "f7b065"],
}
# 640c40 no arranco por un defecto de plantilla y se repitio como 0febf8 (Cap. 7).
REEMPLAZADAS: dict = {}
MODELO_DOCKER = "deepseek-flash"

# Incumplimientos atribuidos al plan: valores esperados bajo otro nombre o paso equivocado.
ERRORES_DEL_PLAN = {
    ("tienda_rural", "codex-1"): {"CA-18": "refund_total en lugar de amount", "CA-20": "refund_total en lugar de amount"},
    ("ferreteria", "codex-1"): {c: "vat_amount/discount_amount en lugar de vat/discount" for c in
                                ("CA-06", "CA-07", "CA-08", "CA-09", "CA-11", "CA-13")}
    | {"CA-18": "date/supplier/unit_cost en lugar de received_at/supplier_name/unit_price"},
    ("ferreteria", "codex-2"): {"CA-17": "purchase_total en lugar de purchases_total",
                                "CA-18": "supplier en lugar de supplier_name"},
    ("ferreteria", "codex-3"): {"CA-18": "date/supplier/unit_cost en lugar de received_at/supplier_name/unit_price",
                                "CA-21": "expenses_total en lugar de expenses"},
    ("tienda_rural", "opencode-2"): {"CA-11": "compara el número de la primera venta con el de la segunda ($p3)"},
}


def _fecha(texto: str) -> datetime:
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


def _estaticas_sin_bom(carpeta: Path) -> dict:
    """Las métricas de Radon de medir.py, leyendo con utf-8-sig."""
    sys.path.insert(0, str(RAIZ / "evaluacion" / "oe4"))
    import medir

    original = Path.read_text

    def leer(self: Path, *a, **k):  # noqa: ANN001
        k["encoding"] = "utf-8-sig"
        return original(self, *a, **k)

    Path.read_text = leer  # type: ignore[method-assign]
    try:
        return medir.estaticas(carpeta)
    finally:
        Path.read_text = original  # type: ignore[method-assign]


def _medicion(ruta: Path) -> dict:
    m = json.loads((ruta / "medicion.json").read_text(encoding="utf-8"))
    conteo = m.get("conteo") or {}
    cumple = conteo.get("cumple", 0)
    n = sum(conteo.values()) if conteo else None
    est = m.get("estaticas") or {}
    recalculada = False
    if est.get("mi_media") is None and (ruta / "proyecto").exists():
        est, recalculada = _estaticas_sin_bom(ruta / "proyecto"), True
    return {
        "arranca": bool(m.get("arranca")),
        "errores_5xx": len(m.get("errores_5xx") or []),
        "cumple": cumple,
        "criterios": n,
        "no_verificable": conteo.get("no_verificable", 0),
        "aceptacion": m.get("aceptacion"),
        "mi_media": est.get("mi_media"),
        "cc_media": est.get("cc_media"),
        "sloc": est.get("sloc"),
        "archivos_py": est.get("archivos_py"),
        "costo_plan_medicion": (m.get("plan") or {}).get("costo_usd"),
        "estaticas_recalculadas_sin_bom": recalculada,
    }


def _pipeline(caso: str, rid: str) -> dict:
    run = json.loads((OE4 / caso / f"pipeline-{rid}" / f"medir-{rid}" / "run.json").read_text(encoding="utf-8"))
    momento = _fecha(run["created_at"])
    modelos = run["metadata"].get("modelos_por_capa") or {}
    costo = 0.0
    for capa, tokens in run["metrics"]["token_usage"].items():
        modelo = modelos.get(capa, MODELO_DOCKER)
        c = costo_o_nada(modelo, tokens, momento=momento)
        costo += c or 0.0
    computo = sum(run["metrics"].get("timings", {}).values())
    humano = sum(r.get("segundos") or 0 for r in run.get("revisiones", []))
    dudas = 0
    for m in (run.get("conversaciones") or {}).get("REQUISITOS", []):
        if m.get("rol") == "usuario":
            dudas += len(set(re.findall(r"\bPA-\d+", m.get("texto", ""))))
    requisitos = OE4 / caso / f"pipeline-{rid}" / f"medir-{rid}" / "REQUISITOS.json"
    if not dudas and requisitos.is_file():
        # Las corridas exportadas desde la API no traen la conversacion: las dudas son las preguntas de la lista.
        lista = json.loads(requisitos.read_text(encoding="utf-8"))
        dudas = len(lista.get("artefacto", lista).get("preguntas", []))
    fila = {"enfoque": "pipeline", "caso": caso, "corrida": rid, "costo_usd": round(costo, 4),
            "computo_s": round(computo, 1), "revision_humana_s": round(humano, 1), "dudas": dudas,
            "seguimientos": None}
    fila.update(_medicion(OE4 / caso / f"pipeline-medir-{rid}"))
    return fila


def _codex(caso: str, n: int, enfoque: str = "codex") -> dict:
    """Una corrida de generación directa: Codex (codex_directo.py) u OpenCode (opencode_directo.py)."""
    carpeta = OE4 / caso / f"{enfoque}-{n}"
    c = json.loads((carpeta / "corrida.json").read_text(encoding="utf-8"))
    uso = c["uso_total"]
    tokens = {"input": uso.get("input_tokens", 0), "cache_read": uso.get("cached_input_tokens", 0),
              "output": uso.get("output_tokens", 0)}
    costo = costo_o_nada(c["modelo"], tokens, momento=_fecha(c["inicio_utc"])) or 0.0
    fila = {"enfoque": enfoque, "caso": caso, "corrida": f"{enfoque}-{n}", "costo_usd": round(costo, 4),
            "computo_s": c["segundos_totales"], "revision_humana_s": 0.0, "dudas": 0,
            "seguimientos": c.get("seguimientos")}
    fila.update(_medicion(carpeta))
    return fila


def _resumen(valores: list[float | None]) -> dict:
    v = [x for x in valores if x is not None]
    if not v:
        return {}
    return {"n": len(v), "media": round(st.mean(v), 4), "de": round(st.stdev(v), 4) if len(v) > 1 else 0.0,
            "min": min(v), "mediana": round(st.median(v), 4), "max": max(v)}


def main() -> None:
    filas = [_pipeline(c, r) for c, rs in PIPELINE.items() for r in rs]
    filas += [_codex(c, n) for c in PIPELINE for n in (1, 2, 3)]
    # Segunda línea base (28-nov): OpenCode con deepseek-flash, el modelo principal del pipeline,
    # con el mismo prompt, seguimientos y medición que Codex, en carpetas aisladas fuera del repositorio.
    filas += [_codex(c, n, "opencode") for c in PIPELINE for n in (1, 2, 3)]
    for f in filas:
        f["libre_de_errores"] = 1.0 if f["arranca"] and f["errores_5xx"] == 0 else 0.0
        f["cobertura"] = round(f["cumple"] / f["criterios"], 4) if f["arranca"] and f["criterios"] else 0.0
        plan = ERRORES_DEL_PLAN.get((f["caso"], f["corrida"]), {})
        f["errores_del_plan"] = plan
        f["cobertura_revisada"] = (round((f["cumple"] + len(plan)) / f["criterios"], 4)
                                   if f["arranca"] and f["criterios"] else 0.0)
    metricas = ["libre_de_errores", "cobertura", "cobertura_revisada", "mi_media", "cc_media", "sloc", "costo_usd", "computo_s",
                "revision_humana_s", "dudas"]
    resumen: dict = {}
    for enfoque in ("pipeline", "codex", "opencode"):
        for caso in [*PIPELINE, "todos"]:
            sel = [f for f in filas if f["enfoque"] == enfoque and (caso == "todos" or f["caso"] == caso)]
            resumen[f"{enfoque}/{caso}"] = {m: _resumen([f[m] for f in sel]) for m in metricas}
    reemplazadas = []
    for (caso, rid), motivo in REEMPLAZADAS.items():
        f = _pipeline(caso, rid)
        f["motivo_reemplazo"] = motivo
        reemplazadas.append(f)
    aqui = Path(__file__).parent
    (aqui / "oe4_consolidado.json").write_text(json.dumps({"filas": filas, "resumen": resumen,
                                                           "reemplazadas": reemplazadas},
                                                          ensure_ascii=False, indent=2), encoding="utf-8")
    lineas = ["| Enfoque | Caso | Corrida | Arranca | 5xx | Cobertura | Revisada | IM | CC | SLOC | USD | Cómputo (s) | Revisión (s) | Dudas | Seguim. |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for f in filas:
        lineas.append(f"| {f['enfoque']} | {f['caso']} | {f['corrida']} | {'sí' if f['arranca'] else 'no'} | "
                      f"{f['errores_5xx']} | {f['cumple']}/{f['criterios']} = {f['cobertura']:.2f} | {f['cobertura_revisada']:.2f} | {f['mi_media']} | "
                      f"{f['cc_media']} | {f['sloc']} | {f['costo_usd']:.3f} | {f['computo_s']} | {f['revision_humana_s']} | "
                      f"{f['dudas']} | {f['seguimientos'] if f['seguimientos'] is not None else '-'} |")
    lineas += ["", "| Grupo | Métrica | n | Media | DE | Mín | Mediana | Máx |", "|---|---|---|---|---|---|---|---|"]
    for grupo, ms in resumen.items():
        for m, r in ms.items():
            if r:
                lineas.append(f"| {grupo} | {m} | {r['n']} | {r['media']} | {r['de']} | {r['min']} | {r['mediana']} | {r['max']} |")
    (aqui / "oe4_consolidado.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("\n".join(lineas[:14]))


if __name__ == "__main__":
    main()
