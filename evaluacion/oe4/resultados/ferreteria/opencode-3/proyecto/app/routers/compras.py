"""Compras de mercadería a proveedores o hechas personalmente."""
from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import obtener_usuario_actual
from ..models import Compra, Usuario
from ..schemas import CompraCreate, CompraOut
from ..services import crear_compra

router = APIRouter(
    prefix="/compras",
    tags=["Compras"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.post(
    "",
    response_model=CompraOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar compra",
    description=(
        "Suma las cantidades al inventario y actualiza el precio de compra del producto. "
        "Si se envía precio_venta, también actualiza el precio de venta. "
        "Use tipo PERSONAL cuando el dueño compra directamente (pétreos, bloques, madera)."
    ),
)
def registrar_compra(
    payload: CompraCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(obtener_usuario_actual),
) -> Compra:
    compra = crear_compra(
        db,
        tipo=payload.tipo,
        proveedor_id=payload.proveedor_id,
        proveedor_nombre=payload.proveedor_nombre,
        fecha_recepcion=payload.fecha_recepcion,
        items=payload.items,
        usuario_id=usuario.id,
    )
    db.commit()
    db.refresh(compra)
    return compra


@router.get("", response_model=list[CompraOut], summary="Listar compras")
def listar_compras(
    desde: Optional[date] = Query(default=None),
    hasta: Optional[date] = Query(default=None),
    tipo: Optional[str] = Query(default=None, pattern="^(PROVEEDOR|PERSONAL)$"),
    proveedor_id: Optional[int] = Query(default=None),
    limite: int = Query(default=100, ge=1, le=500),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[Compra]:
    consulta = select(Compra)
    if desde is not None:
        consulta = consulta.where(Compra.fecha_recepcion >= desde)
    if hasta is not None:
        consulta = consulta.where(Compra.fecha_recepcion <= hasta)
    if tipo is not None:
        consulta = consulta.where(Compra.tipo == tipo)
    if proveedor_id is not None:
        consulta = consulta.where(Compra.proveedor_id == proveedor_id)
    consulta = consulta.order_by(Compra.fecha_recepcion.desc(), Compra.id.desc()).limit(limite).offset(
        desplazamiento
    )
    return list(db.scalars(consulta))


@router.get("/{compra_id}", response_model=CompraOut, summary="Obtener compra")
def obtener_compra(compra_id: int, db: Session = Depends(get_db)) -> Compra:
    compra = db.get(Compra, compra_id)
    if compra is None:
        raise HTTPException(status_code=404, detail=f"No existe la compra con id {compra_id}")
    return compra
