"""Informes de ganancias, productos vendidos y productos por agotarse."""

from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import money, month_bounds, now_local
from ..database import get_db
from ..deps import get_current_user
from ..models import Product, Sale, SaleItem, SaleReturn, SaleReturnItem, User
from ..schemas import LowStockProduct, LowStockReport, MonthlyReport, ReportProduct

router = APIRouter(prefix="/reports", tags=["Informes"])


@router.get(
    "/monthly",
    response_model=MonthlyReport,
    summary="Ganancia y productos vendidos del mes",
    description=(
        "La ganancia de cada venta usa el precio de compra que tenía el producto "
        "cuando se vendió. Las devoluciones del mes se restan de la ganancia y de "
        "las cantidades vendidas. No incluye impuestos ni descuentos."
    ),
)
def monthly_report(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MonthlyReport:
    today = now_local().date()
    year = year or today.year
    month = month or today.month
    start, end = month_bounds(year, month)

    sales = db.scalars(
        select(Sale)
        .options(selectinload(Sale.items).selectinload(SaleItem.product))
        .where(Sale.date >= start, Sale.date < end)
    ).all()

    returns = db.scalars(
        select(SaleReturn)
        .options(
            selectinload(SaleReturn.items).selectinload(SaleReturnItem.product)
        )
        .where(SaleReturn.date >= start, SaleReturn.date < end)
    ).all()

    quantity_sold: dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
    quantity_returned: dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
    amount_sold: dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
    amount_returned: dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
    profit_sold: dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
    profit_returned: dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
    names: dict[int, str] = {}

    total_sales = Decimal("0")
    total_returns = Decimal("0")

    for sale in sales:
        total_sales += sale.total
        for item in sale.items:
            names[item.product_id] = item.product.name
            quantity_sold[item.product_id] += item.quantity
            amount_sold[item.product_id] += item.line_total
            profit_sold[item.product_id] += item.quantity * (
                item.unit_price - item.unit_cost
            )

    for sale_return in returns:
        total_returns += sale_return.total_refund
        for item in sale_return.items:
            names[item.product_id] = item.product.name
            quantity_returned[item.product_id] += item.quantity
            amount_returned[item.product_id] += item.subtotal
            profit_returned[item.product_id] += item.quantity * (
                item.unit_price - item.unit_cost
            )

    product_ids = (
        set(quantity_sold) | set(quantity_returned) | set(amount_sold) | set(amount_returned)
    )
    missing_ids = [product_id for product_id in product_ids if product_id not in names]
    if missing_ids:
        for product in db.scalars(select(Product).where(Product.id.in_(missing_ids))).all():
            names[product.id] = product.name

    rows: list[ReportProduct] = []
    for product_id in product_ids:
        rows.append(
            ReportProduct(
                product_id=product_id,
                product_name=names.get(product_id, f"Producto {product_id}"),
                quantity_sold=quantity_sold[product_id],
                quantity_returned=quantity_returned[product_id],
                net_quantity=quantity_sold[product_id] - quantity_returned[product_id],
                sales_amount=money(amount_sold[product_id] - amount_returned[product_id]),
                profit=money(profit_sold[product_id] - profit_returned[product_id]),
            )
        )
    rows.sort(key=lambda row: (-row.net_quantity, row.product_name))

    total_profit = sum(
        (profit_sold[product_id] - profit_returned[product_id] for product_id in product_ids),
        Decimal("0"),
    )

    return MonthlyReport(
        year=year,
        month=month,
        total_sales=money(total_sales),
        total_returns=money(total_returns),
        net_sales=money(total_sales - total_returns),
        total_profit=money(total_profit),
        products_sold=rows,
    )


@router.get(
    "/low-stock",
    response_model=LowStockReport,
    summary="Productos que se están agotando",
    description="Por defecto, un producto se está agotando cuando quedan 3 unidades o menos.",
)
def low_stock_report(
    threshold: int = Query(default=3, ge=0, le=100000),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> LowStockReport:
    products = db.scalars(
        select(Product)
        .where(Product.is_active.is_(True), Product.stock <= Decimal(threshold))
        .order_by(Product.stock, Product.name)
    ).all()

    return LowStockReport(
        threshold=threshold,
        count=len(products),
        products=[
            LowStockProduct(
                product_id=product.id,
                name=product.name,
                stock=product.stock,
                unit=product.unit,
                category=product.category,
                size=product.size,
                color=product.color,
            )
            for product in products
        ],
    )
