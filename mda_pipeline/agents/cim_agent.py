"""Agente de la capa CIM: construye el modelo del negocio (glosario, actores, historias y reglas) sobre la lista de requisitos aprobada (ADR-027)."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel

from agents.base import LayerResult, invoke_with_repair
from agents.prompts import Paquete
from schemas.layers.aclaraciones import texto_con_aclaraciones
from schemas.layers.cim import ModeloNegocio, contexto_cim, ensamblar_cim
from schemas.state import LayerName


def proyectar_requisitos(requisitos: dict[str, Any]) -> dict[str, Any]:
    """La lista aprobada que ve el agente, sin las preguntas ya respondidas.

    Lo que esta fuera de alcance no se modela.
    """
    return {
        "requisitos_funcionales": requisitos.get("requisitos_funcionales", []),
        "requisitos_no_funcionales": requisitos.get("requisitos_no_funcionales", []),
        "fuera_de_alcance": requisitos.get("fuera_de_alcance", []),
    }


def build_user_prompt(texto: str, requisitos: dict[str, Any], paquete: Paquete) -> str:
    """Arma la peticion del modelo del negocio: el texto (con aclaraciones) y la lista aprobada."""
    return paquete.user(
        requisitos=texto.strip(),
        aprobados=json.dumps(proyectar_requisitos(requisitos), indent=2, ensure_ascii=False),
    )


def generate_cim(
    nl_requirements: str,
    requisitos: dict[str, Any],
    run_id: str | None = None,
    llm: BaseChatModel | None = None,
    max_attempts: int | None = None,
    prompts: Paquete | None = None,
) -> LayerResult:
    """Genera el modelo del negocio y lo une con la lista aprobada para formar el CIM completo."""
    if not nl_requirements or not nl_requirements.strip():
        raise ValueError("Los requisitos en lenguaje natural no pueden estar vacios.")
    if not requisitos:
        raise ValueError("La lista de requisitos aprobada es obligatoria para generar el CIM.")

    if prompts is None:
        from services.prompts_repository import paquete_activo

        prompts = paquete_activo(LayerName.CIM)
    resultado = invoke_with_repair(
        schema=ModeloNegocio,
        system_prompt=prompts.system(),
        user_prompt=build_user_prompt(
            texto_con_aclaraciones(nl_requirements, requisitos), requisitos, prompts
        ),
        layer=LayerName.CIM,
        paquete=prompts,
        run_id=run_id,
        llm=llm,
        max_attempts=max_attempts,
        context=contexto_cim(requisitos),
    )
    if resultado.artifact is not None:
        resultado.artifact = ensamblar_cim(resultado.artifact, requisitos)
    return resultado
