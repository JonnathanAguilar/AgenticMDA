"""Configuración general de la aplicación."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Variables de entorno soportadas por la API."""

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/app"
    secret_key: str = "ferreteria-clave-local-cambiar-en-produccion"
    access_token_expire_minutes: int = 60 * 24 * 7
    app_name: str = "API Ferretería"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
