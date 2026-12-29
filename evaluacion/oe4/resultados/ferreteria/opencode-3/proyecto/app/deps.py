"""Dependencias de autenticación."""
from __future__ import annotations

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import Usuario
from .security import leer_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)

CREDENCIALES_INVALIDAS = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="No autenticado o token inválido",
    headers={"WWW-Authenticate": "Bearer"},
)


def obtener_usuario_actual(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Usuario:
    if not token:
        raise CREDENCIALES_INVALIDAS
    try:
        usuario_id = leer_token(token)
    except (jwt.PyJWTError, KeyError, ValueError):
        raise CREDENCIALES_INVALIDAS
    usuario = db.get(Usuario, usuario_id)
    if usuario is None:
        raise CREDENCIALES_INVALIDAS
    return usuario
