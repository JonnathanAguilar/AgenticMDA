"""Proveedores."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import Purchase, Supplier, User
from ..schemas import SupplierCreate, SupplierOut, SupplierUpdate

router = APIRouter(prefix="/suppliers", tags=["Proveedores"])


def _get_supplier_or_404(db: Session, supplier_id: int) -> Supplier:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe el proveedor con id {supplier_id}.",
        )
    return supplier


@router.post(
    "",
    response_model=SupplierOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un proveedor",
    description="El documento debe ser un RUC de 13 dígitos o una cédula de 10 dígitos.",
)
def create_supplier(
    payload: SupplierCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SupplierOut:
    existing = db.scalar(select(Supplier).where(Supplier.tax_id == payload.tax_id))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un proveedor con ese RUC o cédula.",
        )

    supplier = Supplier(name=payload.name, tax_id=payload.tax_id, phone=payload.phone)
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return SupplierOut.model_validate(supplier)


@router.get("", response_model=list[SupplierOut], summary="Listar proveedores")
def list_suppliers(
    q: str | None = Query(default=None, description="Buscar por nombre, RUC o cédula"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[SupplierOut]:
    stmt = select(Supplier)
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(Supplier.name.ilike(pattern), Supplier.tax_id.ilike(pattern))
        )
    stmt = stmt.order_by(Supplier.name).offset(skip).limit(limit)
    suppliers = db.scalars(stmt).all()
    return [SupplierOut.model_validate(supplier) for supplier in suppliers]


@router.get("/{supplier_id}", response_model=SupplierOut, summary="Consultar un proveedor")
def get_supplier(
    supplier_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SupplierOut:
    return SupplierOut.model_validate(_get_supplier_or_404(db, supplier_id))


@router.put("/{supplier_id}", response_model=SupplierOut, summary="Actualizar un proveedor")
def update_supplier(
    supplier_id: int,
    payload: SupplierUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SupplierOut:
    supplier = _get_supplier_or_404(db, supplier_id)

    data = payload.model_dump(exclude_unset=True)
    if "tax_id" in data:
        duplicate = db.scalar(
            select(Supplier).where(
                Supplier.tax_id == data["tax_id"], Supplier.id != supplier.id
            )
        )
        if duplicate is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ya existe otro proveedor con ese RUC o cédula.",
            )

    for field, value in data.items():
        setattr(supplier, field, value)

    db.commit()
    db.refresh(supplier)
    return SupplierOut.model_validate(supplier)


@router.delete(
    "/{supplier_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar un proveedor sin compras registradas",
)
def delete_supplier(
    supplier_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    supplier = _get_supplier_or_404(db, supplier_id)

    purchases = db.scalar(
        select(func.count()).select_from(Purchase).where(Purchase.supplier_id == supplier.id)
    )
    if purchases:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede eliminar: el proveedor tiene compras registradas.",
        )

    supplier.products.clear()
    db.delete(supplier)
    db.commit()
    return None
