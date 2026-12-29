"""Congela los criterios de aceptacion de un caso: fecha y SHA-256."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from services.aceptacion_congelada import DIRECTORIO, EstadoCriterios, congelar, leer, ruta_de  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("caso", nargs="?", help="Nombre del caso (su carpeta en corpus/casos/) o la ruta de un aceptacion.json fuera del corpus.")
    parser.add_argument("--todos", action="store_true", help="Congela todos los borradores.")
    args = parser.parse_args(argv)
    if args.todos:
        rutas = [r for r in sorted(DIRECTORIO.glob("*/aceptacion.json")) if leer(r).estado is EstadoCriterios.BORRADOR]
    elif args.caso:
        # Un caso fuera del corpus (el del OE4) se congela con la ruta de su hoja.
        rutas = [Path(args.caso)] if args.caso.endswith(".json") else [ruta_de(args.caso)]
    else:
        parser.error("indica un caso o --todos")
    for ruta in rutas:
        congelado = congelar(ruta)
        print(
            f"{congelado.caso} v{congelado.version}: {len(congelado.criterios)} criterios\n"
            f"  texto_sha256  {congelado.texto_sha256}\n"
            f"  sha256        {congelado.sha256}\n"
            f"  congelado_el  {congelado.congelado_el}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
