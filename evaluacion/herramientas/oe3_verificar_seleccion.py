"""Vuelve a calcular la seleccion de modelos (Cap. 6) desde los ensayos y la compara con la publicada.

Aplica la regla registrada a los 216 ensayos principales y a los juicios guardados, y compara el
resultado con `mda_pipeline/benchmarks/resultados/oe3-v3.json`, sin sobrescribirlo. No llama a
modelos ni usa la base de datos.

    git worktree add ../version seleccion-modelos
    python evaluacion/herramientas/oe3_verificar_seleccion.py ../version/mda_pipeline

La ruta indica de donde se toma el compilador de cuerpos; sin ella se usa el de esta rama, que
deriva mas operaciones y por eso da otra «derivacion sin LLM» en dos modelos del PIM.
Devuelve 0 si no hay diferencias.
"""

from __future__ import annotations

import functools
import importlib
import json
import sys
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[2]
PIPELINE = RAIZ / "mda_pipeline"
RESULTADOS = PIPELINE / "benchmarks" / "resultados"


def diferencias(antes: Any, ahora: Any, ruta: str = "") -> list[str]:
    if isinstance(antes, dict) and isinstance(ahora, dict):
        salida = [f"{ruta}/{k}: solo en un lado" for k in sorted(antes.keys() ^ ahora.keys())]
        for k in antes:
            if k in ahora:
                salida += diferencias(antes[k], ahora[k], f"{ruta}/{k}")
        return salida
    if isinstance(antes, list) and isinstance(ahora, list) and len(antes) == len(ahora):
        return [d for i, (a, b) in enumerate(zip(antes, ahora)) for d in diferencias(a, b, f"{ruta}[{i}]")]
    return [] if antes == ahora else [f"{ruta}: publicado {str(antes)[:60]}, ahora {str(ahora)[:60]}"]


def main(argumentos: list[str]) -> int:
    version = Path(argumentos[0]).resolve() if argumentos else PIPELINE
    if not (version / "services").is_dir():
        print(__doc__)
        return 2
    # `services` y `schemas` salen de la version pedida; el instrumento y sus datos, de esta rama.
    sys.path.insert(0, str(version))
    for paquete in ("services", "schemas"):
        importlib.import_module(paquete)
    sys.path[0] = str(PIPELINE)
    import oe3_ensayos
    from services import ensayos_repository, m2t_service

    print(f"Compilador: {Path(m2t_service.__file__).parents[1]}")
    ensayos_repository.listar = functools.cache(oe3_ensayos.listar)
    from benchmarks import run_oe3

    encontradas: list[str] = []

    def comparar(nombre: str, resultado: dict[str, Any]) -> Path:
        publicado = RESULTADOS / f"{nombre}.json"
        encontradas.extend(diferencias(json.loads(publicado.read_text(encoding="utf-8")),
                                       json.loads(json.dumps(resultado, ensure_ascii=False, default=str))))
        return publicado

    run_oe3._guardar = comparar
    sys.argv = ["run_oe3", "seleccionar", "--acuerdo", str(RESULTADOS / "acuerdo-juez-oe3-v3.json")]
    run_oe3.main()
    print(f"\nDiferencias con oe3-v3.json: {len(encontradas)}")
    for d in encontradas:
        print("  ", d)
    return 1 if encontradas else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
