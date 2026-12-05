"""Movimientos de inventario: inventario inicial y bajas por daño o vencimiento."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import today_local
from ..database import get_db
from ..deps import get_current_user
from ..models import InventoryAdjustment, Product, User
from ..schemas import (
    AdjustmentCreate,
    AdjustmentOut,
    InitialInventoryCreate,
    InitialInventoryOut,
    ProductOut,
)

router = APIRouter(prefix="/inventory", tags=["Inventario"])


@router.post(
    "/initial",
    response_model=InitialInventoryOut,
    status_code=status.HTTP_201_CREATED,
    summary="Cargar el inventario inicial",
    description=(
        "Registra la existencia que ya se tenía, con el precio al que se compró "
        "cada producto. Aumenta la existencia y fija el precio de compra."
    ),
)
def register_initial_inventory(
    payload: InitialInventoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InitialInventoryOut:
    product_ids = [item.product_id for item in payload.items]
    if len(product_ids) != len(set(product_ids)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No repita el mismo producto: sume las cantidades en una sola línea.",
        )

    products = db.scalars(
        select(Product)
        .where(Product.id.in_(product_ids))
        .order_by(Product.id)
        .with_for_update()
    ).all()
    products_by_id = {product.id: product for product in products}

    for item in payload.items:
        product = products_by_id.get(item.product_id)
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No existe el producto con id {item.product_id}.",
            )

    for item in payload.items:
        product = products_by_id[item.product_id]
        product.stock = product.stock + item.quantity
        product.purchase_price = item.unit_cost

    db.commit()

    updated = db.scalars(
        select(Product).where(Product.id.in_(product_ids)).order_by(Product.name)
    ).all()
    return InitialInventoryOut(
        products=[ProductOut.model_validate(product) for product in updated]
    )


@router.post(
    "/adjustments",
    response_model=AdjustmentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Descontar productos dañados o vencidos",
    description=(
        "Descuenta existencia indicando el motivo. No se puede descontar más de "
        "lo que hay disponible."
    ),
)
def create_adjustment(
    payload: AdjustmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AdjustmentOut:
    product = db.scalar(
        select(Product).where(Product.id == payload.product_id).with_for_update()
    )
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe el producto con id {payload.product_id}.",
        )

    if product.stock < payload.quantity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"No hay existencia suficiente de '{product.name}' para descontar. "
                f"Disponible: {product.stock}, solicitado: {payload.quantity}."
            ),
        )

    adjustment = InventoryAdjustment(
        product_id=product.id,
        quantity=payload.quantity,
        reason=payload.reason,
        date=payload.date or today_local(),
    )
    product.stock = product.stock - payload.quantity
    db.add(adjustment)
    db.commit()
    db.refresh(adjustment)
    return AdjustmentOut.model_validate(adjustment)


@router.get(
    "/adjustments",
    response_model=list[AdjustmentOut],
    summary="Listar descuentos de inventario",
)
def list_adjustments(
    product_id: int | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[AdjustmentOut]:
    stmt = select(InventoryAdjustment)
    if product_id is not None:
        stmt = stmt.where(InventoryAdjustment.product_id == product_id)
    stmt = stmt.order_by(
        InventoryAdjustment.date.desc(), InventoryAdjustment.id.desc()
    ).offset(skip).limit(limit)
    adjustments = db.scalars(stmt).all()
    return [AdjustmentOut.model_validate(adjustment) for adjustment in adjustments]
