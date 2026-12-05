"""Proveedores (solo se registra el nombre)."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Compra, Proveedor
from ..schemas import ProveedorIn, ProveedorOut
from ..security import obtener_usuario_actual

router = APIRouter(
    prefix="/proveedores",
    tags=["Proveedores"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.get("", response_model=list[ProveedorOut], summary="Listar proveedores")
def listar_proveedores(
    buscar: str | None = None, db: Session = Depends(get_db)
):
    consulta = select(Proveedor).order_by(Proveedor.nombre)
    if buscar:
        consulta = consulta.where(Proveedor.nombre.ilike(f"%{buscar.strip()}%"))
    return db.execute(consulta).scalars().all()


@router.post(
    "",
    response_model=ProveedorOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un proveedor",
    responses={409: {"description": "Ya existe un proveedor con ese nombre."}},
)
def crear_proveedor(datos: ProveedorIn, db: Session = Depends(get_db)):
    existente = db.scalar(
        select(Proveedor).where(
            func.lower(Proveedor.nombre) == datos.nombre.lower()
        )
    )
    if existente is not None:
        raise HTTPException(
            status_code=409, detail="Ya existe un proveedor con ese nombre."
        )

    proveedor = Proveedor(nombre=datos.nombre)
    db.add(proveedor)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Ya existe un proveedor con ese nombre."
        )
    db.refresh(proveedor)
    return proveedor


@router.get("/{proveedor_id}", response_model=ProveedorOut, summary="Consultar proveedor")
def obtener_proveedor(proveedor_id: int, db: Session = Depends(get_db)):
    proveedor = db.get(Proveedor, proveedor_id)
    if proveedor is None:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado.")
    return proveedor


@router.put("/{proveedor_id}", response_model=ProveedorOut, summary="Corregir proveedor")
def actualizar_proveedor(
    proveedor_id: int, datos: ProveedorIn, db: Session = Depends(get_db)
):
    proveedor = db.get(Proveedor, proveedor_id)
    if proveedor is None:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado.")

    existente = db.scalar(
        select(Proveedor).where(
            func.lower(Proveedor.nombre) == datos.nombre.lower(),
            Proveedor.id != proveedor_id,
        )
    )
    if existente is not None:
        raise HTTPException(
            status_code=409, detail="Ya existe un proveedor con ese nombre."
        )

    proveedor.nombre = datos.nombre
    db.commit()
    db.refresh(proveedor)
    return proveedor


@router.delete(
    "/{proveedor_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar un proveedor sin compras",
    responses={409: {"description": "El proveedor tiene compras registradas."}},
)
def eliminar_proveedor(proveedor_id: int, db: Session = Depends(get_db)):
    proveedor = db.get(Proveedor, proveedor_id)
    if proveedor is None:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado.")

    compras = db.scalar(
        select(func.count()).select_from(Compra).where(Compra.proveedor_id == proveedor_id)
    )
    if compras:
        raise HTTPException(
            status_code=409,
            detail=(
                "No se puede eliminar el proveedor porque tiene compras registradas."
            ),
        )

    db.delete(proveedor)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
