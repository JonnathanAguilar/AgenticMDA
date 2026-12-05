"""Compras al por mayor."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Purchase
from ..schemas import PurchaseCreate, PurchaseOut
from ..services import create_purchase

router = APIRouter(prefix="/purchases", tags=["Compras"])


def _check_range(from_date: date | None, to_date: date | None) -> None:
    if from_date and to_date and from_date > to_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La fecha inicial no puede ser posterior a la fecha final.",
        )


@router.get("", response_model=list[PurchaseOut], summary="Lista las compras")
def list_purchases(
    supplier_id: int | None = Query(default=None),
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
) -> list[Purchase]:
    _check_range(from_date, to_date)
    statement = select(Purchase)
    if supplier_id is not None:
        statement = statement.where(Purchase.supplier_id == supplier_id)
    if from_date:
        statement = statement.where(Purchase.purchase_date >= from_date)
    if to_date:
        statement = statement.where(Purchase.purchase_date <= to_date)
    statement = statement.order_by(
        Purchase.purchase_date.desc(), Purchase.id.desc()
    )
    return list(db.scalars(statement))


@router.post(
    "",
    response_model=PurchaseOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra una compra",
    description=(
        "La existencia sube con cada línea y el precio de compra del producto "
        "pasa a ser el de esta compra."
    ),
)
def register_purchase(
    payload: PurchaseCreate, db: Session = Depends(get_db)
) -> Purchase:
    return create_purchase(db, payload)


@router.get("/{purchase_id}", response_model=PurchaseOut, summary="Obtiene una compra")
def get_purchase(purchase_id: int, db: Session = Depends(get_db)) -> Purchase:
    purchase = db.get(Purchase, purchase_id)
    if purchase is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Compra no encontrada.",
        )
    return purchase
