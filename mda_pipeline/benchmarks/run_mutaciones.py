"""Mide la tasa de deteccion del Micro-QA con pruebas de mutacion (OE1).

Uso:
    python benchmarks/run_mutaciones.py                 # referencias de tests/fixtures
    python benchmarks/run_mutaciones.py --referencias benchmarks/referencias/facturacion_tienda/v1

No invoca a ningun modelo ni necesita red: es determinista. Escribe el detalle en
`benchmarks/resultados/mutaciones_<origen>.json`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from benchmarks.mutaciones import a_json, evaluar, referencias_de_prueba, resumir  # noqa: E402

RESULTADOS = RAIZ / "benchmarks" / "resultados"


def _cargar(directorio: Path) -> dict:
    """Referencias congeladas de un caso: cim, pim, psm y code en JSON."""
    return {
        capa: json.loads((directorio / f"{capa}.json").read_text(encoding="utf-8"))
        for capa in ("cim", "pim", "psm", "code")
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Pruebas de mutacion del contrato.")
    parser.add_argument("--referencias", type=Path, default=None)
    args = parser.parse_args()

    if args.referencias:
        refs = _cargar(args.referencias)
        origen = "_".join(args.referencias.parts[-2:])
    else:
        refs = referencias_de_prueba()
        origen = "fixtures"

    resultados = evaluar(refs)
    resumen = resumir(resultados)

    print(f"Referencias: {origen}\n")
    print(f"{'Capa':<6}{'Clase':<13}{'Detectadas':>12}")
    for celda in resumen["por_capa_y_clase"]:
        print(
            f"{celda['capa']:<6}{celda['clase']:<13}"
            f"{celda['detectadas']:>5}/{celda['mutaciones']:<3} ({celda['tasa']:.0%})"
        )
    esperadas = resumen["esperadas"]
    print(
        f"\nDetectables por un contrato estructural: {esperadas['detectadas']}/"
        f"{esperadas['mutaciones']} ({esperadas['tasa']:.0%})"
    )
    print(
        f"Semanticas (limite declarado): {resumen['semanticas']['detectadas']}/"
        f"{resumen['semanticas']['mutaciones']} detectadas"
    )
    if resumen["no_aplicables"]:
        print(f"No aplicables a estas referencias: {resumen['no_aplicables']}")
    if resumen["falsos_negativos"]:
        print(f"HUECOS DEL CONTRATO: {resumen['falsos_negativos']}")

    RESULTADOS.mkdir(parents=True, exist_ok=True)
    destino = RESULTADOS / f"mutaciones_{origen}.json"
    destino.write_text(a_json(resultados), encoding="utf-8")
    print(f"\nDetalle: {destino.relative_to(RAIZ)}")
    return 1 if resumen["falsos_negativos"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
