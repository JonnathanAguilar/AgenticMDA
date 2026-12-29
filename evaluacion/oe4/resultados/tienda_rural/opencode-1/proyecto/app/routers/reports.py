"""Informes de ganancia, productos vendidos y agotamiento."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import LOW_STOCK_THRESHOLD, local_today
from ..database import get_db
from ..models import Product, ReturnItem, Sale, SaleItem, SaleReturn
from ..schemas import MonthlyReport, ProductOut, ProductSalesLine
from ..services import as_decimal, money, quantity

router = APIRouter(prefix="/reports", tags=["Reportes"])


@router.get(
    "/monthly",
    response_model=MonthlyReport,
    summary="Ganancia y productos vendidos de un mes",
    description=(
        "La ganancia usa el costo que tenía el producto al momento de la venta. "
        "Las devoluciones se restan según la fecha en que se registraron. Si no "
        "se indica año y mes, se usa el mes actual."
    ),
)
def monthly_report(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    db: Session = Depends(get_db),
) -> MonthlyReport:
    if (year is None) != (month is None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Debe indicar el año y el mes juntos, o ninguno de los dos.",
        )
    if year is None or month is None:
        today = local_today()
        year, month = today.year, today.month

    period_start = date(year, month, 1)
    period_end_exclusive = (
        date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    )
    period_end = date.fromordinal(period_end_exclusive.toordinal() - 1)

    sale_filters = (
        Sale.sale_date >= period_start,
        Sale.sale_date < period_end_exclusive,
    )
    return_filters = (
        SaleReturn.return_date >= period_start,
        SaleReturn.return_date < period_end_exclusive,
    )

    sale_rows = db.execute(
        select(
            SaleItem.product_id,
            func.sum(SaleItem.quantity),
            func.sum(SaleItem.subtotal),
            func.sum(SaleItem.profit),
        )
        .join(Sale, SaleItem.sale_id == Sale.id)
        .where(*sale_filters)
        .group_by(SaleItem.product_id)
    ).all()

    return_rows = db.execute(
        select(
            ReturnItem.product_id,
            func.sum(ReturnItem.quantity),
            func.sum(ReturnItem.refund),
            func.sum(ReturnItem.profit_reduction),
        )
        .join(SaleReturn, ReturnItem.return_id == SaleReturn.id)
        .where(*return_filters)
        .group_by(ReturnItem.product_id)
    ).all()

    product_totals: dict[int, dict[str, Decimal]] = {}

    def bucket(product_id: int) -> dict[str, Decimal]:
        return product_totals.setdefault(
            product_id,
            {
                "quantity": Decimal("0"),
                "revenue": Decimal("0"),
                "profit": Decimal("0"),
            },
        )

    for product_id, sold, revenue, profit in sale_rows:
        values = bucket(product_id)
        values["quantity"] += as_decimal(sold)
        values["revenue"] += as_decimal(revenue)
        values["profit"] += as_decimal(profit)

    for product_id, returned, refunded, profit_reduction in return_rows:
        values = bucket(product_id)
        values["quantity"] -= as_decimal(returned)
        values["revenue"] -= as_decimal(refunded)
        values["profit"] -= as_decimal(profit_reduction)

    names: dict[int, str] = {}
    if product_totals:
        names = {
            product_id: name
            for product_id, name in db.execute(
                select(Product.id, Product.name).where(
                    Product.id.in_(product_totals.keys())
                )
            ).all()
        }

    lines: list[ProductSalesLine] = []
    for product_id, values in product_totals.items():
        lines.append(
            ProductSalesLine(
                product_id=product_id,
                product_name=names.get(product_id, f"Producto {product_id}"),
                quantity_sold=float(quantity(values["quantity"])),
                revenue=float(money(values["revenue"])),
                profit=float(money(values["profit"])),
            )
        )
    lines.sort(key=lambda line: (-line.quantity_sold, line.product_name.lower()))

    sales_count = (
        db.scalar(select(func.count(Sale.id)).where(*sale_filters)) or 0
    )
    gross_revenue = money(
        as_decimal(
            db.scalar(
                select(func.coalesce(func.sum(Sale.total), 0)).where(*sale_filters)
            )
        )
    )
    returns_refunded = money(
        as_decimal(
            db.scalar(
                select(
                    func.coalesce(func.sum(SaleReturn.total_refund), 0)
                ).where(*return_filters)
            )
        )
    )
    gross_profit = money(
        as_decimal(
            db.scalar(
                select(func.coalesce(func.sum(SaleItem.profit), 0))
                .join(Sale, SaleItem.sale_id == Sale.id)
                .where(*sale_filters)
            )
        )
    )
    returns_profit_reduction = money(
        as_decimal(
            db.scalar(
                select(
                    func.coalesce(func.sum(SaleReturn.total_profit_reduction), 0)
                ).where(*return_filters)
            )
        )
    )
    total_items = sum(
        (values["quantity"] for values in product_totals.values()),
        Decimal("0"),
    )

    return MonthlyReport(
        year=year,
        month=month,
        period_start=period_start,
        period_end=period_end,
        sales_count=sales_count,
        total_items_sold=float(quantity(total_items)),
        gross_revenue=float(gross_revenue),
        returns_refunded=float(returns_refunded),
        total_revenue=float(money(gross_revenue - returns_refunded)),
        gross_profit=float(gross_profit),
        returns_profit_reduction=float(returns_profit_reduction),
        total_profit=float(money(gross_profit - returns_profit_reduction)),
        products=lines,
    )


@router.get(
    "/low-stock",
    response_model=list[ProductOut],
    summary="Productos por agotarse (existencia de 3 o menos)",
)
def low_stock_report(
    threshold: int = Query(
        default=LOW_STOCK_THRESHOLD,
        ge=0,
        le=1000000,
        description=(
            "Límite de existencia. Por defecto 3, que es la regla del negocio."
        ),
    ),
    db: Session = Depends(get_db),
) -> list[Product]:
    statement = (
        select(Product)
        .where(Product.stock <= Decimal(threshold))
        .order_by(Product.stock.asc(), Product.name.asc())
    )
    return list(db.scalars(statement))
