"""Catálogo de productos e inventario disponible."""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import local_today
from ..database import get_db
from ..models import (
    Loss,
    Product,
    PurchaseItem,
    ReturnItem,
    SaleItem,
    Supplier,
    MovementType,
    product_suppliers,
)
from ..schemas import ProductCreate, ProductOut, ProductUpdate
from ..services import add_movement
from ..services import quantity as quantize_quantity

router = APIRouter(prefix="/products", tags=["Productos"])


def _resolve_suppliers(db: Session, supplier_ids: list[int]) -> list[Supplier]:
    if not supplier_ids:
        return []
    found = list(
        db.scalars(select(Supplier).where(Supplier.id.in_(supplier_ids)))
    )
    by_id = {supplier.id: supplier for supplier in found}
    missing = [
        str(supplier_id)
        for supplier_id in supplier_ids
        if supplier_id not in by_id
    ]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Proveedor(es) no encontrado(s): " + ", ".join(missing) + ".",
        )
    return [by_id[supplier_id] for supplier_id in supplier_ids]


@router.get("", response_model=list[ProductOut], summary="Lista o busca productos")
def list_products(
    search: str | None = Query(
        default=None, description="Busca por nombre del producto."
    ),
    low_stock: bool = Query(
        default=False, description="Muestra solo productos con existencia de 3 o menos."
    ),
    category: str | None = Query(default=None, description="Filtra por categoría."),
    supplier_id: int | None = Query(
        default=None, description="Filtra por proveedor habitual."
    ),
    db: Session = Depends(get_db),
) -> list[Product]:
    statement = select(Product)
    if search:
        statement = statement.where(Product.name.ilike(f"%{search.strip()}%"))
    if low_stock:
        statement = statement.where(Product.stock <= Decimal("3"))
    if category:
        statement = statement.where(Product.category.ilike(category.strip()))
    if supplier_id is not None:
        statement = statement.where(Product.suppliers.any(Supplier.id == supplier_id))
    statement = statement.order_by(Product.name.asc(), Product.id.asc())
    return list(db.scalars(statement))


@router.post(
    "",
    response_model=ProductOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra un producto con su existencia y costo iniciales",
    description=(
        "Al traer un producto nuevo se registra directamente con la cantidad "
        "comprada y el precio de compra. Para ropa, use talla y color para "
        "distinguir cada combinación."
    ),
)
def create_product(
    payload: ProductCreate, db: Session = Depends(get_db)
) -> Product:
    suppliers = _resolve_suppliers(db, payload.supplier_ids)
    stock = quantize_quantity(payload.initial_stock)
    product = Product(
        name=payload.name,
        sale_price=payload.sale_price,
        purchase_price=payload.purchase_price,
        stock=stock,
        unit=payload.unit,
        size=payload.size,
        color=payload.color,
        expiration_date=payload.expiration_date,
        category=payload.category,
        suppliers=suppliers,
    )
    db.add(product)
    db.flush()
    if stock > 0:
        add_movement(
            db,
            product=product,
            movement_type=MovementType.INITIAL,
            delta=stock,
            stock_after=product.stock,
            unit_cost=product.purchase_price,
            reason="Inventario inicial",
            reference_type="initial",
            reference_id=None,
            movement_date=local_today(),
        )
    db.commit()
    return product


@router.get("/{product_id}", response_model=ProductOut, summary="Obtiene un producto")
def get_product(product_id: int, db: Session = Depends(get_db)) -> Product:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Producto no encontrado.",
        )
    return product


def _update_product(
    product_id: int, payload: ProductUpdate, db: Session
) -> Product:
    product = db.scalar(
        select(Product).where(Product.id == product_id).with_for_update()
    )
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Producto no encontrado.",
        )

    data = payload.model_dump(exclude_unset=True)
    supplier_ids_present = "supplier_ids" in data
    supplier_ids = data.pop("supplier_ids", None)

    for required_field in ("name", "sale_price", "purchase_price", "unit"):
        if required_field in data and data[required_field] is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"El campo '{required_field}' no puede ser nulo. "
                    "Use PUT con el valor que desea conservar."
                ),
            )

    if supplier_ids_present:
        if supplier_ids is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "supplier_ids no puede ser nulo; envíe [] para quitar todos "
                    "los proveedores."
                ),
            )
        product.suppliers = _resolve_suppliers(db, supplier_ids)

    for field, value in data.items():
        setattr(product, field, value)

    db.commit()
    return product


@router.put(
    "/{product_id}",
    response_model=ProductOut,
    summary="Actualiza un producto",
    description=(
        "La existencia no se modifica aquí: use compras, inventario inicial o "
        "descuentos por daño/vencimiento."
    ),
)
def update_product(
    product_id: int, payload: ProductUpdate, db: Session = Depends(get_db)
) -> Product:
    return _update_product(product_id, payload, db)


@router.patch(
    "/{product_id}",
    response_model=ProductOut,
    summary="Actualiza parcialmente un producto",
)
def patch_product(
    product_id: int, payload: ProductUpdate, db: Session = Depends(get_db)
) -> Product:
    return _update_product(product_id, payload, db)


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Elimina un producto sin historial",
)
def delete_product(product_id: int, db: Session = Depends(get_db)) -> Response:
    product = db.scalar(
        select(Product).where(Product.id == product_id).with_for_update()
    )
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Producto no encontrado.",
        )

    references = 0
    for model in (SaleItem, PurchaseItem, ReturnItem, Loss):
        references += (
            db.scalar(
                select(func.count(model.id)).where(model.product_id == product_id)
            )
            or 0
        )
    if references:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "No se puede eliminar el producto porque tiene ventas, compras, "
                "devoluciones o descuentos registrados."
            ),
        )

    db.execute(
        delete(product_suppliers).where(
            product_suppliers.c.product_id == product_id
        )
    )
    db.delete(product)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
