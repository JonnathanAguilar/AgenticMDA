"""Registro de la primera cuenta e inicio de sesión."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import usuario_actual
from ..models import Usuario
from ..schemas import LoginIn, RegistroIn, TokenOut, UsuarioCreadoOut, UsuarioOut
from ..security import crear_token, decodificar_token, hash_password, verificar_password

router = APIRouter(prefix="/auth", tags=["Autenticación"])


def _usuario_del_encabezado(request: Request, db: Session) -> Usuario | None:
    encabezado = request.headers.get("Authorization", "")
    if not encabezado.lower().startswith("bearer "):
        return None
    usuario_id = decodificar_token(encabezado[7:].strip())
    if usuario_id is None:
        return None
    usuario = db.get(Usuario, usuario_id)
    if usuario is None or not usuario.activo:
        return None
    return usuario


def _crear_usuario(datos: RegistroIn, db: Session) -> Usuario:
    existente = db.scalar(select(Usuario).where(Usuario.usuario == datos.usuario))
    if existente is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"El usuario '{datos.usuario}' ya existe.",
        )
    usuario = Usuario(
        nombre=datos.nombre,
        usuario=datos.usuario,
        password_hash=hash_password(datos.password),
    )
    db.add(usuario)
    db.commit()
    db.refresh(usuario)
    return usuario


@router.post(
    "/registro",
    response_model=UsuarioCreadoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear la primera cuenta",
    description=(
        "Cuando la base está vacía, este endpoint es público y permite crear la primera cuenta "
        "del negocio. Si ya existen cuentas, exige el encabezado `Authorization: Bearer <token>` "
        "para crear cuentas adicionales (todos los usuarios tienen los mismos permisos)."
    ),
)
def registro(
    datos: RegistroIn,
    request: Request,
    db: Session = Depends(get_db),
) -> UsuarioCreadoOut:
    total = db.scalar(select(func.count(Usuario.id))) or 0
    autenticado = _usuario_del_encabezado(request, db)
    if total > 0 and autenticado is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                "Ya existen cuentas. Inicie sesión y envíe el token para crear otra cuenta."
            ),
            headers={"WWW-Authenticate": "Bearer"},
        )
    usuario = _crear_usuario(datos, db)
    return UsuarioCreadoOut(
        access_token=crear_token(usuario.id),
        usuario=UsuarioOut.model_validate(usuario),
        mensaje="Cuenta creada correctamente.",
    )


@router.post(
    "/login",
    response_model=TokenOut,
    summary="Iniciar sesión",
    description="Valida el usuario y la contraseña y devuelve el token Bearer para las demás peticiones.",
)
def login(datos: LoginIn, db: Session = Depends(get_db)) -> TokenOut:
    usuario = db.scalar(
        select(Usuario).where(Usuario.usuario == datos.usuario.strip().lower())
    )
    if usuario is None or not usuario.activo or not verificar_password(
        datos.password, usuario.password_hash
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenOut(
        access_token=crear_token(usuario.id),
        usuario=UsuarioOut.model_validate(usuario),
    )


@router.get(
    "/me",
    response_model=UsuarioOut,
    summary="Datos de la cuenta autenticada",
)
def yo(usuario: Usuario = Depends(usuario_actual)) -> UsuarioOut:
    return UsuarioOut.model_validate(usuario)
