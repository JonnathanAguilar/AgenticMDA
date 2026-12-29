"""Endpoints de proveedores."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import usuario_actual
from ..errors import ErrorNegocio
from ..models import Proveedor
from ..schemas import ProveedorCreate, ProveedorOut, ProveedorUpdate

router = APIRouter(
    prefix="/proveedores",
    tags=["Proveedores"],
    dependencies=[Depends(usuario_actual)],
)


@router.post(
    "",
    response_model=ProveedorOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra un proveedor",
    description="Del proveedor solo se guarda el nombre.",
    responses={409: {"description": "El proveedor ya existe."}},
)
def crear_proveedor(
    datos: ProveedorCreate, db: Session = Depends(get_db)
) -> Proveedor:
    nombre = datos.nombre.strip()
    if not nombre:
        raise ErrorNegocio("El nombre del proveedor es obligatorio.", 422)
    existente = db.scalar(
        select(Proveedor).where(func.lower(Proveedor.nombre) == nombre.lower())
    )
    if existente is not None:
        raise ErrorNegocio(
            f"El proveedor '{existente.nombre}' ya está registrado.", 409
        )

    proveedor = Proveedor(nombre=nombre)
    db.add(proveedor)
    db.commit()
    db.refresh(proveedor)
    return proveedor


@router.get(
    "",
    response_model=list[ProveedorOut],
    summary="Lista los proveedores",
)
def listar_proveedores(
    q: Optional[str] = Query(default=None, description="Busca por nombre."),
    db: Session = Depends(get_db),
) -> list[Proveedor]:
    consulta = select(Proveedor).order_by(Proveedor.nombre)
    if q and q.strip():
        consulta = consulta.where(
            Proveedor.nombre.ilike(f"%{q.strip()}%")
        )
    return list(db.scalars(consulta).all())


@router.get(
    "/{proveedor_id}",
    response_model=ProveedorOut,
    summary="Consulta un proveedor",
)
def obtener_proveedor(
    proveedor_id: int, db: Session = Depends(get_db)
) -> Proveedor:
    proveedor = db.get(Proveedor, proveedor_id)
    if proveedor is None:
        raise ErrorNegocio("No se encontró el proveedor.", 404)
    return proveedor


@router.patch(
    "/{proveedor_id}",
    response_model=ProveedorOut,
    summary="Cambia el nombre de un proveedor",
    responses={409: {"description": "Ya existe otro proveedor con ese nombre."}},
)
def actualizar_proveedor(
    proveedor_id: int,
    datos: ProveedorUpdate,
    db: Session = Depends(get_db),
) -> Proveedor:
    proveedor = db.get(Proveedor, proveedor_id)
    if proveedor is None:
        raise ErrorNegocio("No se encontró el proveedor.", 404)

    cambios = datos.model_dump(exclude_unset=True)
    if "nombre" in cambios and cambios["nombre"] is not None:
        nombre = cambios["nombre"].strip()
        if not nombre:
            raise ErrorNegocio("El nombre del proveedor no puede estar vacío.", 422)
        duplicado = db.scalar(
            select(Proveedor).where(
                func.lower(Proveedor.nombre) == nombre.lower(),
                Proveedor.id != proveedor.id,
            )
        )
        if duplicado is not None:
            raise ErrorNegocio(
                f"Ya existe el proveedor '{duplicado.nombre}'.", 409
            )
        proveedor.nombre = nombre

    db.commit()
    db.refresh(proveedor)
    return proveedor


@router.delete(
    "/{proveedor_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Elimina un proveedor sin compras registradas",
    responses={
        409: {"description": "El proveedor tiene compras registradas."}
    },
)
def eliminar_proveedor(
    proveedor_id: int, db: Session = Depends(get_db)
) -> Response:
    proveedor = db.get(Proveedor, proveedor_id)
    if proveedor is None:
        raise ErrorNegocio("No se encontró el proveedor.", 404)
    if proveedor.compras:
        raise ErrorNegocio(
            "No se puede eliminar el proveedor porque tiene compras registradas.",
            409,
        )
    db.delete(proveedor)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
