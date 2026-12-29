"""Creación y consulta de las cuentas del local."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Usuario
from ..schemas import UsuarioIn, UsuarioOut
from ..security import hashear_password, obtener_usuario_actual

router = APIRouter(
    prefix="/usuarios",
    tags=["Usuarios"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.get("", response_model=list[UsuarioOut], summary="Listar cuentas")
def listar_usuarios(db: Session = Depends(get_db)):
    return db.execute(select(Usuario).order_by(Usuario.id)).scalars().all()


@router.post(
    "",
    response_model=UsuarioOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una cuenta adicional",
    responses={409: {"description": "El nombre de usuario ya existe."}},
)
def crear_usuario(datos: UsuarioIn, db: Session = Depends(get_db)):
    existente = db.scalar(
        select(Usuario).where(func.lower(Usuario.usuario) == datos.usuario.lower())
    )
    if existente is not None:
        raise HTTPException(status_code=409, detail="Ese nombre de usuario ya está en uso.")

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
    return usuario
