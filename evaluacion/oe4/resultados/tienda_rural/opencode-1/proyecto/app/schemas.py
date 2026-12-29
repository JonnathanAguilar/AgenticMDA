"""Esquemas de entrada y salida de la API."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from .models import MovementType, Unit

# ---------------------------------------------------------------------------
# Tipos comunes
# ---------------------------------------------------------------------------

Money = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
NonNegativeMoney = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Quantity = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]
NonNegativeQuantity = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=3)]

_UNIT_ALIASES = {
    "libra": "libra",
    "libras": "libra",
    "lb": "libra",
    "kilo": "kilo",
    "kilos": "kilo",
    "kilogramo": "kilo",
    "kilogramos": "kilo",
    "kg": "kilo",
    "unidad": "unidad",
    "unidades": "unidad",
    "u": "unidad",
    "galon": "galon",
    "galones": "galon",
    "gal": "galon",
    "litro": "litro",
    "litros": "litro",
    "l": "litro",
}


def _clean_text(value: object) -> str:
    if value is None:
        raise ValueError("Este campo es obligatorio y no puede estar vacío.")
    text = str(value).strip()
    if not text:
        raise ValueError("El texto no puede estar vacío.")
    return text


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _normalize_unit(value: object) -> Unit:
    if isinstance(value, Unit):
        return value
    text = str(value).strip().lower()
    for original, replacement in (
        ("á", "a"),
        ("é", "e"),
        ("í", "i"),
        ("ó", "o"),
        ("ú", "u"),
    ):
        text = text.replace(original, replacement)
    if text in _UNIT_ALIASES:
        return Unit(_UNIT_ALIASES[text])
    raise ValueError(
        "Unidad inválida. Use una de: libra, kilo, unidad, galon o litro."
    )


def _normalize_digits(value: object) -> str:
    return re.sub(r"[\s.\-]", "", str(value).strip())


def _validate_tax_id(value: object) -> str:
    digits = _normalize_digits(value)
    if not re.fullmatch(r"(?:\d{10}|\d{13})", digits):
        raise ValueError(
            "El RUC debe tener 13 dígitos o la cédula 10 dígitos (solo números)."
        )
    return digits


def _validate_phone(value: object) -> str:
    digits = _normalize_digits(value)
    if not re.fullmatch(r"\d{10}", digits):
        raise ValueError("El celular debe tener 10 dígitos (solo números).")
    return digits


def _dedupe_ids(values: list[int], field_name: str) -> list[int]:
    seen: set[int] = set()
    result: list[int] = []
    for value in values:
        if value <= 0:
            raise ValueError(f"Los identificadores de {field_name} deben ser positivos.")
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Autenticación y usuarios
# ---------------------------------------------------------------------------


class UserOut(ORMModel):
    id: int
    username: str
    full_name: str | None = None
    created_at: datetime


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50, examples=["reina"])
    full_name: str | None = Field(default=None, max_length=120, examples=["Reina del Cisne"])
    password: str = Field(min_length=4, max_length=128, examples=["clave-segura"])

    @field_validator("username", mode="before")
    @classmethod
    def normalize_username(cls, value: object) -> str:
        if value is None:
            raise ValueError("El usuario es obligatorio.")
        text = str(value).strip().lower()
        if not re.fullmatch(r"[a-z0-9._-]{3,50}", text):
            raise ValueError(
                "El usuario debe tener entre 3 y 50 caracteres y solo puede "
                "contener letras, números, punto, guion o guion bajo."
            )
        return text

    @field_validator("full_name", mode="before")
    @classmethod
    def normalize_full_name(cls, value: object) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50, examples=["reina"])
    password: str = Field(min_length=1, max_length=128, examples=["clave-segura"])

    @field_validator("username", mode="before")
    @classmethod
    def normalize_username(cls, value: object) -> str:
        if value is None:
            raise ValueError("El usuario es obligatorio.")
        return str(value).strip().lower()


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserOut


class AuthStatus(BaseModel):
    needs_setup: bool


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=4, max_length=128)


# ---------------------------------------------------------------------------
# Proveedores
# ---------------------------------------------------------------------------


class SupplierBrief(ORMModel):
    id: int
    name: str
    tax_id: str
    phone: str


class SupplierOut(SupplierBrief):
    document_type: str
    created_at: datetime


class SupplierCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120, examples=["Distribuidora El Cisne"])
    tax_id: str = Field(
        min_length=10,
        max_length=13,
        examples=["1101234567"],
        description="Cédula de 10 dígitos o RUC de 13 dígitos.",
    )
    phone: str = Field(
        min_length=10,
        max_length=10,
        examples=["0991234567"],
        description="Celular de 10 dígitos.",
    )

    @field_validator("name", mode="before")
    @classmethod
    def clean_name(cls, value: object) -> str:
        return _clean_text(value)

    @field_validator("tax_id", mode="before")
    @classmethod
    def validate_tax_id(cls, value: object) -> str:
        return _validate_tax_id(value)

    @field_validator("phone", mode="before")
    @classmethod
    def validate_phone(cls, value: object) -> str:
        return _validate_phone(value)


class SupplierUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    tax_id: str | None = Field(default=None, min_length=10, max_length=13)
    phone: str | None = Field(default=None, min_length=10, max_length=10)

    @field_validator("name", mode="before")
    @classmethod
    def clean_name(cls, value: object) -> str | None:
        if value is None:
            return None
        return _clean_text(value)

    @field_validator("tax_id", mode="before")
    @classmethod
    def validate_tax_id(cls, value: object) -> str | None:
        if value is None:
            return None
        return _validate_tax_id(value)

    @field_validator("phone", mode="before")
    @classmethod
    def validate_phone(cls, value: object) -> str | None:
        if value is None:
            return None
        return _validate_phone(value)


# ---------------------------------------------------------------------------
# Productos
# ---------------------------------------------------------------------------


class ProductBrief(ORMModel):
    id: int
    name: str
    sale_price: float
    stock: float
    unit: Unit
    size: str | None = None
    color: str | None = None


class ProductOut(ProductBrief):
    purchase_price: float
    expiration_date: date | None = None
    category: str | None = None
    low_stock: bool
    suppliers: list[SupplierBrief] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ProductCreate(BaseModel):
    name: str = Field(
        min_length=1,
        max_length=160,
        examples=["Arroz flor"],
        description="Para ropa, registre aquí la prenda; talla y color van aparte.",
    )
    sale_price: Money = Field(examples=[1.25], description="Precio de venta actual.")
    purchase_price: NonNegativeMoney = Field(
        default=Decimal("0"),
        examples=[0.95],
        description="Precio al que se compró (costo actual).",
    )
    unit: Unit = Field(examples=["libra"])
    initial_stock: NonNegativeQuantity = Field(
        default=Decimal("0"),
        examples=[10],
        description="Existencia inicial que ya se tiene en la tienda.",
    )
    size: str | None = Field(default=None, max_length=40, examples=["M"])
    color: str | None = Field(default=None, max_length=40, examples=["azul"])
    expiration_date: date | None = Field(default=None, examples=["2026-12-31"])
    category: str | None = Field(
        default=None,
        max_length=40,
        examples=["abarrotes"],
        description="Opcional: abarrotes, papelería, ropa u otra categoría.",
    )
    supplier_ids: list[int] = Field(
        default_factory=list,
        description="Proveedores habituales del producto (opcional).",
    )

    @field_validator("name", mode="before")
    @classmethod
    def clean_name(cls, value: object) -> str:
        return _clean_text(value)

    @field_validator("unit", mode="before")
    @classmethod
    def normalize_unit(cls, value: object) -> Unit:
        return _normalize_unit(value)

    @field_validator("size", "color", "category", mode="before")
    @classmethod
    def clean_optional(cls, value: object) -> str | None:
        if value is None:
            return None
        return _clean_optional_text(str(value))

    @field_validator("supplier_ids")
    @classmethod
    def dedupe_suppliers(cls, value: list[int]) -> list[int]:
        return _dedupe_ids(value, "proveedores")


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    sale_price: Money | None = None
    purchase_price: NonNegativeMoney | None = None
    unit: Unit | None = None
    size: str | None = Field(default=None, max_length=40)
    color: str | None = Field(default=None, max_length=40)
    expiration_date: date | None = None
    category: str | None = Field(default=None, max_length=40)
    supplier_ids: list[int] | None = None

    @field_validator("name", mode="before")
    @classmethod
    def clean_name(cls, value: object) -> str | None:
        if value is None:
            return None
        return _clean_text(value)

    @field_validator("unit", mode="before")
    @classmethod
    def normalize_unit(cls, value: object) -> Unit | None:
        if value is None:
            return None
        return _normalize_unit(value)

    @field_validator("size", "color", "category", mode="before")
    @classmethod
    def clean_optional(cls, value: object) -> str | None:
        if value is None:
            return None
        return _clean_optional_text(str(value))

    @field_validator("supplier_ids")
    @classmethod
    def dedupe_suppliers(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        return _dedupe_ids(value, "proveedores")


# ---------------------------------------------------------------------------
# Compras
# ---------------------------------------------------------------------------


class PurchaseItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: Quantity = Field(examples=[12])
    unit_cost: NonNegativeMoney = Field(examples=[0.95])


class PurchaseCreate(BaseModel):
    supplier_id: int = Field(gt=0)
    purchase_date: date | None = Field(
        default=None, description="Fecha de la compra. Si se omite, se usa hoy."
    )
    notes: str | None = Field(default=None, max_length=500)
    items: list[PurchaseItemCreate] = Field(min_length=1)

    @field_validator("notes", mode="before")
    @classmethod
    def clean_notes(cls, value: object) -> str | None:
        if value is None:
            return None
        return _clean_optional_text(str(value))

    @model_validator(mode="after")
    def no_duplicate_products(self) -> "PurchaseCreate":
        seen: set[int] = set()
        for item in self.items:
            if item.product_id in seen:
                raise ValueError(
                    "No se puede repetir el mismo producto en una compra; "
                    "junte las cantidades en una sola línea."
                )
            seen.add(item.product_id)
        return self


class PurchaseItemOut(ORMModel):
    id: int
    product_id: int
    product: ProductBrief
    quantity: float
    unit_cost: float
    subtotal: float


class PurchaseOut(ORMModel):
    id: int
    supplier_id: int
    supplier: SupplierBrief
    purchase_date: date
    total: float
    notes: str | None = None
    items: list[PurchaseItemOut]
    created_at: datetime


# ---------------------------------------------------------------------------
# Inventario
# ---------------------------------------------------------------------------


class InitialStockCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: Quantity
    unit_cost: NonNegativeMoney
    entry_date: date | None = Field(
        default=None, description="Fecha del inventario. Si se omite, se usa hoy."
    )


class LossCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: Quantity
    reason: str = Field(
        min_length=1,
        max_length=255,
        examples=["Producto vencido"],
        description="Motivo por el que se descuenta la existencia.",
    )
    notes: str | None = Field(default=None, max_length=500)
    loss_date: date | None = Field(
        default=None, description="Fecha del descuento. Si se omite, se usa hoy."
    )

    @field_validator("reason", mode="before")
    @classmethod
    def clean_reason(cls, value: object) -> str:
        return _clean_text(value)

    @field_validator("notes", mode="before")
    @classmethod
    def clean_notes(cls, value: object) -> str | None:
        if value is None:
            return None
        return _clean_optional_text(str(value))


class LossOut(ORMModel):
    id: int
    product_id: int
    product: ProductBrief
    quantity: float
    reason: str
    notes: str | None = None
    loss_date: date
    created_at: datetime


class InventoryMovementOut(ORMModel):
    id: int
    product_id: int
    product: ProductBrief
    movement_type: MovementType
    quantity_delta: float
    stock_after: float
    unit_cost: float | None = None
    reason: str | None = None
    reference_type: str | None = None
    reference_id: int | None = None
    movement_date: date
    created_at: datetime


# ---------------------------------------------------------------------------
# Devoluciones
# ---------------------------------------------------------------------------


class ReturnItemCreate(BaseModel):
    sale_item_id: int | None = Field(
        default=None,
        gt=0,
        description="Línea exacta de la venta. Alternativa a product_id.",
    )
    product_id: int | None = Field(
        default=None,
        gt=0,
        description=(
            "Producto devuelto. Se usa cuando el producto aparece una sola vez "
            "en la venta."
        ),
    )
    quantity: Quantity

    @model_validator(mode="after")
    def require_identifier(self) -> "ReturnItemCreate":
        if self.sale_item_id is None and self.product_id is None:
            raise ValueError(
                "Indique sale_item_id o product_id para saber qué producto se "
                "devuelve."
            )
        return self


class ReturnCreate(BaseModel):
    items: list[ReturnItemCreate] = Field(min_length=1)
    reason: str | None = Field(default=None, max_length=255)

    @field_validator("reason", mode="before")
    @classmethod
    def clean_reason(cls, value: object) -> str | None:
        if value is None:
            return None
        return _clean_optional_text(str(value))

    @model_validator(mode="after")
    def no_duplicate_items(self) -> "ReturnCreate":
        seen_lines: set[int] = set()
        seen_products: set[int] = set()
        for item in self.items:
            if item.sale_item_id is not None:
                if item.sale_item_id in seen_lines:
                    raise ValueError(
                        "No se puede repetir la misma línea de venta en una "
                        "devolución."
                    )
                seen_lines.add(item.sale_item_id)
            if item.product_id is not None:
                if item.product_id in seen_products:
                    raise ValueError(
                        "No se puede repetir el mismo producto en una devolución; "
                        "junte las cantidades en una sola línea."
                    )
                seen_products.add(item.product_id)
        return self


class ReturnCreateWithSale(ReturnCreate):
    sale_id: int = Field(gt=0, description="Venta a la que pertenece la devolución.")



class ReturnItemOut(ORMModel):
    id: int
    sale_item_id: int
    product_id: int
    product: ProductBrief
    quantity: float
    unit_price: float
    unit_cost: float
    refund: float
    profit_reduction: float


class ReturnOut(ORMModel):
    id: int
    sale_id: int
    return_date: date
    reason: str | None = None
    total_refund: float
    total_profit_reduction: float
    items: list[ReturnItemOut]
    created_at: datetime


# ---------------------------------------------------------------------------
# Ventas
# ---------------------------------------------------------------------------


class SaleItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: Quantity = Field(examples=[1.5])


class SaleCreate(BaseModel):
    customer_name: str | None = Field(
        default=None,
        max_length=160,
        description="Nombre del cliente cuando pide nota de venta.",
    )
    items: list[SaleItemCreate] = Field(min_length=1)

    @field_validator("customer_name", mode="before")
    @classmethod
    def clean_customer_name(cls, value: object) -> str | None:
        if value is None:
            return None
        return _clean_optional_text(str(value))

    @model_validator(mode="after")
    def no_duplicate_products(self) -> "SaleCreate":
        seen: set[int] = set()
        for item in self.items:
            if item.product_id in seen:
                raise ValueError(
                    "No se puede repetir el mismo producto en una venta; "
                    "junte las cantidades en una sola línea."
                )
            seen.add(item.product_id)
        return self


class SaleItemOut(ORMModel):
    id: int
    product_id: int
    product: ProductBrief
    quantity: float
    unit_price: float
    unit_cost: float
    subtotal: float
    profit: float
    returned_quantity: float
    available_to_return: float


class SaleOut(ORMModel):
    id: int
    number: int
    sale_date: date
    customer_name: str | None = None
    total: float
    profit: float
    items: list[SaleItemOut]
    returns: list[ReturnOut] = Field(default_factory=list)
    created_at: datetime


# ---------------------------------------------------------------------------
# Reportes
# ---------------------------------------------------------------------------


class ProductSalesLine(BaseModel):
    product_id: int
    product_name: str
    quantity_sold: float
    revenue: float
    profit: float


class MonthlyReport(BaseModel):
    year: int
    month: int
    period_start: date
    period_end: date
    sales_count: int
    total_items_sold: float
    gross_revenue: float
    returns_refunded: float
    total_revenue: float
    gross_profit: float
    returns_profit_reduction: float
    total_profit: float
    products: list[ProductSalesLine]
