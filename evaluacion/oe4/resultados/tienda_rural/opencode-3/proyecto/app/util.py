"""Utilidades numéricas y de fechas usadas por las reglas de negocio."""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from .config import ZONA_HORARIA

CENTAVOS = Decimal("0.01")
MILESIMA = Decimal("0.001")


def dinero(valor: Decimal | int | float | str) -> Decimal:
    """Redondea a centavos (mitad hacia arriba)."""
    if not isinstance(valor, Decimal):
        valor = Decimal(str(valor))
    return valor.quantize(CENTAVOS, rounding=ROUND_HALF_UP)


def cantidad(valor: Decimal | int | float | str) -> Decimal:
    """Redondea la cantidad a milésimas (media libra = 0.5)."""
    if not isinstance(valor, Decimal):
        valor = Decimal(str(valor))
    return valor.quantize(MILESIMA, rounding=ROUND_HALF_UP)


def rango_mes(anio: int, mes: int) -> tuple[datetime, datetime]:
    """Devuelve [inicio, fin) en UTC para un mes del calendario local del negocio."""
    inicio_local = datetime(anio, mes, 1, tzinfo=ZONA_HORARIA)
    if mes == 12:
        fin_local = datetime(anio + 1, 1, 1, tzinfo=ZONA_HORARIA)
    else:
        fin_local = datetime(anio, mes + 1, 1, tzinfo=ZONA_HORARIA)
    return inicio_local.astimezone(timezone.utc), fin_local.astimezone(timezone.utc)


def rango_dia_local(desde: date, hasta: date) -> tuple[datetime, datetime]:
    """Convierte un rango de fechas locales (inclusivo) a instantes UTC [inicio, fin)."""
    inicio = datetime.combine(desde, time.min, tzinfo=ZONA_HORARIA)
    fin = datetime.combine(hasta + timedelta(days=1), time.min, tzinfo=ZONA_HORARIA)
    return inicio.astimezone(timezone.utc), fin.astimezone(timezone.utc)
