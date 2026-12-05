"""Catalogo de modelos de la comparativa y tabla de precios (OE3)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

DIRECTORIO = Path(__file__).resolve().parent
MODELOS = DIRECTORIO / "modelos.json"
PRECIOS = DIRECTORIO / "precios.json"


class PrecioNoDisponible(LookupError):
    """El modelo no tiene precio en la tabla: su costo no se puede calcular."""


@dataclass(frozen=True)
class Modelo:
    nombre: str
    proveedor: str
    modelo: str
    temperatura: float | None
    extra: dict[str, Any] = field(default_factory=dict)

    def construir(self) -> Any:
        """Motor de chat listo para el pipeline. Local: no llama a la API."""
        from config.llm_factory import get_llm

        return get_llm(
            self.proveedor,
            self.modelo,
            self.temperatura,
            sin_temperatura=self.temperatura is None,
            extra=self.extra or None,
        )


@dataclass(frozen=True)
class Precio:
    entrada: float
    salida: float
    cache_lectura: float | None
    fuente: str | None
    fecha: str | None

    def costo(self, tokens: dict[str, int]) -> float:
        """Costo en USD de un registro de tokens."""
        cache = int(tokens.get("cache_read", 0))
        precio_cache = self.cache_lectura if self.cache_lectura is not None else self.entrada
        entrada = max(int(tokens.get("input", 0)) - cache, 0)
        salida = int(tokens.get("output", 0))
        return (entrada * self.entrada + cache * precio_cache + salida * self.salida) / 1_000_000


# Pico de DeepSeek: lunes a viernes, 01-04 y 06-10 UTC (precio doble).
HORAS_PICO = ((1, 4), (6, 10))


def franja_tarifaria(momento: datetime | None = None) -> str:
    """`pico` o `fuera_de_pico` para un instante dado (UTC)."""
    ahora = momento or datetime.now(timezone.utc)
    if ahora.tzinfo is None:
        ahora = ahora.replace(tzinfo=timezone.utc)
    ahora = ahora.astimezone(timezone.utc)
    if ahora.weekday() >= 5:
        return "fuera_de_pico"
    return "pico" if any(a <= ahora.hour < b for a, b in HORAS_PICO) else "fuera_de_pico"


def _leer(ruta: Path) -> dict[str, Any]:
    return json.loads(ruta.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def catalogo() -> dict[str, Modelo]:
    datos = _leer(MODELOS)
    return {
        m["nombre"]: Modelo(
            nombre=m["nombre"],
            proveedor=m["proveedor"],
            modelo=m["modelo"],
            temperatura=m.get("temperatura"),
            extra=m.get("extra") or {},
        )
        for m in datos["modelos"]
    }


def version_modelos() -> int:
    return int(_leer(MODELOS)["version"])


def tabla_de_precios(ruta: Path = PRECIOS) -> dict[str, Any]:
    return _leer(ruta)


def precio(
    nombre: str, tabla: dict[str, Any] | None = None, momento: datetime | None = None
) -> Precio:
    """Precio de un modelo en el instante dado."""
    tabla = tabla or tabla_de_precios()
    fila = tabla["precios"].get(nombre)
    if not fila or fila.get("entrada") is None or fila.get("salida") is None:
        raise PrecioNoDisponible(
            f"Sin precio para '{nombre}' en precios.json (version {tabla.get('version')}). "
            "Completalo con su fuente y fecha antes de costear."
        )
    vigente = fila
    if fila.get("pico") and franja_tarifaria(momento) == "pico":
        vigente = {**fila, **fila["pico"]}
    return Precio(
        entrada=float(vigente["entrada"]),
        salida=float(vigente["salida"]),
        cache_lectura=(
            None if vigente.get("cache_lectura") is None else float(vigente["cache_lectura"])
        ),
        fuente=fila.get("fuente"),
        fecha=fila.get("fecha"),
    )


def costo_o_nada(
    nombre: str,
    tokens: dict[str, int],
    tabla: dict[str, Any] | None = None,
    momento: datetime | None = None,
) -> float | None:
    """Costo en USD, o None si el modelo aun no tiene precio."""
    try:
        return precio(nombre, tabla, momento).costo(tokens)
    except PrecioNoDisponible:
        return None
