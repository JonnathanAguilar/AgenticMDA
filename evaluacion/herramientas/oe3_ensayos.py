"""Los 432 ensayos de la seleccion de modelos (Cap. 6), guardados como archivos.

Durante el experimento cada ensayo se guardo en MongoDB. Este modulo los lee desde
`evaluacion/oe3/ensayos/<experimento>/<agente>/<modelo>/<caso>-<repeticion>.json`, para que los
analisis se puedan repetir sin esa base.

    python evaluacion/herramientas/oe3_ensayos.py             cuenta los ensayos y revisa su huella
    python evaluacion/herramientas/oe3_ensayos.py exportar    los copia desde MongoDB (solo lectura)

`exportar` necesita la conexion configurada en `mda_pipeline/.env`. No escribe en la base.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[2]
CARPETA = RAIZ / "evaluacion" / "oe3" / "ensayos"
INDICE = CARPETA / "indice.json"
EXPERIMENTOS = ("oe3-v3", "oe3-aux")


def _ruta(ensayo: dict[str, Any]) -> Path:
    return (Path(ensayo["experimento"]) / ensayo["agente"] / ensayo["modelo"]
            / f"{ensayo['caso']}-{ensayo['repeticion']}.json")


def _huella(ruta: Path) -> str:
    """SHA-256 del texto con saltos de linea LF, igual en Windows y en Linux."""
    return hashlib.sha256(ruta.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def listar(experimento: str, sin_artefacto: bool = True) -> list[dict[str, Any]]:
    """Ensayos de un experimento, con la misma forma que `services.ensayos_repository.listar`."""
    rutas = [r for r in json.loads(INDICE.read_text(encoding="utf-8")) if r.startswith(f"{experimento}/")]
    ensayos = [json.loads((CARPETA / r).read_text(encoding="utf-8")) for r in rutas]
    if sin_artefacto:
        for ensayo in ensayos:
            ensayo.pop("artefacto", None)
    return ensayos


def exportar() -> int:
    pipeline = RAIZ / "mda_pipeline"
    sys.path.insert(0, str(pipeline))
    os.chdir(pipeline)
    from services import ensayos_repository

    indice = {}
    for experimento in EXPERIMENTOS:
        for ensayo in ensayos_repository.listar(experimento, sin_artefacto=False):
            relativa = _ruta(ensayo)
            destino = CARPETA / relativa
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(json.dumps(ensayo, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
            indice[relativa.as_posix()] = _huella(destino)
    # El indice conserva el orden de la base: los intervalos por remuestreo dependen de el.
    INDICE.write_text(json.dumps(indice, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(indice)} ensayos en {CARPETA}")
    return 0


def revisar() -> int:
    indice = json.loads(INDICE.read_text(encoding="utf-8"))
    distintos = [r for r, h in indice.items() if not (CARPETA / r).is_file() or _huella(CARPETA / r) != h]
    por_agente = Counter(tuple(r.split("/")[:2]) for r in indice)
    for (experimento, agente), n in por_agente.items():
        print(f"{experimento:<8} {agente:<11} {n}")
    print(f"{len(indice) - len(distintos)} de {len(indice)} ensayos con la huella registrada")
    for ruta in distintos:
        print("  distinto o ausente:", ruta)
    return 1 if distintos else 0


if __name__ == "__main__":
    raise SystemExit(exportar() if sys.argv[1:] == ["exportar"] else revisar())
