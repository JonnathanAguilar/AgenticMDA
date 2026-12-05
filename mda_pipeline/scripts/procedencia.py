"""De donde sale el codigo generado: plantilla, OCL o LLM (reunion 03). Sin LLM."""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
RESULTADOS = RAIZ / "benchmarks" / "resultados"
GRUPOS = ("estructura", "plantilla", "ocl", "llm")


def _lineas(texto: str) -> int:
    """Lineas con contenido: sin vacias ni comentarios de una linea."""
    return sum(1 for l in texto.splitlines() if l.strip() and not l.strip().startswith("#"))


def _cuerpo(archivos: list[dict[str, Any]], nombre: str) -> tuple[str, str] | None:
    """(ruta, codigo) de `def nombre` en los archivos de servicio o de casos de uso."""
    for archivo in archivos:
        contenido = archivo.get("contenido") or ""
        if not archivo["ruta"].endswith(".py") or f"def {nombre}(" not in contenido:
            continue
        try:
            arbol = ast.parse(contenido)
        except SyntaxError:
            continue
        for nodo in ast.walk(arbol):
            if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)) and nodo.name == nombre:
                return archivo["ruta"], ast.get_source_segment(contenido, nodo) or ""
    return None


def procedencia(code: dict[str, Any]) -> dict[str, Any]:
    """Lineas y cuerpos por origen de un artefacto CODE."""
    archivos = code.get("archivos", [])
    frontend = [a for a in archivos if a["ruta"].startswith("frontend/")]
    backend = [a for a in archivos if not a["ruta"].startswith("frontend/")]
    lineas = dict.fromkeys(GRUPOS, 0)
    cuerpos = dict.fromkeys(("plantilla", "ocl", "llm"), 0)
    sin_codigo = []
    for decision in code.get("cuerpos", []):
        origen = str(decision.get("origen", "")).split(".")[-1].lower()
        encontrado = _cuerpo(backend, decision["nombre"])
        cuerpos[origen] = cuerpos.get(origen, 0) + 1
        if encontrado is None:
            sin_codigo.append(decision["operacion"])
            continue
        lineas[origen] += _lineas(encontrado[1])
    total_backend = sum(_lineas(a.get("contenido") or "") for a in backend)
    lineas["estructura"] = total_backend - sum(lineas[g] for g in ("plantilla", "ocl", "llm"))
    return {
        "lineas_backend": total_backend,
        "lineas": lineas,
        "proporcion": {g: round(n / total_backend, 4) if total_backend else None for g, n in lineas.items()},
        "cuerpos": cuerpos,
        "archivos": {
            "backend": len(backend),
            "por_origen": {o: sum(1 for a in backend if str(a.get("origen")).split(".")[-1].lower() == o)
                           for o in ("plantilla", "mixto", "llm")},
        },
        "frontend": {"archivos": len(frontend), "lineas": sum(_lineas(a.get("contenido") or "") for a in frontend)},
        "cuerpos_sin_codigo": sin_codigo,
    }


def _tabla(filas: dict[str, dict[str, Any]]) -> str:
    cabecera = "| Ejecucion | Lineas backend | Estructura | Cuerpos plantilla | Cuerpos OCL | Cuerpos LLM | Operaciones (pl/ocl/llm) |"
    lineas = [cabecera, "|---|---:|---:|---:|---:|---:|---|"]
    for nombre, p in filas.items():
        pr, c = p["proporcion"], p["cuerpos"]
        lineas.append(
            f"| {nombre} | {p['lineas_backend']} | {pr['estructura']:.1%} | {pr['plantilla']:.1%} | {pr['ocl']:.1%} | "
            f"{pr['llm']:.1%} | {c['plantilla']}/{c['ocl']}/{c['llm']} |"
        )
    return "\n".join(lineas)


def main() -> int:
    parser = argparse.ArgumentParser(description="Procedencia del codigo generado (plantilla, OCL o LLM).")
    origen = parser.add_mutually_exclusive_group(required=True)
    origen.add_argument("--runs", nargs="+", help="Ejecuciones guardadas en Atlas.")
    origen.add_argument("--archivo", help="Un artefacto CODE en JSON.")
    parser.add_argument("--nombre", default=None, help="Nombre del informe (benchmarks/resultados/procedencia-<nombre>.json).")
    args = parser.parse_args()

    filas: dict[str, dict[str, Any]] = {}
    if args.archivo:
        filas[args.nombre or Path(args.archivo).stem] = procedencia(json.loads(Path(args.archivo).read_text(encoding="utf-8")))
    else:
        from schemas.state import LayerName
        from services import state_repository

        for run_id in args.runs:
            code = state_repository.get_artifact(run_id, LayerName.CODE)
            if not code:
                print(f"{run_id}: sin artefacto CODE", file=sys.stderr)
                continue
            filas[run_id] = procedencia(code)
    if not filas:
        return 1
    print(_tabla(filas))
    if args.nombre:
        RESULTADOS.mkdir(parents=True, exist_ok=True)
        destino = RESULTADOS / f"procedencia-{args.nombre}.json"
        destino.write_text(json.dumps(filas, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n-> {destino.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
