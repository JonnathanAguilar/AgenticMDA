"""Agente de la capa PIM: convierte el CIM aprobado en el modelo logico (entidades, relaciones y operaciones).

Su entrada ya es un artefacto validado y no texto libre, asi que el modelo tiene menos que decidir.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel

from agents.base import LayerResult, invoke_with_repair
from agents.prompts import Paquete
from config.logging_config import get_logger
from schemas.layers.pim import PIMArtifact, contexto_pim
from schemas.state import LayerName

logger = get_logger(__name__)


@dataclass(frozen=True)
class PuntajePIM:
    """Criterio para elegir entre dos PIM validos (mejor de N, ADR-041).

    En orden: que se pueda transformar a PSM, que deje menos cuerpos para el LLM y que formalice mas
    reglas del CIM.
    """

    transformable: bool
    cuerpos_llm: int
    reglas_formalizadas: int
    motivo: str | None = None

    def clave(self) -> tuple[int, int, int]:
        return (int(self.transformable), -self.cuerpos_llm, self.reglas_formalizadas)

    def como_dict(self) -> dict[str, Any]:
        return {
            "transformable": self.transformable,
            "cuerpos_llm": self.cuerpos_llm,
            "reglas_formalizadas": self.reglas_formalizadas,
            **({"motivo": self.motivo} if self.motivo else {}),
        }


def puntaje_pim(pim: dict[str, Any], cim: dict[str, Any] | None) -> PuntajePIM:
    """Puntaje de un PIM valido: lo transforma a PSM y cuenta sus cuerpos."""
    from services.transformaciones.cim_a_pim import ensamblar_pim
    from services.transformaciones.cuerpos import derivar_cuerpos
    from services.transformaciones.pim_a_psm import pim_a_psm

    reglas = {r.get("identificador") for r in (cim or {}).get("reglas_negocio", [])}
    formalizadas = len(
        {
            invariante.get("origen_cim")
            for entidad in pim.get("entidades", [])
            for invariante in entidad.get("invariantes", [])
        }
        & reglas
    )
    operaciones = len(pim.get("operaciones", []))
    try:
        psm, _ = pim_a_psm(ensamblar_pim(pim, cim))
        decisiones = derivar_cuerpos(psm).decisiones
    except Exception as exc:  # noqa: BLE001  (un PIM que no se transforma puntua lo peor)
        logger.info("Candidato de PIM no transformable: %s", exc)
        return PuntajePIM(False, operaciones, formalizadas, motivo=f"{type(exc).__name__}: {exc}"[:300])
    al_llm = sum(1 for d in decisiones if str(getattr(d.origen, "value", d.origen)) == "llm")
    return PuntajePIM(True, al_llm, formalizadas)


def proyectar_cim(cim: dict[str, Any]) -> dict[str, Any]:
    """El CIM que ve el agente PIM: todo salvo los requisitos no funcionales, que no cambian entidades ni operaciones."""
    return {clave: valor for clave, valor in cim.items() if clave != "requisitos_no_funcionales"}


def build_user_prompt(cim: dict[str, Any], paquete: Paquete) -> str:
    """Compone la peticion de la capa PIM a partir del artefacto CIM proyectado."""
    return paquete.user(cim=json.dumps(proyectar_cim(cim), indent=2, ensure_ascii=False))


def generate_pim(
    cim: dict[str, Any],
    run_id: str | None = None,
    llm: BaseChatModel | None = None,
    max_attempts: int | None = None,
    prompts: Paquete | None = None,
    candidatos: int | None = None,
) -> LayerResult:
    """Genera y valida el PIM a partir de un CIM aprobado, que solo se lee."""
    if not cim:
        raise ValueError("El artefacto CIM es obligatorio para generar el PIM.")

    if prompts is None:
        from services.prompts_repository import paquete_activo

        prompts = paquete_activo(LayerName.PIM)
    if candidatos is None:
        from config.settings import get_settings

        candidatos = get_settings().candidatos_pim
    return invoke_with_repair(
        schema=PIMArtifact,
        system_prompt=prompts.system(),
        user_prompt=build_user_prompt(cim, prompts),
        layer=LayerName.PIM,
        paquete=prompts,
        run_id=run_id,
        llm=llm,
        max_attempts=max_attempts,
        context=contexto_pim(cim),
        candidatos=candidatos,
        puntuar=lambda pim: puntaje_pim(pim, cim),
    )
