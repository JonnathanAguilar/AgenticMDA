"""Autenticación por token Bearer y hash de contraseñas."""

import hashlib
import hmac
import secrets
from datetime import timedelta

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import ahora_utc, settings
from .database import get_db
from .models import Usuario

_ITERACIONES = 260_000
_ALGORITMO = "HS256"

bearer_scheme = HTTPBearer(
    auto_error=False,
    description="Token obtenido en /auth/registro o /auth/login.",
)


def hashear_password(password: str) -> str:
    sal = secrets.token_bytes(16)
    derivada = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), sal, _ITERACIONES)
    return f"pbkdf2_sha256${_ITERACIONES}${sal.hex()}${derivada.hex()}"


def verificar_password(password: str, almacenado: str) -> bool:
    try:
        algoritmo, iteraciones, sal_hex, hash_hex = almacenado.split("$")
        if algoritmo != "pbkdf2_sha256":
            return False
        derivada = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(sal_hex),
            int(iteraciones),
        )
        return hmac.compare_digest(derivada.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


def crear_token(usuario: Usuario) -> str:
    expira = ahora_utc() + timedelta(minutes=settings.token_expira_minutos)
    payload = {
        "sub": usuario.usuario,
        "nombre": usuario.nombre,
        "iat": ahora_utc(),
        "exp": expira,
    }
    return jwt.encode(payload, settings.secret_key, algorithm=_ALGORITMO)


def _no_autorizado(mensaje: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=mensaje,
        headers={"WWW-Authenticate": "Bearer"},
    )


def obtener_usuario_actual(
    credenciales: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Usuario:
    if credenciales is None or not credenciales.credentials:
        raise _no_autorizado("Debe iniciar sesión. Envíe el encabezado Authorization: Bearer <token>.")
    try:
        payload = jwt.decode(
            credenciales.credentials, settings.secret_key, algorithms=[_ALGORITMO]
        )
    except jwt.ExpiredSignatureError:
        raise _no_autorizado("La sesión expiró. Vuelva a iniciar sesión.")
    except jwt.PyJWTError:
        raise _no_autorizado("Token inválido. Vuelva a iniciar sesión.")

    usuario = db.scalar(select(Usuario).where(Usuario.usuario == payload.get("sub")))
    if usuario is None:
        raise _no_autorizado("La cuenta del token ya no existe.")
    return usuario
