"""Movimientos de inventario: inventario inicial, pérdidas y consulta."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import InventoryMovement, Loss, MovementType
from ..schemas import (
    InitialStockCreate,
    InventoryMovementOut,
    LossCreate,
    LossOut,
)
from ..services import add_initial_stock, create_loss

router = APIRouter(prefix="/inventory", tags=["Inventario"])


def _check_range(from_date: date | None, to_date: date | None) -> None:
    if from_date and to_date and from_date > to_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La fecha inicial no puede ser posterior a la fecha final.",
        )


@router.post(
    "/initial",
    response_model=InventoryMovementOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra existencia inicial de un producto ya creado",
    description=(
        "Suma existencia y actualiza el precio de compra. Sirve para cargar el "
        "inventario con el que ya cuenta la tienda."
    ),
)
def register_initial_stock(
    payload: InitialStockCreate, db: Session = Depends(get_db)
) -> InventoryMovement:
    return add_initial_stock(db, payload)


@router.post(
    "/losses",
    response_model=LossOut,
    status_code=status.HTTP_201_CREATED,
    summary="Descuenta productos dañados o vencidos",
)
def register_loss(payload: LossCreate, db: Session = Depends(get_db)) -> Loss:
    return create_loss(db, payload)


@router.get(
    "/losses",
    response_model=list[LossOut],
    summary="Lista los descuentos de inventario",
)
def list_losses(
    product_id: int | None = Query(default=None),
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
) -> list[Loss]:
    _check_range(from_date, to_date)
    statement = select(Loss)
    if product_id is not None:
        statement = statement.where(Loss.product_id == product_id)
    if from_date:
        statement = statement.where(Loss.loss_date >= from_date)
    if to_date:
        statement = statement.where(Loss.loss_date <= to_date)
    statement = statement.order_by(Loss.loss_date.desc(), Loss.id.desc())
    return list(db.scalars(statement))


@router.get(
    "/movements",
    response_model=list[InventoryMovementOut],
    summary="Lista los movimientos de inventario",
)
def list_movements(
    product_id: int | None = Query(default=None),
    movement_type: MovementType | None = Query(default=None),
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
) -> list[InventoryMovement]:
    _check_range(from_date, to_date)
    statement = select(InventoryMovement)
    if product_id is not None:
        statement = statement.where(InventoryMovement.product_id == product_id)
    if movement_type is not None:
        statement = statement.where(
            InventoryMovement.movement_type == movement_type
        )
    if from_date:
        statement = statement.where(InventoryMovement.movement_date >= from_date)
    if to_date:
        statement = statement.where(InventoryMovement.movement_date <= to_date)
    statement = statement.order_by(
        InventoryMovement.movement_date.desc(),
        InventoryMovement.id.desc(),
    )
    return list(db.scalars(statement))
