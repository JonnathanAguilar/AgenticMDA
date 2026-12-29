"""Exporta de Atlas todas las versiones de los prompts a un archivo de respaldo (ADR-026)."""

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
    parser.add_argument("--salida", type=Path, default=RESPALDO)
    args = parser.parse_args(argv)

    setup_logging()
    respaldo = prompts_repository.exportar()
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text(
        json.dumps(respaldo, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8"
    )
    for documento in respaldo["prompts"]:
        total = sum(1 for v in respaldo["versiones"] if v["agente"] == documento["agente"])
        print(f"  {documento['agente']:<12} activa v{documento['version_activa']} ({total} versiones)")
    print(f"Respaldo: {args.salida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
