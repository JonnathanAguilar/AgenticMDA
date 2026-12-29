"""Configuración del backend, tomada de variables de entorno."""

from __future__ import annotations

import os


def _texto(nombre: str, defecto: str) -> str:
    valor = os.getenv(nombre)
    if valor is None or not valor.strip():
        return defecto
    return valor.strip()


def _entero(nombre: str, defecto: int) -> int:
    valor = os.getenv(nombre)
    if valor is None or not valor.strip():
        return defecto
    try:
        return int(valor)
    except ValueError:
        return defecto


class Ajustes:
    """Ajustes de la aplicación."""

    def __init__(self) -> None:
        self.database_url: str = _texto(
            "DATABASE_URL", "postgresql+psycopg://postgres:postgres@db:5432/app"
        )
        self.secret_key: str = _texto(
            "SECRET_KEY", "ferreteria-clave-secreta-cambiar-en-produccion"
        )
        self.token_minutos: int = _entero("TOKEN_MINUTOS", 720)
        self.tz_offset_horas: int = _entero("TZ_OFFSET_HORAS", -5)
        self.empresa_nombre: str = _texto("EMPRESA_NOMBRE", "Ferretería")
        self.empresa_ruc: str = _texto("EMPRESA_RUC", "9999999999999")
        self.empresa_direccion: str = _texto(
            "EMPRESA_DIRECCION", "Dirección del local"
        )
        self.empresa_obligado_contabilidad: str = _texto(
            "EMPRESA_OBLIGADO_CONTABILIDAD", "NO"
        )

    @property
    def secreto_es_generico(self) -> bool:
        return self.secret_key.startswith("ferreteria-clave-secreta")


ajustes = Ajustes()
