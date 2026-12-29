"""Dependencias compartidas: sesión, autenticación y errores de negocio."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from .config import utcnow
from .database import get_db
from .models import AuthToken, User
from .security import token_digest

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)


class BusinessError(Exception):
    """Error esperado por una regla del negocio (siempre se responde 4xx)."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass
class AuthContext:
    user: User
    token: AuthToken


def _unauthorized(detail: str = "Token inválido o vencido.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_auth_context(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> AuthContext:
    if not token:
        raise _unauthorized("Debe iniciar sesión. Envíe Authorization: Bearer <token>.")
    row = db.scalar(
        select(AuthToken)
        .options(joinedload(AuthToken.user))
        .where(AuthToken.token_hash == token_digest(token))
    )
    if row is None:
        raise _unauthorized()
    if row.expires_at <= utcnow():
        raise _unauthorized("La sesión venció. Vuelva a iniciar sesión.")
    if not row.user.is_active:
        raise _unauthorized("La cuenta está desactivada.")
    return AuthContext(user=row.user, token=row)


def get_current_user(context: AuthContext = Depends(get_auth_context)) -> User:
    return context.user
