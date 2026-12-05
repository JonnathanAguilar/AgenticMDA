"""Proveedores: solo se registra el nombre."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import obtener_usuario_actual
from ..models import Compra, Producto, Proveedor
from ..schemas import ProveedorCreate, ProveedorOut, ProveedorUpdate

router = APIRouter(
    prefix="/proveedores",
    tags=["Proveedores"],
    dependencies=[Depends(obtener_usuario_actual)],
)


def _obtener_proveedor(db: Session, proveedor_id: int) -> Proveedor:
    proveedor = db.get(Proveedor, proveedor_id)
    if proveedor is None:
        raise HTTPException(status_code=404, detail=f"No existe el proveedor con id {proveedor_id}")
    return proveedor


@router.get("", response_model=list[ProveedorOut], summary="Listar proveedores")
def listar_proveedores(db: Session = Depends(get_db)) -> list[Proveedor]:
    return list(db.scalars(select(Proveedor).order_by(Proveedor.nombre)))


@router.post(
    "",
    response_model=ProveedorOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar proveedor",
)
def crear_proveedor(payload: ProveedorCreate, db: Session = Depends(get_db)) -> Proveedor:
    nombre = payload.nombre.strip()
    existente = db.scalar(
        select(Proveedor).where(func.lower(Proveedor.nombre) == nombre.lower())
    )
    if existente is not None:
        raise HTTPException(status_code=409, detail="Ya existe un proveedor con ese nombre")
    proveedor = Proveedor(nombre=nombre)
    db.add(proveedor)
    db.commit()
    db.refresh(proveedor)
    return proveedor


@router.get("/{proveedor_id}", response_model=ProveedorOut, summary="Obtener proveedor")
def obtener_proveedor(proveedor_id: int, db: Session = Depends(get_db)) -> Proveedor:
    return _obtener_proveedor(db, proveedor_id)


@router.patch("/{proveedor_id}", response_model=ProveedorOut, summary="Actualizar nombre del proveedor")
def actualizar_proveedor(
    proveedor_id: int, payload: ProveedorUpdate, db: Session = Depends(get_db)
) -> Proveedor:
    proveedor = _obtener_proveedor(db, proveedor_id)
    nombre = payload.nombre.strip()
    duplicado = db.scalar(
        select(Proveedor).where(
            func.lower(Proveedor.nombre) == nombre.lower(), Proveedor.id != proveedor_id
        )
    )
    if duplicado is not None:
        raise HTTPException(status_code=409, detail="Ya existe un proveedor con ese nombre")
    proveedor.nombre = nombre
    db.commit()
    db.refresh(proveedor)
    return proveedor


@router.delete(
    "/{proveedor_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar proveedor sin movimientos",
)
def eliminar_proveedor(proveedor_id: int, db: Session = Depends(get_db)) -> Response:
    proveedor = _obtener_proveedor(db, proveedor_id)
    en_productos = db.scalar(
        select(func.count(Producto.id)).where(Producto.proveedor_id == proveedor_id)
    )
    en_compras = db.scalar(
        select(func.count(Compra.id)).where(Compra.proveedor_id == proveedor_id)
    )
    if (en_productos or 0) > 0 or (en_compras or 0) > 0:
        raise HTTPException(
            status_code=409,
            detail="No se puede eliminar el proveedor porque tiene productos o compras registradas",
        )
    db.delete(proveedor)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
