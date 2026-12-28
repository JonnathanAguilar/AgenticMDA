"""Los archivos de la capa OMG de una ejecucion: XMI, diagramas y metamodelos (M4b).

Lo usan varias salidas que escriben los modelos de una ejecucion.
"""

from __future__ import annotations

from typing import Any

from config.logging_config import get_logger
from services.mda.diagramas import diagrama_pim, diagrama_psm
from services.mda.ecore import textos_ecore
from services.mda.xmi import a_xmi

logger = get_logger(__name__)

CAPAS_OMG = ("cim", "pim", "psm")


def archivos_de_modelos(artefactos: dict[str, Any], con_metamodelos: bool = False) -> dict[str, str]:
    """`{nombre: contenido}` de los XMI y diagramas de la ejecucion; con `con_metamodelos` agrega tambien los `.ecore`."""
    archivos: dict[str, str] = textos_ecore() if con_metamodelos else {}
    for capa in CAPAS_OMG:
        artefacto = artefactos.get(capa)
        if not artefacto:
            continue
        try:
            archivos[f"{capa}.xmi"] = a_xmi(capa, artefacto)
        except Exception as exc:  # noqa: BLE001
            logger.warning("No se pudo exportar el %s a XMI: %s", capa.upper(), exc)
    psm = artefactos.get("psm") or {}
    if artefactos.get("pim"):
        archivos["pim.mmd"] = diagrama_pim(artefactos["pim"], psm.get("politicas"))
    if psm:
        archivos["psm.mmd"] = diagrama_psm(psm)
    return archivos
