"""Vuelve a pasar por el Micro-QA los modelos guardados de un lote (Seccion 5.7).

Responde si las reglas de esta version del pipeline habrian aceptado el PIM y el CODE que se
guardaron en su dia. No llama a modelos ni usa la base de datos.

    python evaluacion/herramientas/revalidar_micro_qa.py R3e
    python evaluacion/herramientas/revalidar_micro_qa.py R3e medio farmacia
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "mda_pipeline"))
CAPAS = ("cim", "pim", "psm", "code")


def _leer(carpeta: Path) -> dict[str, Any]:
    return {c: json.loads((carpeta / f"{c}.json").read_text(encoding="utf-8"))
            for c in CAPAS if (carpeta / f"{c}.json").is_file()}


def _validar(modelo: Any, artefacto: dict[str, Any], contexto: dict[str, Any]) -> list[str]:
    from pydantic import ValidationError

    try:
        modelo.model_validate(artefacto, context=contexto)
    except ValidationError as error:
        return [str(e["msg"]) for e in error.errors()]
    return []


def main(argumentos: list[str]) -> int:
    if not argumentos:
        print(__doc__)
        return 2
    from schemas.layers.code import CodeArtifact, contexto_code
    from schemas.layers.pim import PIMArtifact, contexto_pim

    lote, casos = argumentos[0], set(argumentos[1:])
    carpetas = [d for d in sorted((RAIZ / "evaluacion" / "regresion" / lote).glob("*/c*"))
                if d.is_dir() and (not casos or d.parent.name in casos)]
    if not carpetas:
        print(f"No hay corridas de {lote}.")
        return 2
    for carpeta in carpetas:
        a = _leer(carpeta)
        print(f"{carpeta.parent.name} {carpeta.name}")
        resultados = {}
        if "pim" in a:
            resultados["PIM"] = _validar(PIMArtifact, a["pim"], contexto_pim(a["cim"]))
        if "code" in a:
            resultados["CODE"] = _validar(CodeArtifact, a["code"], contexto_code(a["psm"], a["pim"]))
        if not resultados:
            print("  sin PIM: la corrida agoto sus intentos en una capa anterior")
        for capa, mensajes in resultados.items():
            print(f"  {capa:<5} {'rechazado' if mensajes else 'aceptado'}")
            for mensaje in mensajes:
                print(f"        {mensaje}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
