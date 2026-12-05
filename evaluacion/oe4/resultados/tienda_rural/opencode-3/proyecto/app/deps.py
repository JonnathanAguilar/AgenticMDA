"""Dependencias comunes: sesión de base de datos y usuario autenticado."""

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import Usuario
from .security import decodificar_token

_bearer = HTTPBearer(auto_error=False, description="Token obtenido en /auth/login")


def usuario_actual(
    credenciales: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Usuario:
    if credenciales is None or credenciales.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Debe iniciar sesión. Envíe el encabezado Authorization: Bearer <token>.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    usuario_id = decodificar_token(credenciales.credentials)
    if usuario_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="El token no es válido o ha vencido.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    usuario = db.get(Usuario, usuario_id)
    if usuario is None or not usuario.activo:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="La cuenta no existe o está desactivada.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return usuario
