"""Configuración de la aplicación.

Todo se lee de variables de entorno para que el contenedor sea configurable sin
tocar el código. Los valores por defecto coinciden con docker-compose.yml.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

APP_NAME = "Reina del Cisne - API"
APP_VERSION = "1.0.0"
APP_DESCRIPTION = """
API del sistema de inventario, compras, ventas y reportes de la tienda
**Reina del Cisne**.

Reglas incluidas en el diseño:

* Todos los usuarios tienen los mismos permisos.
* Solo se vende en efectivo; no existe crédito ni fiado.
* No existen descuentos: el total es la suma de los precios de venta.
* Los impuestos (si aplican) ya están incluidos en el precio; no se suman aparte.
* Nunca se vende más de la existencia disponible.
* Las cantidades aceptan decimales (por ejemplo media libra o 1,5 kilos).
* Las devoluciones regresan el producto al inventario y descuentan la ganancia.
* La ganancia se calcula con el precio de compra vigente al momento de la venta.
* Un producto está por agotarse cuando su existencia es de 3 o menos.

La primera cuenta se crea con `POST /auth/setup`. Después, todas las peticiones
protegidas usan `Authorization: Bearer <token>`.
"""

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@db:5432/app",
)

TIMEZONE_NAME = os.getenv("TIMEZONE", "America/Guayaquil")
try:
    LOCAL_TZ = ZoneInfo(TIMEZONE_NAME)
except (ZoneInfoNotFoundError, ValueError):  # pragma: no cover - configuración inválida
    TIMEZONE_NAME = "UTC"
    LOCAL_TZ = timezone.utc

TOKEN_EXPIRES_DAYS = int(os.getenv("TOKEN_EXPIRES_DAYS", "30"))
PASSWORD_ITERATIONS = int(os.getenv("PASSWORD_ITERATIONS", "260000"))
LOW_STOCK_THRESHOLD = 3


def utcnow() -> datetime:
    """Momento actual, con zona horaria UTC."""
    return datetime.now(timezone.utc)


def local_today() -> date:
    """Fecha comercial de la tienda (Ecuador por defecto)."""
    return datetime.now(LOCAL_TZ).date()
