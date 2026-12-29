"""Inicio de sesión y creación de la primera cuenta."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Usuario
from ..schemas import CredencialesIn, RegistroIn, TokenOut, UsuarioOut
from ..security import (
    crear_token,
    hashear_password,
    obtener_usuario_actual,
    verificar_password,
)

router = APIRouter(prefix="/auth", tags=["Autenticación"])


def _respuesta_token(usuario: Usuario) -> TokenOut:
    return TokenOut(
        access_token=crear_token(usuario),
        usuario=UsuarioOut.model_validate(usuario),
    )


@router.post(
    "/registro",
    response_model=TokenOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear la primera cuenta del sistema",
    description=(
        "Solo funciona cuando no existe ninguna cuenta. Devuelve el token Bearer "
        "para usar la API de inmediato."
    ),
    responses={403: {"description": "Ya existe al menos una cuenta."}},
)
def registrar_primera_cuenta(datos: RegistroIn, db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(Usuario)) or 0
    if total > 0:
        raise HTTPException(
            status_code=403,
            detail=(
                "Ya existe al menos una cuenta. Inicie sesión o pida al dueño que "
                "cree el usuario desde /usuarios."
            ),
        )

    usuario = Usuario(
        usuario=datos.usuario.lower(),
        nombre=datos.nombre,
        password_hash=hashear_password(datos.password),
    )
    db.add(usuario)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ese nombre de usuario ya está en uso.")
    db.refresh(usuario)
    return _respuesta_token(usuario)


@router.post(
    "/login",
    response_model=TokenOut,
    summary="Iniciar sesión",
    responses={401: {"description": "Usuario o contraseña incorrectos."}},
)
def iniciar_sesion(datos: CredencialesIn, db: Session = Depends(get_db)):
    usuario = db.scalar(
        select(Usuario).where(func.lower(Usuario.usuario) == datos.usuario.lower())
    )
    if usuario is None or not verificar_password(datos.password, usuario.password_hash):
        raise HTTPException(
            status_code=401,
            detail="Usuario o contraseña incorrectos.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _respuesta_token(usuario)


@router.get(
    "/me",
    response_model=UsuarioOut,
    summary="Datos de la cuenta autenticada",
)
def mi_usuario(usuario: Usuario = Depends(obtener_usuario_actual)):
    return usuario
