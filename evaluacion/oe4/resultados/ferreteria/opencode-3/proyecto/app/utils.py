"""Utilidades comunes de fechas y redondeo monetario."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

# Zona horaria del negocio (Ecuador, UTC-5, sin horario de verano).
ZONA_LOCAL = timezone(timedelta(hours=-5))

CENTAVO = Decimal("0.01")
MILESIMA = Decimal("0.001")


def ahora_local() -> datetime:
    return datetime.now(ZONA_LOCAL)


def hoy_local() -> date:
    return ahora_local().date()


def dec(valor: object) -> Decimal:
    """Convierte números, cadenas y Decimal a Decimal sin errores binarios."""
    if isinstance(valor, Decimal):
        return valor
    return Decimal(str(valor))


def monto(valor: object) -> Decimal:
    """Redondea un valor monetario a dos decimales (medio hacia arriba)."""
    return dec(valor).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def cantidad(valor: object) -> Decimal:
    """Redondea una cantidad a tres decimales (medio hacia arriba)."""
    return dec(valor).quantize(MILESIMA, rounding=ROUND_HALF_UP)
