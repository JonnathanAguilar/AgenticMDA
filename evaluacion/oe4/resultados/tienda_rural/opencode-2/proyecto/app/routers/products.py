"""Productos e inventario disponible."""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import Category, Product, Supplier, Unit, User
from ..schemas import ProductCreate, ProductOut, ProductUpdate

router = APIRouter(prefix="/products", tags=["Productos"])


def get_product_or_404(db: Session, product_id: int) -> Product:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe el producto con id {product_id}.",
        )
    return product


def resolve_suppliers(db: Session, supplier_ids: list[int]) -> list[Supplier]:
    if not supplier_ids:
        return []

    unique_ids = list(dict.fromkeys(supplier_ids))
    suppliers = db.scalars(select(Supplier).where(Supplier.id.in_(unique_ids))).all()
    found = {supplier.id for supplier in suppliers}
    missing = [supplier_id for supplier_id in unique_ids if supplier_id not in found]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe el proveedor con id {missing[0]}.",
        )
    return list(suppliers)


@router.post(
    "",
    response_model=ProductOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un producto",
    description=(
        "Para un producto nuevo se registra directamente la existencia inicial "
        "(stock) y el precio de compra. En ropa, cada combinación de prenda, "
        "talla y color es un producto distinto."
    ),
)
def create_product(
    payload: ProductCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProductOut:
    suppliers = resolve_suppliers(db, payload.supplier_ids)

    product = Product(
        name=payload.name,
        sale_price=payload.sale_price,
        purchase_price=payload.purchase_price,
        stock=payload.stock,
        unit=payload.unit,
        category=payload.category,
        size=payload.size,
        color=payload.color,
        expiry_date=payload.expiry_date,
        is_active=payload.is_active,
    )
    product.suppliers = suppliers

    db.add(product)
    db.commit()
    db.refresh(product)
    return ProductOut.model_validate(product)


@router.get("", response_model=list[ProductOut], summary="Listar productos")
def list_products(
    q: str | None = Query(default=None, description="Buscar por nombre"),
    category: Category | None = Query(default=None),
    unit: Unit | None = Query(default=None),
    low_stock: bool = Query(
        default=False, description="Solo productos con existencia de 3 o menos"
    ),
    include_inactive: bool = Query(default=False),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ProductOut]:
    stmt = select(Product)
    if q:
        stmt = stmt.where(Product.name.ilike(f"%{q.strip()}%"))
    if category is not None:
        stmt = stmt.where(Product.category == category)
    if unit is not None:
        stmt = stmt.where(Product.unit == unit)
    if low_stock:
        stmt = stmt.where(Product.stock <= Decimal("3"))
    if not include_inactive:
        stmt = stmt.where(Product.is_active.is_(True))

    stmt = stmt.order_by(Product.name, Product.id).offset(skip).limit(limit)
    products = db.scalars(stmt).all()
    return [ProductOut.model_validate(product) for product in products]


@router.get("/{product_id}", response_model=ProductOut, summary="Consultar un producto")
def get_product(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProductOut:
    return ProductOut.model_validate(get_product_or_404(db, product_id))


@router.put("/{product_id}", response_model=ProductOut, summary="Actualizar un producto")
def update_product(
    product_id: int,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProductOut:
    product = get_product_or_404(db, product_id)
    data = payload.model_dump(exclude_unset=True)

    supplier_ids = data.pop("supplier_ids", None)
    if supplier_ids is not None:
        product.suppliers = resolve_suppliers(db, supplier_ids)

    for field, value in data.items():
        setattr(product, field, value)

    db.commit()
    db.refresh(product)
    return ProductOut.model_validate(product)


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Dar de baja un producto",
    description=(
        "El producto deja de ofrecerse en caja, pero se conserva su historial de "
        "ventas, compras y devoluciones."
    ),
)
def deactivate_product(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    product = get_product_or_404(db, product_id)
    product.is_active = False
    db.commit()
    return None
