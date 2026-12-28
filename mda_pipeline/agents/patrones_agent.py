"""Agente de la capa PATRONES: decide donde aplicar el patron Strategy (ADR-020).

Ve las reglas del CIM y las operaciones del PIM, junto con el estilo elegido. Para cada regla de
calculo decide si conviene encapsularla como estrategia intercambiable.
"""

from __future__ import annotations

import json
from typing import Any

from agents.prompts import Paquete
from schemas.layers.patrones import PATRONES_DEL_ESTILO
from schemas.layers.psm import EstiloArquitectonico


def proyectar_reglas(cim: dict[str, Any]) -> list[dict[str, Any]]:
    """Las reglas de negocio del CIM con su tipo."""
    return [
        {
            "identificador": r.get("identificador"),
            "tipo": r.get("tipo"),
            "enunciado": r.get("enunciado"),
            "terminos_glosario": r.get("terminos_glosario", []),
        }
        for r in cim.get("reglas_negocio", [])
    ]


def proyectar_requisitos(cim: dict[str, Any]) -> list[dict[str, Any]]:
    """Lo que el negocio dijo fuera de las reglas: donde se cita que una regla varia (R2-F3b)."""
    textos: list[dict[str, Any]] = []
    for clave in ("requisitos_funcionales", "requisitos_no_funcionales"):
        for requisito in cim.get(clave, []):
            textos.append({
                "identificador": requisito.get("identificador"),
                "enunciado": requisito.get("enunciado"),
                "criterios_aceptacion": requisito.get("criterios_aceptacion", []),
            })
    for historia in cim.get("historias_usuario", []):
        textos.append({
            "identificador": historia.get("identificador"),
            "necesidad": historia.get("necesidad"),
            "criterios_aceptacion": historia.get("criterios_aceptacion", []),
        })
    return textos


def proyectar_operaciones(pim: dict[str, Any]) -> list[dict[str, Any]]:
    """Las operaciones con lo que dice que reglas aplican: sus pre y postcondiciones."""
    return [
        {
            "identificador": o.get("identificador"),
            "nombre": o.get("nombre"),
            "entidad_propietaria": o.get("entidad_propietaria"),
            "entradas": [e.get("nombre") for e in o.get("entradas", [])],
            "descripcion": o.get("descripcion"),
            "precondiciones": o.get("precondiciones", []),
            "postcondiciones": o.get("postcondiciones", []),
        }
        for o in pim.get("operaciones", [])
    ]


def build_user_prompt(
    cim: dict[str, Any], pim: dict[str, Any], estilo: EstiloArquitectonico | str | None, paquete: Paquete
) -> str:
    """La peticion del agente. El estilo es el que eligio el usuario en ARQ (M1: la
    capa corre antes del PSM, asi que ya no lo lee de el)."""
    estilo = EstiloArquitectonico(estilo or "por_capas")
    return paquete.user(
        estilo=estilo.value,
        patrones_estilo=", ".join(PATRONES_DEL_ESTILO[estilo]),
        reglas=json.dumps(proyectar_reglas(cim), indent=2, ensure_ascii=False),
        operaciones=json.dumps(proyectar_operaciones(pim), indent=2, ensure_ascii=False),
        requisitos=json.dumps(proyectar_requisitos(cim), indent=2, ensure_ascii=False),
    )


def generate_patrones(
    cim: dict[str, Any],
    pim: dict[str, Any],
    estilo: EstiloArquitectonico | str | None,
    run_id: str | None = None,
    llm: Any = None,
    max_attempts: int | None = None,
    prompts: Paquete | None = None,
) -> Any:
    """Genera y valida la decision de patrones fuera del grafo (arnes, OE3)."""
    from agents.base import invoke_with_repair
    from schemas.layers.patrones import DecisionPatrones, contexto_patrones, ensamblar_patrones
    from schemas.state import LayerName

    if prompts is None:
        from services.prompts_repository import paquete_activo

        prompts = paquete_activo(LayerName.PATRONES)
    estilo = EstiloArquitectonico(estilo or "por_capas")
    resultado = invoke_with_repair(
        schema=DecisionPatrones,
        system_prompt=prompts.system(),
        user_prompt=build_user_prompt(cim, pim, estilo, prompts),
        layer=LayerName.PATRONES,
        paquete=prompts,
        run_id=run_id,
        llm=llm,
        max_attempts=max_attempts,
        context=contexto_patrones(cim, pim, estilo.value),
    )
    if resultado.artifact is not None:
        resultado.artifact = ensamblar_patrones(resultado.artifact, cim, estilo)
    return resultado
