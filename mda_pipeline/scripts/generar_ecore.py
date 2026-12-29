"""Escribe los metamodelos Ecore de CIM, PIM y PSM derivados de los esquemas (A1)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from services.mda.ecore import escribir_ecore  # noqa: E402

DESTINO = RAIZ / "metamodelos"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--salida", type=Path, default=DESTINO, help="Directorio de destino.")
    args = parser.parse_args(argv)
    for ruta in escribir_ecore(args.salida):
        print(ruta)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
