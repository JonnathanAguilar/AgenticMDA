"""Carga en MongoDB Atlas los casos de `corpus/casos/*/texto.md` que falten."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.logging_config import setup_logging  # noqa: E402
from services import corpus_repository  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--actualizar", action="store_true", help="Version nueva para los casos cuyo texto cambio."
    )
    args = parser.parse_args(argv)
    setup_logging()
    corpus_repository.ensure_indexes()
    insertados, actualizados = corpus_repository.sembrar(actualizar=args.actualizar)

    print(f"Insertados: {insertados or 'ninguno (ya estaban todos)'}")
    if args.actualizar:
        print(f"Con version nueva: {actualizados or 'ninguno (los textos coinciden)'}")
    for caso in corpus_repository.listar():
        vigente = corpus_repository.obtener(caso["nombre"])
        print(
            f"  {caso['nombre']:<26} v{vigente['version']:<3} "
            f"{vigente['hash'][:12]}  {caso['titulo']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
