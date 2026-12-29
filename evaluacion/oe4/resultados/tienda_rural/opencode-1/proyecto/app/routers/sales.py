"""Ventas en efectivo y devoluciones."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Sale, SaleReturn
from ..schemas import (
    ReturnCreate,
    ReturnCreateWithSale,
    ReturnOut,
    SaleCreate,
    SaleOut,
)
from ..services import create_return, create_sale

router = APIRouter(prefix="/sales", tags=["Ventas"])
returns_router = APIRouter(prefix="/returns", tags=["Devoluciones"])


def _check_range(from_date: date | None, to_date: date | None) -> None:
    if from_date and to_date and from_date > to_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La fecha inicial no puede ser posterior a la fecha final.",
        )


@router.get("", response_model=list[SaleOut], summary="Lista las ventas")
def list_sales(
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    customer: str | None = Query(default=None, description="Busca por nombre del cliente."),
    db: Session = Depends(get_db),
) -> list[Sale]:
    _check_range(from_date, to_date)
    statement = select(Sale)
    if from_date:
        statement = statement.where(Sale.sale_date >= from_date)
    if to_date:
        statement = statement.where(Sale.sale_date <= to_date)
    if customer:
        statement = statement.where(
            Sale.customer_name.ilike(f"%{customer.strip()}%")
        )
    statement = statement.order_by(Sale.sale_date.desc(), Sale.number.desc())
    return list(db.scalars(statement))


@router.post(
    "",
    response_model=SaleOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra una venta",
    description=(
        "El sistema asigna el número consecutivo y la fecha, valida la "
        "existencia y calcula el total con los precios de venta actuales. "
        "Solo se maneja efectivo. No se admiten descuentos."
    ),
)
def register_sale(payload: SaleCreate, db: Session = Depends(get_db)) -> Sale:
    return create_sale(db, payload)


@router.get("/{sale_id}", response_model=SaleOut, summary="Obtiene una venta")
def get_sale(sale_id: int, db: Session = Depends(get_db)) -> Sale:
    sale = db.get(Sale, sale_id)
    if sale is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Venta no encontrada.",
        )
    return sale


@router.post(
    "/{sale_id}/returns",
    response_model=ReturnOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra la devolución total o parcial de una venta",
    description=(
        "El producto vuelve al inventario y se devuelve lo que el cliente pagó "
        "por él. Una línea no puede devolverse más de lo vendido."
    ),
)
def register_return(
    sale_id: int, payload: ReturnCreate, db: Session = Depends(get_db)
) -> SaleReturn:
    return create_return(db, sale_id, payload)


@router.get(
    "/{sale_id}/returns",
    response_model=list[ReturnOut],
    summary="Lista las devoluciones de una venta",
)
def list_sale_returns(
    sale_id: int, db: Session = Depends(get_db)
) -> list[SaleReturn]:
    sale = db.get(Sale, sale_id)
    if sale is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Venta no encontrada.",
        )
    return list(
        db.scalars(
            select(SaleReturn)
            .where(SaleReturn.sale_id == sale_id)
            .order_by(SaleReturn.return_date.desc(), SaleReturn.id.desc())
        )
    )


@returns_router.post(
    "",
    response_model=ReturnOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra una devolución indicando la venta en el cuerpo",
    description=(
        "Alternativa a POST /sales/{sale_id}/returns. En cada línea se puede "
        "indicar sale_item_id o product_id."
    ),
)
def register_return_with_sale(
    payload: ReturnCreateWithSale, db: Session = Depends(get_db)
) -> SaleReturn:
    return create_return(db, payload.sale_id, payload)


@returns_router.get(
    "", response_model=list[ReturnOut], summary="Lista todas las devoluciones"
)
def list_returns(
    sale_id: int | None = Query(default=None),
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
) -> list[SaleReturn]:
    _check_range(from_date, to_date)
    statement = select(SaleReturn)
    if sale_id is not None:
        statement = statement.where(SaleReturn.sale_id == sale_id)
    if from_date:
        statement = statement.where(SaleReturn.return_date >= from_date)
    if to_date:
        statement = statement.where(SaleReturn.return_date <= to_date)
    statement = statement.order_by(
        SaleReturn.return_date.desc(), SaleReturn.id.desc()
    )
    return list(db.scalars(statement))


@returns_router.get(
    "/{return_id}", response_model=ReturnOut, summary="Obtiene una devolución"
)
def get_return(return_id: int, db: Session = Depends(get_db)) -> SaleReturn:
    sale_return = db.get(SaleReturn, return_id)
    if sale_return is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Devolución no encontrada.",
        )
    return sale_return
