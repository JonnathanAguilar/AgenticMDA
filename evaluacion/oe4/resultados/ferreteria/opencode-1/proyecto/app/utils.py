"""Utilidades numéricas y de fechas usadas en todo el backend."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from .config import ajustes

CENTAVO = Decimal("0.01")
MILESIMA = Decimal("0.001")
CIEN = Decimal("100")
# Límites de las columnas NUMERIC de PostgreSQL.
MAXIMO_MONTO = Decimal("999999999999.99")
MAXIMO_CANTIDAD = Decimal("99999999999.999")


def a_decimal(valor) -> Decimal:
    """Convierte un valor numérico a Decimal de forma segura."""
    if isinstance(valor, Decimal):
        return valor
    return Decimal(str(valor))


def dinero(valor) -> Decimal:
    """Redondea un valor monetario a dos decimales (redondeo comercial)."""
    return a_decimal(valor).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def cantidad(valor) -> Decimal:
    """Redondea una cantidad a tres decimales."""
    return a_decimal(valor).quantize(MILESIMA, rounding=ROUND_HALF_UP)


def ahora_local() -> datetime:
    """Fecha y hora local del negocio, como datetime sin zona horaria."""
    return (
        datetime.now(timezone.utc) + timedelta(hours=ajustes.tz_offset_horas)
    ).replace(tzinfo=None)


def hoy_local() -> date:
    return ahora_local().date()


def normalizar_fecha(valor: datetime | None) -> datetime:
    """Convierte una fecha/hora recibida a la hora local sin zona horaria."""
    if valor is None:
        return ahora_local()
    if valor.tzinfo is not None:
        return (
            valor.astimezone(timezone.utc)
            + timedelta(hours=ajustes.tz_offset_horas)
        ).replace(tzinfo=None)
    return valor


def inicio_dia(fecha: date) -> datetime:
    return datetime(year=fecha.year, month=fecha.month, day=fecha.day)


def fin_dia(fecha: date) -> datetime:
    return inicio_dia(fecha) + timedelta(days=1)


def rango_mes(anio: int, mes: int) -> tuple[date, date]:
    """Devuelve el primer día del mes y el primer día del mes siguiente."""
    inicio = date(anio, mes, 1)
    if mes == 12:
        fin = date(anio + 1, 1, 1)
    else:
        fin = date(anio, mes + 1, 1)
    return inicio, fin


def redondear_2(valor: Decimal) -> float:
    return float(dinero(valor))
