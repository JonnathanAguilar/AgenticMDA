"""Lo que el M2T lee del PSM: contratos, politicas y acceso (M1).

La transformacion PIM -> PSM ya lleva al PSM lo que el generador de codigo necesita, asi que este
solo lee el PSM y no el PIM ni el CIM.
"""

from __future__ import annotations

from typing import Any

from services.transformaciones.permisos import Permisos, permisos_de, permisos_desde


class PSMSinContratos(ValueError):
    """El PSM es anterior a M1: no trae los contratos de las operaciones."""


def logico_de(psm: dict[str, Any], pim: dict[str, Any] | None = None) -> dict[str, Any]:
    """Entidades, relaciones y operaciones con su contrato: el `modelo_logico` del PSM."""
    if pim is not None:
        return pim
    logico = psm.get("modelo_logico")
    if not logico:
        raise PSMSinContratos(
            "El PSM no trae los contratos de las operaciones (modelo_logico): es anterior a "
            "M1. Derivalo de nuevo desde el PIM con pim_a_psm."
        )
    return logico


def patrones_de(psm: dict[str, Any], patrones: dict[str, Any] | None = None) -> dict[str, Any]:
    """Las politicas Strategy del PSM, con la forma de la decision de PATRONES."""
    if patrones is not None:
        return patrones
    return {"estrategias": [{**p, "aplicar": True} for p in psm.get("politicas") or []]}


def psm_con_contratos(
    psm: dict[str, Any],
    pim: dict[str, Any] | None,
    patrones: dict[str, Any] | None = None,
    cim: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Un PSM anterior a M1 completado con lo que hoy deriva PIM -> PSM.

    Sirve para releer ejecuciones y referencias antiguas.
    """
    if psm.get("modelo_logico") or not pim:
        return psm
    from services.transformaciones.cim_a_pim import ensamblar_pim
    from services.transformaciones.pim_a_psm import _modelo_logico, _politicas, _seguridad

    completo = ensamblar_pim(pim, cim) if cim is not None else pim
    return {
        **psm,
        "modelo_logico": _modelo_logico(completo),
        "seguridad": _seguridad(completo),
        "presentacion": {
            "dominio": completo.get("dominio") or "",
            "resumen": completo.get("resumen_negocio") or "",
            "etiquetas": completo.get("terminos") or {},
        },
        "politicas": _politicas(patrones),
    }


def permisos_del_psm(
    psm: dict[str, Any], cim: dict[str, Any] | None = None, pim: dict[str, Any] | None = None
) -> Permisos | None:
    """La matriz de permisos de la seguridad del PSM; None si la app no pide sesion."""
    if psm.get("seguridad"):
        return permisos_desde(psm["seguridad"])
    if cim is not None:
        return permisos_de(cim, pim)
    return None
