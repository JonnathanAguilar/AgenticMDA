"""Vista previa de un paquete de prompts sobre la entrada real de un caso (ADR-018).

Muestra el rol y la peticion como los recibiria el modelo, sin llamarlo, para que el editor de
prompts vea el resultado mientras escribe.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agents.prompts import BORRADOR, Paquete, PromptInvalido, validar_piezas
from config.logging_config import get_logger
from schemas.state import LayerName
from services import corpus_repository, referencias_repository

logger = get_logger(__name__)

CODIFICACION = "o200k_base"
# Las entradas congeladas vigentes (M6c): salen de corridas reales, no de referencias manuales.
VERSION_ENTRADAS = "v3"
# Lo que el chat recibe en la vista previa del EDITOR: un pedido tipico sobre el PIM.
MENSAJE_EDITOR = "Quiero que la identificación del cliente se llame cedula."


class EntradaNoDisponible(LookupError):
    """El caso no tiene la entrada que el agente necesita."""


@dataclass
class VistaPrevia:
    system: str | None = None
    user: str | None = None
    tokens_system: int | None = None
    tokens_user: int | None = None
    codificacion: str = CODIFICACION
    errores: dict[str, str] = field(default_factory=dict)


def contar_tokens(texto: str) -> int:
    """Tokens aproximados; sin la tabla de tiktoken, cuatro caracteres por token."""
    try:
        import tiktoken

        return len(tiktoken.get_encoding(CODIFICACION).encode(texto))
    except Exception:  # noqa: BLE001
        return max(1, len(texto) // 4)


def _requisitos(caso: str, version: str) -> str:
    texto = referencias_repository.leer_requisitos(caso, version)
    if texto:
        return texto
    try:
        return corpus_repository.obtener(caso)["requisitos"]
    except Exception as exc:  # noqa: BLE001
        raise EntradaNoDisponible(f"El caso '{caso}' no tiene requisitos disponibles.") from exc


def _capa(caso: str, version: str, capa: str) -> dict[str, Any]:
    artefacto = referencias_repository.leer_capa(caso, version, capa)
    if not artefacto:
        raise EntradaNoDisponible(
            f"El caso '{caso}' ({version}) no tiene la referencia {capa} que este agente "
            "recibe como entrada."
        )
    return artefacto


def _aprobados(caso: str, version: str) -> dict[str, Any] | None:
    """La lista aprobada de requisitos que congelo la corrida (v3), si esta."""
    import json

    from services.referencias_repository import directorio

    ruta = directorio(caso, version) / "requisitos_aprobados.json"
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else None


def peticion(agente: LayerName, paquete: Paquete, caso: str, version: str) -> str:
    """La peticion del agente con la entrada del caso, como la compone el pipeline."""
    if agente == LayerName.REQUISITOS:
        from agents.requisitos_agent import build_user_prompt

        return build_user_prompt(_requisitos(caso, version), paquete)
    if agente == LayerName.CIM:
        from agents.cim_agent import build_user_prompt
        from schemas.layers.cim import requisitos_de_cim

        # La lista aprobada: la que congelo la corrida (v3) o la que trae el CIM (ADR-027).
        aprobados = _aprobados(caso, version) or requisitos_de_cim(_capa(caso, version, "CIM"))
        if not aprobados["requisitos_funcionales"]:
            raise EntradaNoDisponible(
                f"La referencia CIM de '{caso}' ({version}) no tiene requisitos funcionales: "
                "el agente CIM necesita la lista aprobada."
            )
        return build_user_prompt(_requisitos(caso, version), aprobados, paquete)
    if agente == LayerName.PIM:
        from agents.pim_agent import build_user_prompt

        return build_user_prompt(_capa(caso, version, "CIM"), paquete)
    if agente == LayerName.ARQ:
        from agents.arq_agent import build_user_prompt

        return build_user_prompt(_capa(caso, version, "CIM"), _capa(caso, version, "PIM"), paquete)
    if agente == LayerName.PATRONES:
        from agents.patrones_agent import build_user_prompt

        psm = _capa(caso, version, "PSM")
        return build_user_prompt(
            _capa(caso, version, "CIM"), _capa(caso, version, "PIM"), psm.get("estilo_arquitectonico"), paquete
        )
    if agente == LayerName.DOCKER:
        from agents.aceptacion_agent import build_user_prompt

        return build_user_prompt(
            _capa(caso, version, "CIM"), _capa(caso, version, "PIM"), _capa(caso, version, "PSM"), [], paquete
        )
    if agente == LayerName.EDITOR:
        import json

        from agents.editor_agent import GUIA, historial_como_texto, proyectar
        from schemas.layers.requisitos import CATALOGO_EXCLUSIONES

        pim = _capa(caso, version, "PIM")
        return paquete.user(
            capa=LayerName.PIM.value,
            artefacto=json.dumps(proyectar(LayerName.PIM, pim), ensure_ascii=False, indent=2),
            historial=historial_como_texto([]),
            mensaje=MENSAJE_EDITOR,
            alcance=CATALOGO_EXCLUSIONES,
            guia=GUIA[LayerName.PIM],
        )
    from agents.code_agent import build_user_prompt

    # MDA estricto (M1): el agente de codigo recibe solo el PSM.
    return build_user_prompt(_capa(caso, version, "PSM"), paquete)


def generar(
    agente: LayerName,
    piezas: dict[str, str],
    caso: str,
    version: str = VERSION_ENTRADAS,
) -> VistaPrevia:
    """Valida el paquete y, si es valido, renderiza rol y peticion con sus tokens.

    Un paquete invalido no es un error: devuelve los fallos por pieza.
    """
    vista = VistaPrevia()
    try:
        normalizadas = validar_piezas(agente, piezas)
    except PromptInvalido as exc:
        vista.errores = exc.errores
        return vista

    paquete = Paquete(agente=agente, piezas=normalizadas, estado=BORRADOR)
    try:
        vista.system = paquete.system()
    except Exception as exc:  # noqa: BLE001
        vista.errores["system"] = f"no se pudo renderizar: {exc}"
    try:
        vista.user = peticion(agente, paquete, caso, version)
    except EntradaNoDisponible:
        raise
    except Exception as exc:  # noqa: BLE001
        vista.errores["user"] = f"no se pudo renderizar: {exc}"

    if vista.system is not None:
        vista.tokens_system = contar_tokens(vista.system)
    if vista.user is not None:
        vista.tokens_user = contar_tokens(vista.user)
    return vista
