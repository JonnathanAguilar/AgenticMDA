"""Agente de la capa ARQ: recomienda un estilo de arquitectura, por capas o hexagonal (ADR-020).

Recibe el CIM y el PIM aprobados. No decide: el usuario elige en la revision humana y el PSM se
genera con su eleccion.
"""

from __future__ import annotations

import json
from typing import Any

from agents.prompts import Paquete
from schemas.layers.arquitectura import CATALOGO_ESTILOS, metricas_de_tamano


def proyectar_cim(cim: dict[str, Any]) -> dict[str, Any]:
    """Lo del CIM que pesa en la arquitectura: quien lo usa, que reglas rigen y que cualidades exige."""
    return {
        "dominio": cim.get("dominio"),
        "resumen": cim.get("resumen"),
        "actores": [
            {"identificador": a.get("identificador"), "nombre": a.get("nombre")}
            for a in cim.get("actores", [])
        ],
        "historias_usuario": [
            {
                "identificador": h.get("identificador"),
                "actor": h.get("actor"),
                "necesidad": h.get("necesidad"),
            }
            for h in cim.get("historias_usuario", [])
        ],
        "reglas_negocio": [
            {
                "identificador": r.get("identificador"),
                "tipo": r.get("tipo"),
                "enunciado": r.get("enunciado"),
            }
            for r in cim.get("reglas_negocio", [])
        ],
        "requisitos_funcionales": [
            {"identificador": rf.get("identificador"), "enunciado": rf.get("enunciado")}
            for rf in cim.get("requisitos_funcionales", [])
        ],
        # Las cualidades que la arquitectura debe garantizar: lo que mas pesa (ADR-020).
        "requisitos_no_funcionales": [
            {
                "identificador": rnf.get("identificador"),
                "categoria": rnf.get("categoria"),
                "enunciado": rnf.get("enunciado"),
                "criterio_medible": rnf.get("criterio_medible"),
            }
            for rnf in cim.get("requisitos_no_funcionales", [])
        ],
    }


def proyectar_pim(pim: dict[str, Any]) -> dict[str, Any]:
    """Lo del PIM que pesa en la arquitectura: la forma del dominio, sin atributos."""
    return {
        "entidades": [
            {
                "identificador": e.get("identificador"),
                "atributos": len(e.get("atributos", [])),
            }
            for e in pim.get("entidades", [])
        ],
        "relaciones": [
            f"{r.get('origen')} -> {r.get('destino')} ({r.get('cardinalidad')})"
            for r in pim.get("relaciones", [])
        ],
        "operaciones": [
            {
                "identificador": o.get("identificador"),
                "nombre": o.get("nombre"),
                "entidad": o.get("entidad_propietaria"),
                "precondiciones": len(o.get("precondiciones", [])),
            }
            for o in pim.get("operaciones", [])
        ],
    }


def build_user_prompt(cim: dict[str, Any], pim: dict[str, Any], paquete: Paquete) -> str:
    """Compone la peticion del agente arquitecto."""
    catalogo = "\n".join(f"- {estilo.value}: {texto}" for estilo, texto in CATALOGO_ESTILOS.items())
    tamano = "\n".join(f"- {clave}: {valor}" for clave, valor in metricas_de_tamano(cim, pim).items())
    return paquete.user(
        catalogo=catalogo,
        tamano=tamano,
        cim=json.dumps(proyectar_cim(cim), indent=2, ensure_ascii=False),
        pim=json.dumps(proyectar_pim(pim), indent=2, ensure_ascii=False),
    )


def generate_arq(
    cim: dict[str, Any],
    pim: dict[str, Any],
    run_id: str | None = None,
    llm: Any = None,
    max_attempts: int | None = None,
    prompts: Paquete | None = None,
) -> Any:
    """Genera y valida la recomendacion arquitectonica fuera del grafo (arnes, OE3)."""
    from agents.base import invoke_with_repair
    from schemas.layers.arquitectura import DecisionArquitectonica, contexto_arquitectura
    from schemas.state import LayerName

    if prompts is None:
        from services.prompts_repository import paquete_activo

        prompts = paquete_activo(LayerName.ARQ)
    return invoke_with_repair(
        schema=DecisionArquitectonica,
        system_prompt=prompts.system(),
        user_prompt=build_user_prompt(cim, pim, prompts),
        layer=LayerName.ARQ,
        paquete=prompts,
        run_id=run_id,
        llm=llm,
        max_attempts=max_attempts,
        context=contexto_arquitectura(cim, pim),
    )
