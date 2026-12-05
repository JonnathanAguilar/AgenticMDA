"""Seguridad: hash de contraseñas y tokens JWT."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt

from .config import ajustes

ALGORITMO = "HS256"
ITERACIONES = 260_000


def _b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).decode("ascii").rstrip("=")


def _de_b64(texto: str) -> bytes:
    relleno = "=" * (-len(texto) % 4)
    return base64.urlsafe_b64decode(texto + relleno)


def hash_password(password: str) -> str:
    sal = secrets.token_bytes(16)
    derivada = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), sal, ITERACIONES
    )
    return f"pbkdf2_sha256${ITERACIONES}${_b64(sal)}${_b64(derivada)}"


def verificar_password(password: str, hash_guardado: str) -> bool:
    try:
        esquema, iteraciones, sal_b64, hash_b64 = hash_guardado.split("$")
        if esquema != "pbkdf2_sha256":
            return False
        sal = _de_b64(sal_b64)
        esperado = _de_b64(hash_b64)
        calculado = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), sal, int(iteraciones)
        )
        return hmac.compare_digest(calculado, esperado)
    except (ValueError, TypeError):
        return False


def crear_token(usuario_id: int) -> tuple[str, int]:
    """Crea un token JWT y devuelve (token, segundos de vigencia)."""
    segundos = max(1, ajustes.token_minutos) * 60
    ahora = datetime.now(timezone.utc)
    payload = {
        "sub": str(usuario_id),
        "iat": ahora,
        "exp": ahora + timedelta(seconds=segundos),
    }
    token = jwt.encode(payload, ajustes.secret_key, algorithm=ALGORITMO)
    return token, segundos


def decodificar_token(token: str) -> dict:
    return jwt.decode(
        token,
        ajustes.secret_key,
        algorithms=[ALGORITMO],
        options={"require": ["exp", "sub"]},
    )
