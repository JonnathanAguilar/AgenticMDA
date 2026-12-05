"""Administración de las cuentas de la tienda. Todos los usuarios tienen los mismos permisos."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import usuario_actual
from ..models import Usuario
from ..schemas import RegistroIn, UsuarioOut
from ..security import hash_password

router = APIRouter(
    prefix="/usuarios",
    tags=["Usuarios"],
    dependencies=[Depends(usuario_actual)],
)


class UsuarioUpdateIn(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=120)
    password: str | None = Field(default=None, min_length=1, max_length=128)
    activo: bool | None = None


@router.get("", response_model=list[UsuarioOut], summary="Listar cuentas")
def listar_usuarios(db: Session = Depends(get_db)) -> list[UsuarioOut]:
    usuarios = db.scalars(select(Usuario).order_by(Usuario.id)).all()
    return [UsuarioOut.model_validate(u) for u in usuarios]


@router.post(
    "",
    response_model=UsuarioOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una cuenta adicional",
    description="Requiere estar autenticado. Sirve para dar acceso a las otras personas de la tienda.",
)
def crear_usuario(datos: RegistroIn, db: Session = Depends(get_db)) -> UsuarioOut:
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
    return UsuarioOut.model_validate(usuario)


@router.patch(
    "/{usuario_id}",
    response_model=UsuarioOut,
    summary="Actualizar nombre, contraseña o estado de una cuenta",
)
def actualizar_usuario(
    usuario_id: int,
    datos: UsuarioUpdateIn,
    db: Session = Depends(get_db),
    actual: Usuario = Depends(usuario_actual),
) -> UsuarioOut:
    usuario = db.get(Usuario, usuario_id)
    if usuario is None:
        raise HTTPException(status_code=404, detail="La cuenta no existe.")

    cambios = datos.model_dump(exclude_unset=True)
    if cambios.get("activo") is False:
        if usuario_id == actual.id:
            raise HTTPException(
                status_code=400,
                detail="No puede desactivar la cuenta con la que está trabajando.",
            )
        activos = db.scalar(
            select(func.count(Usuario.id)).where(Usuario.activo.is_(True))
        ) or 0
        if activos <= 1:
            raise HTTPException(
                status_code=400,
                detail="No puede desactivar la última cuenta activa.",
            )
    if "nombre" in cambios and cambios["nombre"] is not None:
        usuario.nombre = cambios["nombre"].strip()
    if "password" in cambios and cambios["password"] is not None:
        usuario.password_hash = hash_password(cambios["password"])
    if "activo" in cambios and cambios["activo"] is not None:
        usuario.activo = cambios["activo"]
    db.commit()
    db.refresh(usuario)
    return UsuarioOut.model_validate(usuario)
