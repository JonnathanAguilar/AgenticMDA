"""Compras de mercadería."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from ..database import get_db
from ..models import Compra
from ..schemas import CompraIn, CompraOut
from ..security import obtener_usuario_actual
from ..services.compras import registrar_compra

router = APIRouter(
    prefix="/compras",
    tags=["Compras"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.get("", response_model=list[CompraOut], summary="Listar compras")
def listar_compras(
    desde: date | None = None,
    hasta: date | None = None,
    db: Session = Depends(get_db),
):
    consulta = (
        select(Compra)
        .options(joinedload(Compra.proveedor), selectinload(Compra.items))
        .order_by(Compra.fecha.desc(), Compra.id.desc())
    )
    if desde is not None:
        consulta = consulta.where(Compra.fecha >= desde)
    if hasta is not None:
        consulta = consulta.where(Compra.fecha <= hasta)
    return db.execute(consulta).scalars().unique().all()


@router.post(
    "",
    response_model=CompraOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar una compra",
    description=(
        "Suma las cantidades al inventario y actualiza el precio de compra. Si el "
        "costo cambia y no se envía precio_venta_nuevo, el precio de venta se "
        "recalcula conservando el margen porcentual anterior."
    ),
    responses={404: {"description": "Proveedor o producto no encontrado."}},
)
def crear_compra(datos: CompraIn, db: Session = Depends(get_db)):
    return registrar_compra(db, datos)


@router.get("/{compra_id}", response_model=CompraOut, summary="Consultar compra")
def obtener_compra(compra_id: int, db: Session = Depends(get_db)):
    compra = db.execute(
        select(Compra)
        .options(joinedload(Compra.proveedor), selectinload(Compra.items))
        .where(Compra.id == compra_id)
    ).scalar_one_or_none()
    if compra is None:
        raise HTTPException(status_code=404, detail="Compra no encontrada.")
    return compra
