"""Cuentas de las personas que usan el sistema (dueño e hijos)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import obtener_usuario_actual
from ..models import Usuario
from ..schemas import UsuarioCreate, UsuarioOut
from ..security import hash_password

router = APIRouter(
    prefix="/usuarios",
    tags=["Usuarios"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.get("", response_model=list[UsuarioOut], summary="Listar cuentas")
def listar_usuarios(db: Session = Depends(get_db)) -> list[Usuario]:
    return list(db.scalars(select(Usuario).order_by(Usuario.id)))


@router.post(
    "",
    response_model=UsuarioOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una cuenta adicional",
)
def crear_usuario(payload: UsuarioCreate, db: Session = Depends(get_db)) -> Usuario:
    if db.scalar(select(Usuario).where(Usuario.usuario == payload.usuario.strip())):
        raise HTTPException(status_code=409, detail="El nombre de usuario ya está en uso")
    cuenta = Usuario(
        nombre=payload.nombre.strip(),
        usuario=payload.usuario.strip(),
        password_hash=hash_password(payload.password),
    )
    db.add(cuenta)
    db.commit()
    db.refresh(cuenta)
    return cuenta
