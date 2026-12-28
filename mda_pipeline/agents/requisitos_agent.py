"""Agente de la capa REQUISITOS: lee el texto del negocio y propone la lista de requisitos (funcionales y no funcionales) y las dudas que quedan."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel

from agents.base import LayerResult, invoke_with_repair
from agents.prompts import Paquete
from schemas.layers.aclaraciones import texto_con_aclaraciones
from schemas.layers.requisitos import RequisitosArtifact, contexto_requisitos
from schemas.state import LayerName


def build_user_prompt(nl_requirements: str, paquete: Paquete) -> str:
    """Compone la peticion concreta para el agente de requisitos."""
    return paquete.user(requisitos=nl_requirements.strip())


def requisitos_aclarados(state: Mapping[str, Any]) -> str:
    """Texto que lee el modelo: el original mas las respuestas del usuario.

    Sin respuestas, solo el original.
    """
    return texto_con_aclaraciones(str(state.get("nl_requirements") or ""), state.get("requisitos"))


def generate_requisitos(
    nl_requirements: str,
    run_id: str | None = None,
    llm: BaseChatModel | None = None,
    max_attempts: int | None = None,
    prompts: Paquete | None = None,
) -> LayerResult:
    """Genera y valida la lista de requisitos a partir del texto del negocio."""
    if not nl_requirements or not nl_requirements.strip():
        raise ValueError("Los requisitos en lenguaje natural no pueden estar vacios.")

    if prompts is None:
        from services.prompts_repository import paquete_activo

        prompts = paquete_activo(LayerName.REQUISITOS)
    return invoke_with_repair(
        schema=RequisitosArtifact,
        system_prompt=prompts.system(),
        user_prompt=build_user_prompt(nl_requirements, prompts),
        layer=LayerName.REQUISITOS,
        paquete=prompts,
        run_id=run_id,
        llm=llm,
        max_attempts=max_attempts,
        context=contexto_requisitos(nl_requirements),
    )


# --------------------------------------------------------------------------
# Prompt v5 (reunion 03): gestion basica de los catalogos y lo esencial primero
# --------------------------------------------------------------------------
# Se arma sobre la v4 publicada: solo se insertan dos secciones y se ajusta la prioridad de
# las preguntas, para que el cambio entre versiones quede a la vista.

_ANCLA_FIDELIDAD = "FIDELIDAD:\n"
_SECCIONES_V5 = (
    "GESTIÓN BÁSICA DE LOS CATÁLOGOS:\n"
    "- Un catálogo es lo que el negocio registra para usarlo en sus documentos: productos, clientes, "
    "proveedores, categorías, unidades. Por cada catálogo que el texto menciona o que un documento "
    "necesita (una venta a un cliente necesita clientes), incluye UN requisito funcional: «El sistema "
    "debe permitir registrar, consultar, modificar y dar de baja <catálogo>», con los datos que el texto "
    "le da. No es un invento: ningún sistema de gestión funciona sin administrar sus catálogos.\n"
    "- Sus criterios: registrar uno con sus datos y verlo en la lista; y, si el texto da un identificador "
    "único (código, RUC, cédula), que no se registren dos con el mismo.\n"
    "- Los documentos (ventas, compras, facturas) no se borran: se anulan, y solo si el texto lo pide.\n"
    "- Si el texto fija un formato o una longitud de un dato (el RUC tiene exactamente 13 dígitos), "
    "consérvalo tal cual en el requisito y en un criterio.\n"
    "- La gestión de los catálogos se SUMA a los demás requisitos: no reemplaza ni resume los procesos "
    "ni las reglas del texto (existencias, cálculos, rechazos), que siguen siendo requisitos propios.\n\n"
    "LO ESENCIAL (si falta, pregúntalo primero):\n"
    "- Todo sistema de gestión comercial necesita saber: quiénes lo usan y qué puede hacer cada uno, "
    "qué catálogos se registran y con qué datos, cómo se vende y las reglas que deciden un rechazo "
    "(por ejemplo, vender sin existencia). Si el texto no dice alguna de estas cosas, esa es tu primera "
    "pregunta, antes de cualquier duda menor.\n"
    "- El texto puede venir organizado con encabezados de una guía (## Mi negocio, ## Ventas…): úsalos "
    "como orientación, no como requisitos.\n\n"
)
_PREGUNTAS_V4 = "- No hay un número de preguntas que alcanzar: haz solo las que cambian la lista, ordenadas de la que más la cambia a la que menos."
_PREGUNTAS_V5 = (
    "- No hay un número de preguntas que alcanzar, pero son como máximo 8: haz solo las que cambian la "
    "lista, empezando por LO ESENCIAL y luego de la que más la cambia a la que menos."
)


def piezas_requisitos_v5(v4: Mapping[str, str]) -> dict[str, str]:
    """Las piezas de REQUISITOS v5 a partir de las de la v4 publicada."""
    sistema = v4["system"]
    if _ANCLA_FIDELIDAD not in sistema or _PREGUNTAS_V4 not in sistema:
        raise ValueError("El prompt de partida no es REQUISITOS v4: no se reconocen sus secciones.")
    sistema = sistema.replace(_ANCLA_FIDELIDAD, _SECCIONES_V5 + _ANCLA_FIDELIDAD, 1).replace(_PREGUNTAS_V4, _PREGUNTAS_V5, 1)
    return {**v4, "system": sistema}


NOTA_REQUISITOS_V5 = (
    "Reunión 03: un RF de gestión básica (registrar, consultar, modificar y dar de baja) por cada catálogo "
    "que el negocio registra; conserva formatos y longitudes (RUC de 13); pregunta primero por lo esencial "
    "que falte (usuarios y permisos, catálogos, ventas, reglas de rechazo), como máximo 8 preguntas."
)
