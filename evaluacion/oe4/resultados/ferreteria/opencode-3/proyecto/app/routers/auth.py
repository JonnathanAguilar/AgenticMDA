"""Autenticación y creación del primer usuario."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import obtener_usuario_actual
from ..models import Usuario
from ..schemas import LoginRequest, TokenOut, UsuarioCreate, UsuarioOut
from ..security import crear_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["Autenticación"])


def _autenticar(db: Session, usuario: str, password: str) -> TokenOut:
    cuenta = db.scalar(select(Usuario).where(Usuario.usuario == usuario.strip()))
    if cuenta is None or not verify_password(password, cuenta.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenOut(access_token=crear_token(cuenta.id), usuario=UsuarioOut.model_validate(cuenta))


@router.post(
    "/registro",
    response_model=UsuarioOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear la primera cuenta",
    description=(
        "Solo funciona cuando la base de datos no tiene ninguna cuenta. "
        "Después de crear la primera, las demás se crean en POST /usuarios con token."
    ),
)
def registrar_primer_usuario(payload: UsuarioCreate, db: Session = Depends(get_db)) -> Usuario:
    total = db.scalar(select(func.count(Usuario.id))) or 0
    if total > 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ya existe una cuenta. Inicie sesión y cree nuevos usuarios en POST /usuarios",
        )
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


@router.post(
    "/login",
    response_model=TokenOut,
    summary="Iniciar sesión (JSON)",
    description="Devuelve un token que debe enviarse como `Authorization: Bearer <token>`.",
)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenOut:
    return _autenticar(db, payload.usuario, payload.password)


@router.post(
    "/token",
    response_model=TokenOut,
    summary="Iniciar sesión (formulario OAuth2)",
    description="Variante para el botón Authorize de Swagger. Use `username` y `password`.",
)
def login_form(
    form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)
) -> TokenOut:
    return _autenticar(db, form.username, form.password)


@router.get("/me", response_model=UsuarioOut, summary="Datos de la cuenta autenticada")
def me(usuario: Usuario = Depends(obtener_usuario_actual)) -> Usuario:
    return usuario
