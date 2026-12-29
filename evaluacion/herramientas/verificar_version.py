"""Comprueba que una version del codigo es la que produjo una corrida.

Vuelve a generar, sin modelos ni base de datos, los archivos que no escribe el LLM a partir del
PSM guardado y los compara con el codigo guardado. La version se obtiene de su etiqueta:

    git worktree add ../version evaluacion-final
    python evaluacion/herramientas/verificar_version.py ../version/mda_pipeline \
        evaluacion/oe4/resultados/*/pipeline-*/medir-*

Devuelve 0 si todas las corridas coinciden.
"""

from __future__ import annotations

import json
import os
import sys
from glob import glob
from pathlib import Path


def leer(carpeta: Path, nombre: str) -> dict | None:
    """El artefacto de una capa: MAYUSCULAS.json en el OE4 y minusculas.json en regresion."""
    for candidato in (carpeta / f"{nombre.upper()}.json", carpeta / f"{nombre}.json"):
        if candidato.exists():
            return json.loads(candidato.read_text(encoding="utf-8"))
    return None


def normal(texto: str) -> str:
    return texto.replace("\r\n", "\n").strip()


def main(argumentos: list[str]) -> int:
    if len(argumentos) < 2:
        print(__doc__)
        return 2
    version = Path(argumentos[0]).resolve()
    corridas = [Path(p).resolve() for patron in argumentos[1:] for p in sorted(glob(patron))]
    sys.path.insert(0, str(version))
    os.chdir(version)
    from services import m2t_service as m2t
    from services.transformaciones.cuerpos import derivar_cuerpos

    distintas = 0
    for corrida in corridas:
        nombre = "/".join(corrida.parts[-3:])
        psm, codigo = leer(corrida, "psm"), leer(corrida, "code")
        if not psm or not codigo:
            print(f"{nombre}: sin codigo guardado")
            continue
        derivados = derivar_cuerpos(psm)
        esqueleto = m2t.render_esqueleto(psm, derivadas=derivados.derivadas)
        generados = m2t.ensamblar(esqueleto, derivados.cuerpos, m2t.puntos_de_extension(psm))
        guardados = {a["ruta"]: a for a in codigo["archivos"]}
        comparables = [a for a in generados
                       if a["ruta"] in guardados and guardados[a["ruta"]].get("origen") != "mixto"]
        fallos = [a["ruta"] for a in comparables
                  if normal(a["contenido"]) != normal(guardados[a["ruta"]]["contenido"])]
        distintas += bool(fallos)
        print(f"{nombre}: {len(comparables) - len(fallos)} de {len(comparables)} archivos iguales", *fallos[:5])
    return 1 if distintas else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
