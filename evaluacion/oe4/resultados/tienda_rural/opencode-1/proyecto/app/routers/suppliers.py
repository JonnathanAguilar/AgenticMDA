"""Proveedores de la tienda."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Purchase, Supplier, product_suppliers
from ..schemas import SupplierCreate, SupplierOut, SupplierUpdate

router = APIRouter(prefix="/suppliers", tags=["Proveedores"])


@router.get("", response_model=list[SupplierOut], summary="Lista o busca proveedores")
def list_suppliers(
    search: str | None = Query(
        default=None, description="Busca por nombre, RUC/cédula o celular."
    ),
    db: Session = Depends(get_db),
) -> list[Supplier]:
    statement = select(Supplier)
    if search:
        pattern = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                Supplier.name.ilike(pattern),
                Supplier.tax_id.ilike(pattern),
                Supplier.phone.ilike(pattern),
            )
        )
    statement = statement.order_by(Supplier.name.asc(), Supplier.id.asc())
    return list(db.scalars(statement))


@router.post(
    "",
    response_model=SupplierOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra un proveedor",
)
def create_supplier(
    payload: SupplierCreate, db: Session = Depends(get_db)
) -> Supplier:
    if db.scalar(select(Supplier).where(Supplier.tax_id == payload.tax_id)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un proveedor con ese RUC o cédula.",
        )
    supplier = Supplier(
        name=payload.name, tax_id=payload.tax_id, phone=payload.phone
    )
    db.add(supplier)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un proveedor con ese RUC o cédula.",
        ) from exc
    return supplier


@router.get("/{supplier_id}", response_model=SupplierOut, summary="Obtiene un proveedor")
def get_supplier(supplier_id: int, db: Session = Depends(get_db)) -> Supplier:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Proveedor no encontrado.",
        )
    return supplier


def _update_supplier(
    supplier_id: int, payload: SupplierUpdate, db: Session
) -> Supplier:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Proveedor no encontrado.",
        )
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El nombre del proveedor no puede ser nulo.",
        )
    if "tax_id" in data and data["tax_id"] is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El RUC o cédula no puede ser nulo.",
        )
    if "phone" in data and data["phone"] is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El celular no puede ser nulo.",
        )
    if data.get("tax_id"):
        duplicate = db.scalar(
            select(Supplier).where(
                Supplier.tax_id == data["tax_id"],
                Supplier.id != supplier.id,
            )
        )
        if duplicate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ya existe otro proveedor con ese RUC o cédula.",
            )
    for field, value in data.items():
        setattr(supplier, field, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe otro proveedor con ese RUC o cédula.",
        ) from exc
    return supplier


@router.put(
    "/{supplier_id}",
    response_model=SupplierOut,
    summary="Actualiza un proveedor",
)
def update_supplier(
    supplier_id: int, payload: SupplierUpdate, db: Session = Depends(get_db)
) -> Supplier:
    return _update_supplier(supplier_id, payload, db)


@router.patch(
    "/{supplier_id}",
    response_model=SupplierOut,
    summary="Actualiza parcialmente un proveedor",
)
def patch_supplier(
    supplier_id: int, payload: SupplierUpdate, db: Session = Depends(get_db)
) -> Supplier:
    return _update_supplier(supplier_id, payload, db)


@router.delete(
    "/{supplier_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Elimina un proveedor sin compras registradas",
)
def delete_supplier(
    supplier_id: int, db: Session = Depends(get_db)
) -> Response:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Proveedor no encontrado.",
        )
    purchases = db.scalar(
        select(func.count(Purchase.id)).where(Purchase.supplier_id == supplier_id)
    )
    if purchases:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "No se puede eliminar el proveedor porque tiene compras "
                "registradas."
            ),
        )
    db.execute(
        delete(product_suppliers).where(
            product_suppliers.c.supplier_id == supplier_id
        )
    )
    db.delete(supplier)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
