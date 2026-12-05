"""Ventas de contado y devoluciones (totales o parciales)."""

from datetime import date as date_type
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..config import money, now_local
from ..database import get_db
from ..deps import get_current_user
from ..models import (
    Counter,
    Product,
    Sale,
    SaleItem,
    SaleReturn,
    SaleReturnItem,
    User,
)
from ..schemas import ReturnCreate, SaleCreate, SaleOut, SaleReturnOut

router = APIRouter(prefix="/sales", tags=["Ventas"])


def _sale_options():
    return (
        selectinload(Sale.items).selectinload(SaleItem.product),
        selectinload(Sale.returns)
        .selectinload(SaleReturn.items)
        .selectinload(SaleReturnItem.product),
    )


def _load_sale(db: Session, sale_id: int) -> Sale:
    sale = db.scalar(select(Sale).options(*_sale_options()).where(Sale.id == sale_id))
    if sale is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe la venta con id {sale_id}.",
        )
    return sale


def _next_sale_number(db: Session) -> int:
    counter = db.scalar(select(Counter).where(Counter.name == "sale").with_for_update())
    if counter is None:
        counter = Counter(name="sale", value=1)
        db.add(counter)
        db.flush()

    number = counter.value
    counter.value = number + 1
    db.flush()
    return number


@router.post(
    "",
    response_model=SaleOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar una venta",
    description=(
        "El sistema asigna el número consecutivo y la fecha, toma los precios de "
        "venta del catálogo y calcula el total. Si un producto no tiene existencia "
        "suficiente, la venta no se registra."
    ),
)
def create_sale(
    payload: SaleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SaleOut:
    # Un mismo producto puede venir repetido en el cuerpo: se suma su cantidad.
    quantities: dict[int, Decimal] = {}
    for item in payload.items:
        quantities[item.product_id] = quantities.get(item.product_id, Decimal("0")) + item.quantity

    products = db.scalars(
        select(Product)
        .where(Product.id.in_(quantities.keys()))
        .order_by(Product.id)
        .with_for_update()
    ).all()
    products_by_id = {product.id: product for product in products}

    for product_id in quantities:
        product = products_by_id.get(product_id)
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No existe el producto con id {product_id}.",
            )
        if not product.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"El producto '{product.name}' está dado de baja y no se puede vender.",
            )
        if product.stock < quantities[product_id]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"No hay existencia suficiente de '{product.name}'. "
                    f"Disponible: {product.stock}, solicitado: {quantities[product_id]}."
                ),
            )

    sale = Sale(
        number=_next_sale_number(db),
        date=now_local(),
        customer_name=payload.customer_name,
        total=Decimal("0"),
    )

    total = Decimal("0")
    for product_id, quantity in quantities.items():
        product = products_by_id[product_id]
        line_total = money(quantity * product.sale_price)

        sale.items.append(
            SaleItem(
                product_id=product.id,
                quantity=quantity,
                unit_price=product.sale_price,
                unit_cost=product.purchase_price,
                line_total=line_total,
            )
        )
        product.stock = product.stock - quantity
        total += line_total

    sale.total = money(total)
    db.add(sale)
    db.commit()
    return SaleOut.model_validate(_load_sale(db, sale.id))


@router.get("", response_model=list[SaleOut], summary="Listar ventas")
def list_sales(
    date_from: date_type | None = Query(default=None, alias="from"),
    date_to: date_type | None = Query(default=None, alias="to"),
    customer: str | None = Query(default=None, description="Buscar por nombre del cliente"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[SaleOut]:
    stmt = select(Sale).options(*_sale_options())

    if date_from is not None:
        start = now_local().replace(
            year=date_from.year, month=date_from.month, day=date_from.day,
            hour=0, minute=0, second=0, microsecond=0,
        )
        stmt = stmt.where(Sale.date >= start)
    if date_to is not None:
        end = now_local().replace(
            year=date_to.year, month=date_to.month, day=date_to.day,
            hour=23, minute=59, second=59, microsecond=999999,
        )
        stmt = stmt.where(Sale.date <= end)
    if customer:
        stmt = stmt.where(Sale.customer_name.ilike(f"%{customer.strip()}%"))

    stmt = stmt.order_by(Sale.number.desc()).offset(skip).limit(limit)
    sales = db.scalars(stmt).all()
    return [SaleOut.model_validate(sale) for sale in sales]


@router.get("/{sale_id}", response_model=SaleOut, summary="Consultar una venta")
def get_sale(
    sale_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SaleOut:
    return SaleOut.model_validate(_load_sale(db, sale_id))


@router.post(
    "/{sale_id}/returns",
    response_model=SaleReturnOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar una devolución",
    description=(
        "Se puede devolver un producto completo o solo una parte. El producto "
        "vuelve a la existencia y se devuelve el importe que el cliente pagó por él. "
        "No se puede devolver más de lo que se vendió."
    ),
)
def create_return(
    sale_id: int,
    payload: ReturnCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SaleReturnOut:
    # Se bloquea la venta para que dos devoluciones simultáneas no superen lo vendido.
    sale = db.scalar(
        select(Sale).options(*_sale_options()).where(Sale.id == sale_id).with_for_update()
    )
    if sale is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe la venta con id {sale_id}.",
        )

    sold_by_product = {item.product_id: item for item in sale.items}

    already_returned_rows = db.execute(
        select(SaleReturnItem.product_id, func.sum(SaleReturnItem.quantity))
        .join(SaleReturn, SaleReturn.id == SaleReturnItem.sale_return_id)
        .where(SaleReturn.sale_id == sale.id)
        .group_by(SaleReturnItem.product_id)
    ).all()
    already_returned = {product_id: quantity for product_id, quantity in already_returned_rows}

    quantities: dict[int, Decimal] = {}
    for item in payload.items:
        quantities[item.product_id] = quantities.get(item.product_id, Decimal("0")) + item.quantity

    for product_id, quantity in quantities.items():
        sale_item = sold_by_product.get(product_id)
        if sale_item is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"El producto con id {product_id} no forma parte de esta venta, "
                    "no se puede devolver."
                ),
            )

        available = sale_item.quantity - already_returned.get(product_id, Decimal("0"))
        if quantity > available:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"No se puede devolver más de lo vendido de '{sale_item.product.name}'. "
                    f"Pendiente por devolver: {available}, solicitado: {quantity}."
                ),
            )

    locked_products = db.scalars(
        select(Product)
        .where(Product.id.in_(quantities.keys()))
        .order_by(Product.id)
        .with_for_update()
    ).all()
    products_by_id = {product.id: product for product in locked_products}

    sale_return = SaleReturn(
        sale_id=sale.id,
        date=now_local(),
        reason=payload.reason,
        total_refund=Decimal("0"),
    )

    total_refund = Decimal("0")
    for product_id, quantity in quantities.items():
        sale_item = sold_by_product[product_id]
        product = products_by_id.get(product_id)
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No existe el producto con id {product_id}.",
            )

        subtotal = money(quantity * sale_item.unit_price)
        sale_return.items.append(
            SaleReturnItem(
                product_id=product_id,
                quantity=quantity,
                unit_price=sale_item.unit_price,
                unit_cost=sale_item.unit_cost,
                subtotal=subtotal,
            )
        )

        product.stock = product.stock + quantity
        total_refund += subtotal

    sale_return.total_refund = money(total_refund)
    db.add(sale_return)
    db.commit()

    db.refresh(sale_return)
    return SaleReturnOut.model_validate(
        db.scalar(
            select(SaleReturn)
            .options(
                selectinload(SaleReturn.items).selectinload(SaleReturnItem.product)
            )
            .where(SaleReturn.id == sale_return.id)
        )
    )
