"""Configuración de la aplicación, tomada de variables de entorno."""

import os
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DATABASE_URL: str = os.getenv(
    "DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/app"
).strip()

# Permite usar URLs estilo postgresql:// con el driver psycopg 3.
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

SECRET_KEY: str = os.getenv(
    "SECRET_KEY", "reina-del-cisne-clave-local-cambiar-en-produccion"
)
ALGORITHM: str = "HS256"
TOKEN_MINUTOS: int = int(os.getenv("TOKEN_MINUTOS", "720"))

ZONA_HORARIA_NOMBRE: str = os.getenv("ZONA_HORARIA", "America/Guayaquil")
try:
    ZONA_HORARIA: ZoneInfo = ZoneInfo(ZONA_HORARIA_NOMBRE)
except ZoneInfoNotFoundError:  # pragma: no cover - entorno sin tzdata
    ZONA_HORARIA = ZoneInfo("UTC")
