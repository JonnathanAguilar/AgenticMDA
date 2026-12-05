"""Exporta la topologia real del grafo como diagrama."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from agents.prompts import juego_generico  # noqa: E402
from graph.pipeline import build_pipeline  # noqa: E402

DESTINO = RAIZ / "docs" / "diagramas" / "pipeline.mmd"


def main() -> int:
    parser = argparse.ArgumentParser(description="Exporta el grafo como Mermaid.")
    parser.add_argument(
        "--stdout", action="store_true", help="Imprime el diagrama sin escribir el archivo."
    )
    args = parser.parse_args()

    # La topologia no depende del texto de los prompts: no hace falta Atlas.
    grafo = build_pipeline(prompts=juego_generico()).get_graph()
    mermaid = grafo.draw_mermaid()

    if args.stdout:
        print(mermaid)
        return 0

    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_text(mermaid, encoding="utf-8")

    print(f"Diagrama escrito en {DESTINO.relative_to(RAIZ)}")
    print(f"\nNodos ({len(grafo.nodes)}):")
    for nodo in sorted(grafo.nodes):
        print(f"  - {nodo}")

    print(f"\nAristas ({len(grafo.edges)}):")
    for arista in grafo.edges:
        etiqueta = f"  [{arista.data}]" if arista.data else ""
        ciclica = ""
        # Una arista es ciclica si su destino ya aparecio como origen antes: en
        # este grafo, la de reparacion.
        if arista.data == "reparar":
            ciclica = "   <== ARISTA CICLICA (bucle de autocorreccion)"
        print(f"  {arista.source} -> {arista.target}{etiqueta}{ciclica}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
