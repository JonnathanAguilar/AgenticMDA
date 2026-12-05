"""Endpoints de autenticación y usuarios del local."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import usuario_actual
from ..errors import ErrorNegocio
from ..models import Usuario
from ..schemas import (
    EstadoInicialOut,
    LoginIn,
    TokenOut,
    UsuarioCreate,
    UsuarioOut,
)
from ..security import crear_token, hash_password, verificar_password

router = APIRouter(prefix="/auth", tags=["Autenticación"])


@router.get(
    "/estado",
    response_model=EstadoInicialOut,
    summary="Indica si hace falta crear la primera cuenta",
)
def estado_inicial(db: Session = Depends(get_db)) -> EstadoInicialOut:
    total = db.scalar(select(func.count(Usuario.id))) or 0
    return EstadoInicialOut(
        requiere_registro_inicial=total == 0,
        usuarios_registrados=int(total),
    )


@router.post(
    "/registro-inicial",
    response_model=TokenOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crea la primera cuenta del negocio",
    description=(
        "Solo funciona cuando no existe ninguna cuenta. Devuelve el token de "
        "sesión para empezar a usar la API. El dueño y sus hijos usan cuentas "
        "separadas con las mismas actividades."
    ),
    responses={409: {"description": "Ya existe una cuenta registrada."}},
)
def registro_inicial(
    datos: UsuarioCreate, db: Session = Depends(get_db)
) -> TokenOut:
    total = db.scalar(select(func.count(Usuario.id))) or 0
    if total > 0:
        raise ErrorNegocio(
            "Ya existe al menos una cuenta. Inicia sesión en /auth/login.", 409
        )

    email = str(datos.email).strip().lower()
    existente = db.scalar(
        select(Usuario).where(func.lower(Usuario.email) == email)
    )
    if existente is not None:
        raise ErrorNegocio("Ese correo ya está registrado.", 409)

    usuario = Usuario(
        nombre=datos.nombre.strip(),
        email=email,
        password_hash=hash_password(datos.password),
    )
    db.add(usuario)
    db.commit()
    db.refresh(usuario)

    token, segundos = crear_token(usuario.id)
    return TokenOut(
        access_token=token,
        expira_en_segundos=segundos,
        usuario=UsuarioOut.model_validate(usuario),
    )


@router.post(
    "/login",
    response_model=TokenOut,
    summary="Inicia sesión y devuelve el token",
    responses={401: {"description": "Correo o contraseña incorrectos."}},
)
def login(datos: LoginIn, db: Session = Depends(get_db)) -> TokenOut:
    email = str(datos.email).strip().lower()
    usuario = db.scalar(select(Usuario).where(func.lower(Usuario.email) == email))
    if usuario is None or not verificar_password(
        datos.password, usuario.password_hash
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Correo o contraseña incorrectos.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token, segundos = crear_token(usuario.id)
    return TokenOut(
        access_token=token,
        expira_en_segundos=segundos,
        usuario=UsuarioOut.model_validate(usuario),
    )


@router.get(
    "/me",
    response_model=UsuarioOut,
    summary="Datos de la cuenta con la sesión actual",
)
def mi_cuenta(usuario: Usuario = Depends(usuario_actual)) -> Usuario:
    return usuario


@router.post(
    "/usuarios",
    response_model=UsuarioOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crea una cuenta para otro integrante del local",
    responses={409: {"description": "El correo ya está registrado."}},
)
def crear_usuario(
    datos: UsuarioCreate,
    db: Session = Depends(get_db),
    _: Usuario = Depends(usuario_actual),
) -> Usuario:
    email = str(datos.email).strip().lower()
    existente = db.scalar(
        select(Usuario).where(func.lower(Usuario.email) == email)
    )
    if existente is not None:
        raise ErrorNegocio("Ese correo ya está registrado.", 409)

    usuario = Usuario(
        nombre=datos.nombre.strip(),
        email=email,
        password_hash=hash_password(datos.password),
    )
    db.add(usuario)
    db.commit()
    db.refresh(usuario)
    return usuario


@router.get(
    "/usuarios",
    response_model=list[UsuarioOut],
    summary="Lista las cuentas del local",
)
def listar_usuarios(
    db: Session = Depends(get_db),
    _: Usuario = Depends(usuario_actual),
) -> list[Usuario]:
    return list(db.scalars(select(Usuario).order_by(Usuario.id)).all())
