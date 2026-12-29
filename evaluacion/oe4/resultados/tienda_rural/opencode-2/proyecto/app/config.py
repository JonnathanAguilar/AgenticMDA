"""Configuración de la aplicación."""

import os
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

# Base de datos. En docker-compose se inyecta la URL de PostgreSQL.
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/app",
)

# Seguridad / JWT
JWT_SECRET = os.getenv(
    "JWT_SECRET",
    "reina-del-cisne-cambie-esta-clave-en-produccion-2026",
)
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "720"))

# Zona horaria del negocio (Ecuador)
try:
    APP_TIMEZONE = ZoneInfo(os.getenv("APP_TIMEZONE", "America/Guayaquil"))
except Exception:  # pragma: no cover - configuración inválida
    APP_TIMEZONE = ZoneInfo("UTC")

TWOPLACES = Decimal("0.01")
THREEPLACES = Decimal("0.001")


def now_local() -> datetime:
    """Fecha y hora actual en la zona horaria del negocio."""
    return datetime.now(APP_TIMEZONE)


def today_local() -> date:
    return now_local().date()


def money(value: Decimal) -> Decimal:
    """Redondea un valor monetario a dos decimales."""
    return Decimal(value).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def quantity(value: Decimal) -> Decimal:
    """Normaliza una cantidad a tres decimales."""
    return Decimal(value).quantize(THREEPLACES, rounding=ROUND_HALF_UP)


def month_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    """Primer instante del mes y primer instante del mes siguiente."""
    start = datetime(year, month, 1, tzinfo=APP_TIMEZONE)
    if month == 12:
        end = datetime(year + 1, 1, 1, tzinfo=APP_TIMEZONE)
    else:
        end = datetime(year, month + 1, 1, tzinfo=APP_TIMEZONE)
    return start, end
