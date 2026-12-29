"""Índice de mantenibilidad de los proyectos medidos: por archivo y ponderado por líneas (7.4.3).

Mismos archivos que medir.py (todos los .py salvo los de `tests`). Las aplicaciones del sistema se
leen de su CODE.json, y las de Codex y OpenCode, de su carpeta `proyecto`. Sin llamadas a modelos.

Uso, desde la raíz del repositorio y con radon instalado:
    python evaluacion/oe4/mantenibilidad_ponderada.py
"""
import json
import statistics as st
from collections import defaultdict
from pathlib import Path, PurePosixPath

from radon.metrics import mi_visit
from radon.raw import analyze

AQUI = Path(__file__).resolve().parent
CONSOLIDADO = next(p for p in (AQUI / "oe4_consolidado.json",
                               AQUI.parents[1] / "mda_manuscript/figuras_src/Cap_07/oe4_consolidado.json") if p.exists())


def archivos(enfoque: str, caso: str, corrida: str) -> dict[str, str]:
    """Ruta y contenido de los .py de una aplicación."""
    base = AQUI / "resultados" / caso
    if enfoque == "pipeline":
        code = json.loads((base / f"pipeline-{corrida}" / f"medir-{corrida}" / "CODE.json").read_text(encoding="utf-8"))
        todos = {a["ruta"]: a.get("contenido") or "" for a in code["archivos"]}
    else:
        raiz = base / corrida / "proyecto"
        todos = {p.relative_to(raiz).as_posix(): p.read_text(encoding="utf-8", errors="replace")
                 for p in raiz.rglob("*.py")}
    return {r: t.lstrip("\ufeff") for r, t in todos.items()
            if r.endswith(".py") and "tests" not in PurePosixPath(r).parts}


grupos = defaultdict(list)
for f in json.loads(CONSOLIDADO.read_text(encoding="utf-8"))["filas"]:
    datos = [(r, analyze(t).sloc, mi_visit(t, multi=True))
             for r, t in archivos(f["enfoque"], f["caso"], f["corrida"]).items()]
    casos_uso = [mi for r, _, mi in datos if "use_cases/" in r and not r.endswith("__init__.py")]
    grupos[f["enfoque"]].append({
        "por_archivo": st.mean(mi for *_, mi in datos),
        "ponderado": sum(s * mi for _, s, mi in datos) / sum(s for _, s, _ in datos),
        "archivos": len(datos),
        "con_valor_maximo": sum(mi >= 99.9 for *_, mi in datos),
        **({"casos_de_uso": st.mean(casos_uso)} if casos_uso else {}),
    })
for enfoque, filas in grupos.items():
    print(enfoque, {k: round(st.mean(x[k] for x in filas), 1) for k in filas[0]})
