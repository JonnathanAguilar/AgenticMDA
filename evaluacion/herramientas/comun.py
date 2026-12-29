"""Utilidades compartidas por los scripts del diagnostico."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

RAIZ_REPO = Path(__file__).resolve().parents[2]
PRECIOS = json.loads(
    (RAIZ_REPO / "mda_pipeline" / "benchmarks" / "precios.json").read_text(encoding="utf-8")
)["precios"]

CLAVES_ARTEFACTO = {
    "requisitos": "requisitos.json",
    "cim": "cim.json",
    "pim": "pim.json",
    "arq": "arq.json",
    "psm": "psm.json",
    "patrones": "patrones.json",
    "code": "code.json",
    "docker_report": "docker_report.json",
}


def es_pico(momento: datetime) -> bool:
    """DeepSeek: tarifa doble L-V 01:00-04:00 y 06:00-10:00 UTC (benchmarks/precios.json)."""
    if momento.weekday() >= 5:
        return False
    h = momento.hour
    return 1 <= h < 4 or 6 <= h < 10


def costo_usd(token_usage: dict[str, dict[str, int]], momento: datetime, modelo: str = "deepseek-flash") -> dict[str, Any]:
    precio = PRECIOS[modelo]
    tarifa = precio.get("pico") if (es_pico(momento) and precio.get("pico")) else precio
    por_capa = {}
    total = 0.0
    for capa, uso in (token_usage or {}).items():
        entrada = uso.get("input", 0)
        cache = uso.get("cache_read", 0)
        salida = uso.get("output", 0)
        c = ((entrada - cache) * tarifa["entrada"] + cache * tarifa["cache_lectura"] + salida * tarifa["salida"]) / 1e6
        por_capa[capa] = round(c, 6)
        total += c
    return {"total": round(total, 6), "por_capa": por_capa, "tarifa": "pico" if tarifa is not precio else "normal"}


def volcar(salida: Path, final: dict[str, Any]) -> None:
    """Escribe cada artefacto y el estado final completo."""
    for clave, nombre in CLAVES_ARTEFACTO.items():
        if final.get(clave) is not None:
            (salida / nombre).write_text(
                json.dumps(final[clave], ensure_ascii=False, indent=2, default=str), encoding="utf-8"
            )
    (salida / "estado_final.json").write_text(
        json.dumps(final, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    # M4b: los modelos en XMI y sus diagramas UML, junto a los JSON.
    from services.mda.salidas import archivos_de_modelos

    for nombre, contenido in archivos_de_modelos(final).items():
        (salida / nombre).write_text(contenido, encoding="utf-8", newline="\n")
