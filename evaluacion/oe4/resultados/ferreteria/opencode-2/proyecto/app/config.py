"""Configuración de la aplicación de ferretería."""

import os
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    ZONA_HORARIA = ZoneInfo(os.getenv("ZONA_HORARIA", "America/Guayaquil"))
except ZoneInfoNotFoundError:  # sistemas sin base de zonas horarias
    ZONA_HORARIA = timezone(timedelta(hours=-5))


class Settings:
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/app",
    )
    secret_key: str = os.getenv("SECRET_KEY", "ferreteria-secreto-local-cambiar-en-produccion")
    token_expira_minutos: int = int(os.getenv("TOKEN_EXPIRA_MINUTOS", "720"))

    # Datos del emisor usados en el comprobante electrónico simulado.
    emisor_razon_social: str = os.getenv("EMISOR_RAZON_SOCIAL", "FERRETERIA")
    emisor_ruc: str = os.getenv("EMISOR_RUC", "9999999999999")
    emisor_direccion: str = os.getenv("EMISOR_DIRECCION", "S/N")
    emisor_ambiente: str = os.getenv("EMISOR_AMBIENTE", "1")


settings = Settings()


def hoy_local() -> date:
    """Fecha actual en la zona horaria del local."""
    return datetime.now(ZONA_HORARIA).date()


def ahora_utc() -> datetime:
    """Momento actual con zona horaria UTC."""
    return datetime.now(timezone.utc)
