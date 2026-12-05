"""Endpoints de compras."""

from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import usuario_actual
from ..errors import ErrorNegocio
from ..models import Compra, Usuario
from ..schemas import CompraCreate, CompraOut, TipoCompra
from ..services.compras import cargar_compra, registrar_compra

router = APIRouter(
    prefix="/compras",
    tags=["Compras"],
    dependencies=[Depends(usuario_actual)],
)


@router.post(
    "",
    response_model=CompraOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra la compra de mercadería",
    description=(
        "Ingresa las cantidades al inventario y actualiza el precio de compra. "
        "Si el costo cambió, también se actualiza el precio de venta "
        "conservando el margen anterior, salvo que se envíe precio_venta_nuevo. "
        "Para compras personales (pétreos, bloques, madera) indique "
        "tipo_compra=personal y el nombre de la persona en proveedor_nombre."
    ),
    responses={
        404: {"description": "No existe el producto o el proveedor."},
        409: {"description": "El producto está inactivo."},
    },
)
def crear_compra(
    datos: CompraCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
) -> Compra:
    return registrar_compra(db, datos, usuario_id=usuario.id)


@router.get(
    "",
    response_model=list[CompraOut],
    summary="Lista las compras",
)
def listar_compras(
    desde: Optional[date] = Query(
        default=None, description="Fecha inicial (inclusive)."
    ),
    hasta: Optional[date] = Query(
        default=None, description="Fecha final (inclusive)."
    ),
    proveedor_id: Optional[int] = Query(default=None),
    tipo_compra: Optional[TipoCompra] = Query(default=None),
    limite: int = Query(default=50, ge=1, le=500),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[Compra]:
    if desde and hasta and desde > hasta:
        raise ErrorNegocio("La fecha inicial no puede ser mayor que la final.", 422)

    consulta = select(Compra)
    if desde:
        consulta = consulta.where(Compra.fecha >= desde)
    if hasta:
        consulta = consulta.where(Compra.fecha <= hasta)
    if proveedor_id is not None:
        consulta = consulta.where(Compra.proveedor_id == proveedor_id)
    if tipo_compra is not None:
        consulta = consulta.where(Compra.tipo_compra == tipo_compra)

    consulta = (
        consulta.order_by(Compra.fecha.desc(), Compra.id.desc())
        .offset(desplazamiento)
        .limit(limite)
    )
    return list(db.scalars(consulta).all())


@router.get(
    "/{compra_id}",
    response_model=CompraOut,
    summary="Consulta una compra con sus productos",
)
def obtener_compra(
    compra_id: int, db: Session = Depends(get_db)
) -> Compra:
    return cargar_compra(db, compra_id)
