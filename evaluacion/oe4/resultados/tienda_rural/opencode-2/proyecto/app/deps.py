"""Dependencias compartidas por los endpoints."""

from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import User
from .security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False, description="Token obtenido en /auth/login")


def _unauthorized(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=message,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise _unauthorized("Debe iniciar sesión con un token Bearer.")

    user_id = decode_access_token(credentials.credentials)
    if user_id is None:
        raise _unauthorized("Token inválido o expirado.")

    user = db.get(User, user_id)
    if user is None:
        raise _unauthorized("Token inválido o expirado.")

    return user
