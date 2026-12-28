"""Topologia de la orquestacion (grafo de estado ciclico).

* `nodes.py`        - Fabrica generica de nodos por capa (agente + Micro-QA)
* `router.py`       - Decision condicional: avanzar, reparar o abortar
* `pipeline.py`     - Ensamblado del StateGraph y la arista ciclica
* `checkpointer.py` - Persistencia del estado del grafo en MongoDB
"""

from graph.nodes import LayerSpec, make_agent_node, make_docker_node, make_qa_node
from graph.pipeline import build_graph, build_pipeline, run_pipeline
from graph.router import ABORTAR, AVANZAR, REPARAR, route_after_qa

__all__ = [
    "ABORTAR",
    "AVANZAR",
    "LayerSpec",
    "REPARAR",
    "build_graph",
    "build_pipeline",
    "make_agent_node",
    "make_docker_node",
    "make_qa_node",
    "route_after_qa",
    "run_pipeline",
]
