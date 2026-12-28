"""Decide que modelo de IA usa cada capa del pipeline.

La configuracion trae una lista por defecto (`MODELOS_POR_CAPA`) y cada ejecucion puede cambiarla. Solo se pueden elegir modelos del catalogo de la comparativa.
"""

from __future__ import annotations

from typing import Any

from agents.prompts import AGENTES
from schemas.state import LayerName


class AsignacionInvalida(ValueError):
    """Se nombro una capa o un modelo que no existe."""


def asignacion(pedida: dict[str, str] | None = None) -> dict[str, str]:
    """Modelo que usara cada capa: el configurado, cambiado por lo que pida la ejecucion.

    Las capas que no aparezcan usan el modelo por defecto (`LLM_MODEL`).
    Falla si una capa o un modelo no existe.
    """
    from benchmarks.modelos import catalogo
    from config.settings import get_settings

    combinada = {**get_settings().modelos_por_capa, **(pedida or {})}
    capas = {agente.value for agente in AGENTES}
    modelos = catalogo()
    errores = [
        f"capa '{c}' (validas: {sorted(capas)})"
        for c in combinada
        if c.upper() not in capas
    ]
    errores += [
        f"modelo '{m}' (catalogo: {sorted(modelos)})"
        for m in combinada.values()
        if m not in modelos
    ]
    if errores:
        raise AsignacionInvalida(
            "Asignacion de modelos invalida: " + "; ".join(errores) + "."
        )
    return {capa.upper(): nombre for capa, nombre in combinada.items()}


def motores(asignada: dict[str, str]) -> dict[LayerName, Any]:
    """Prepara el modelo de cada capa asignada. Solo lo deja listo; todavia no hace llamadas."""
    from benchmarks.modelos import catalogo

    modelos = catalogo()
    return {
        LayerName(capa): modelos[nombre].construir()
        for capa, nombre in asignada.items()
    }


def catalogo_para_la_interfaz() -> dict[str, Any]:
    """Lista los modelos que se pueden elegir, con su precio y si tienen clave configurada."""
    from benchmarks.modelos import catalogo, tabla_de_precios
    from config.llm_factory import _coerce_provider
    from config.settings import get_settings

    settings = get_settings()
    precios = tabla_de_precios().get("precios", {})
    filas = []
    for nombre, modelo in catalogo().items():
        tarifa = precios.get(nombre) or {}
        try:
            disponible = (
                settings.api_key_for(_coerce_provider(modelo.proveedor)) is not None
            )
        except Exception:  # noqa: BLE001  (proveedor no soportado)
            disponible = False
        filas.append(
            {
                "nombre": nombre,
                "proveedor": modelo.proveedor,
                "entrada_usd_millon": tarifa.get("entrada"),
                "salida_usd_millon": tarifa.get("salida"),
                "disponible": disponible,
            }
        )
    return {
        "modelos": filas,
        "por_defecto": settings.llm_model,
        "asignacion_configurada": dict(settings.modelos_por_capa),
        "capas": [agente.value for agente in AGENTES],
    }
