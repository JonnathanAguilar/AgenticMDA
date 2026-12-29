"""Préstamos de mercadería a otro ferretero y su posterior reposición."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import obtener_usuario_actual
from ..models import Prestamo, Producto
from ..schemas import DevolucionPrestamoCreate, PrestamoCreate, PrestamoOut
from ..services import devolver_prestamo

router = APIRouter(
    prefix="/prestamos",
    tags=["Préstamos"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.get("", response_model=list[PrestamoOut], summary="Listar préstamos")
def listar_prestamos(
    estado: Optional[str] = Query(default=None, pattern="^(PENDIENTE|DEVUELTO)$"),
    db: Session = Depends(get_db),
) -> list[Prestamo]:
    consulta = select(Prestamo)
    if estado == "PENDIENTE":
        consulta = consulta.where(Prestamo.cantidad_devuelta < Prestamo.cantidad)
    elif estado == "DEVUELTO":
        consulta = consulta.where(Prestamo.cantidad_devuelta >= Prestamo.cantidad)
    return list(db.scalars(consulta.order_by(Prestamo.fecha.desc(), Prestamo.id.desc())))


@router.post(
    "",
    response_model=PrestamoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar producto prestado manualmente",
    description=(
        "Registra mercadería que se pidió prestada a otro ferretero. "
        "Las ventas que se completan con préstamo generan este registro automáticamente."
    ),
)
def registrar_prestamo(payload: PrestamoCreate, db: Session = Depends(get_db)) -> Prestamo:
    producto = db.get(Producto, payload.producto_id)
    if producto is None:
        raise HTTPException(
            status_code=404, detail=f"No existe el producto con id {payload.producto_id}"
        )
    prestamo = Prestamo(
        producto_id=producto.id,
        nombre_producto=producto.nombre,
        cantidad=payload.cantidad,
        cantidad_devuelta=0,
        amigo_nombre=payload.amigo_nombre.strip(),
        fecha=payload.fecha,
        observaciones=payload.observaciones,
    )
    db.add(prestamo)
    db.commit()
    db.refresh(prestamo)
    return prestamo


@router.get("/{prestamo_id}", response_model=PrestamoOut, summary="Obtener préstamo")
def obtener_prestamo(prestamo_id: int, db: Session = Depends(get_db)) -> Prestamo:
    prestamo = db.get(Prestamo, prestamo_id)
    if prestamo is None:
        raise HTTPException(status_code=404, detail=f"No existe el préstamo con id {prestamo_id}")
    return prestamo


@router.post(
    "/{prestamo_id}/devoluciones",
    response_model=PrestamoOut,
    summary="Reponer productos prestados",
    description="Registra la cantidad repuesta al amigo. No puede superar lo pendiente.",
)
def reponer_prestamo(
    prestamo_id: int, payload: DevolucionPrestamoCreate, db: Session = Depends(get_db)
) -> Prestamo:
    prestamo = db.get(Prestamo, prestamo_id)
    if prestamo is None:
        raise HTTPException(status_code=404, detail=f"No existe el préstamo con id {prestamo_id}")
    prestamo = devolver_prestamo(db, prestamo, payload.cantidad)
    db.commit()
    db.refresh(prestamo)
    return prestamo
