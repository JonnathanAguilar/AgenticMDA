"""Utilidades numéricas."""

from decimal import Decimal, ROUND_HALF_UP


def a_decimal(valor) -> Decimal:
    if isinstance(valor, Decimal):
        return valor
    return Decimal(str(valor))


def dinero(valor) -> Decimal:
    """Redondea un importe a dos decimales (centavos)."""
    return a_decimal(valor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def cantidad(valor) -> Decimal:
    """Redondea una cantidad a tres decimales."""
    return a_decimal(valor).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
