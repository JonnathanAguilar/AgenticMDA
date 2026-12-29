"""Compras a proveedores: ingresan existencia y fijan el precio de compra."""

from datetime import date as date_type
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import money, today_local
from ..database import get_db
from ..deps import get_current_user
from ..models import Product, Purchase, PurchaseItem, Supplier, User
from ..schemas import PurchaseCreate, PurchaseOut

router = APIRouter(prefix="/purchases", tags=["Compras"])


def _load_purchase(db: Session, purchase_id: int) -> Purchase:
    purchase = db.scalar(
        select(Purchase)
        .options(selectinload(Purchase.items).selectinload(PurchaseItem.product))
        .where(Purchase.id == purchase_id)
    )
    if purchase is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe la compra con id {purchase_id}.",
        )
    return purchase


@router.post(
    "",
    response_model=PurchaseOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar una compra",
    description=(
        "Aumenta la existencia de cada producto y actualiza su precio de compra "
        "al de esta compra. La fecha es opcional: si no se envía, se usa la fecha actual."
    ),
)
def create_purchase(
    payload: PurchaseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PurchaseOut:
    supplier = db.get(Supplier, payload.supplier_id)
    if supplier is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe el proveedor con id {payload.supplier_id}.",
        )

    product_ids = [item.product_id for item in payload.items]
    if len(product_ids) != len(set(product_ids)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No repita el mismo producto en una compra: sume las cantidades en una sola línea.",
        )

    products = db.scalars(
        select(Product)
        .where(Product.id.in_(product_ids))
        .order_by(Product.id)
        .with_for_update()
    ).all()
    products_by_id = {product.id: product for product in products}
    for product_id in product_ids:
        if product_id not in products_by_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No existe el producto con id {product_id}.",
            )

    purchase = Purchase(
        supplier_id=supplier.id,
        date=payload.date or today_local(),
        total=Decimal("0"),
    )

    total = Decimal("0")
    for item in payload.items:
        product = products_by_id[item.product_id]
        subtotal = money(item.quantity * item.unit_cost)

        purchase.items.append(
            PurchaseItem(
                product_id=product.id,
                quantity=item.quantity,
                unit_cost=item.unit_cost,
                subtotal=subtotal,
            )
        )

        product.stock = product.stock + item.quantity
        product.purchase_price = item.unit_cost
        if supplier not in product.suppliers:
            product.suppliers.append(supplier)

        total += subtotal

    purchase.total = money(total)
    db.add(purchase)
    db.commit()
    return PurchaseOut.model_validate(_load_purchase(db, purchase.id))


@router.get("", response_model=list[PurchaseOut], summary="Listar compras")
def list_purchases(
    supplier_id: int | None = Query(default=None),
    date_from: date_type | None = Query(default=None, alias="from"),
    date_to: date_type | None = Query(default=None, alias="to"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[PurchaseOut]:
    stmt = select(Purchase).options(
        selectinload(Purchase.items).selectinload(PurchaseItem.product)
    )
    if supplier_id is not None:
        stmt = stmt.where(Purchase.supplier_id == supplier_id)
    if date_from is not None:
        stmt = stmt.where(Purchase.date >= date_from)
    if date_to is not None:
        stmt = stmt.where(Purchase.date <= date_to)

    stmt = stmt.order_by(Purchase.date.desc(), Purchase.id.desc()).offset(skip).limit(limit)
    purchases = db.scalars(stmt).all()
    return [PurchaseOut.model_validate(purchase) for purchase in purchases]


@router.get("/{purchase_id}", response_model=PurchaseOut, summary="Consultar una compra")
def get_purchase(
    purchase_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PurchaseOut:
    return PurchaseOut.model_validate(_load_purchase(db, purchase_id))
