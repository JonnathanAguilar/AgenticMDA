"""Restaura en Atlas los prompts desde un archivo de respaldo (ADR-026)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from config.logging_config import setup_logging  # noqa: E402
from services import prompts_repository  # noqa: E402

RESPALDO = RAIZ / "prompts" / "respaldo.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("archivo", type=Path, nargs="?", default=RESPALDO)
    parser.add_argument("--reemplazar", action="store_true", help="Borra antes los prompts de Atlas.")
    parser.add_argument("--si", action="store_true", help="Escribe en Atlas.")
    args = parser.parse_args(argv)

    setup_logging()
    respaldo = json.loads(args.archivo.read_text(encoding="utf-8"))
    print(f"Respaldo del {respaldo.get('exportado', '?')}:")
    for documento in respaldo.get("prompts", []):
        print(f"  {documento['agente']:<12} activa v{documento['version_activa']}")
    if not args.si:
        print("\nEjecucion en seco: anade --si para escribir en Atlas.")
        return 0

    prompts_repository.ensure_indexes()
    try:
        restaurados = prompts_repository.restaurar(respaldo, reemplazar=args.reemplazar)
    except prompts_repository.RespaldoInvalido as exc:
        parser.error(str(exc))
    print(f"\nRestaurados: {', '.join(restaurados)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
