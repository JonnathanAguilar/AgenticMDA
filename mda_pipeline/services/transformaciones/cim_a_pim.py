"""La parte determinista de CIM -> PIM: lo que el CIM ya decidio y el codigo necesita (M1).

Al aprobarse el PIM que escribe el modelo, se le agregan el nombre del negocio, el termino del
glosario de cada entidad y el modelo de acceso (roles y operaciones de cada actor, C5).
"""

from __future__ import annotations

from typing import Any

from schemas.layers.pim import CAMPOS_DERIVADOS_DEL_CIM
from services.transformaciones.permisos import permisos_de


def ensamblar_pim(pim: dict[str, Any], cim: dict[str, Any] | None) -> dict[str, Any]:
    """El PIM aprobado completo: el del modelo con lo que se deriva del CIM."""
    cim = cim or {}
    entidades = {e["identificador"] for e in pim.get("entidades", [])}
    permisos = permisos_de(cim, pim)
    return {
        **desensamblar_pim(pim),
        "dominio": str(cim.get("dominio") or "").strip(),
        "resumen_negocio": str(cim.get("resumen") or "").strip(),
        "terminos": {
            t["identificador"]: t["termino"]
            for t in cim.get("glosario", [])
            if t.get("identificador") in entidades and t.get("termino")
        },
        "acceso": (
            None
            if permisos is None
            else {
                "roles": [{"identificador": r.identificador, "nombre": r.nombre} for r in permisos.roles],
                "permisos": permisos.por_operacion,
                "duenos": permisos.duenos,
            }
        ),
    }


def desensamblar_pim(pim: dict[str, Any]) -> dict[str, Any]:
    """El PIM tal como lo escribe el modelo: sin lo derivado del CIM."""
    return {k: v for k, v in pim.items() if k not in CAMPOS_DERIVADOS_DEL_CIM}
