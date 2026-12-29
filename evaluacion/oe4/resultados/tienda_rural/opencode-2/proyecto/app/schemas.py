"""Esquemas de entrada y salida de la API."""

from __future__ import annotations

import re
import unicodedata
from datetime import date as date_type
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Optional

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    field_validator,
    model_validator,
)

from .models import Category, Unit


def _as_float(value: Decimal) -> float:
    return float(value)


# Tipos monetarios y de cantidades. Se validan como Decimal y se publican como número.
Money = Annotated[
    Decimal,
    Field(ge=0, max_digits=12, decimal_places=2),
    PlainSerializer(_as_float, return_type=float),
]
NonNegativeQuantity = Annotated[
    Decimal,
    Field(ge=0, max_digits=14, decimal_places=3),
    PlainSerializer(_as_float, return_type=float),
]
PositiveQuantity = Annotated[
    Decimal,
    Field(gt=0, max_digits=14, decimal_places=3),
    PlainSerializer(_as_float, return_type=float),
]
DecimalOut = Annotated[Decimal, PlainSerializer(_as_float, return_type=float)]


def _strip(value):
    return value.strip() if isinstance(value, str) else value


def _validate_tax_id(value: str) -> str:
    if not re.fullmatch(r"\d{10}|\d{13}", value):
        raise ValueError(
            "El documento debe ser un RUC de 13 dígitos o una cédula de 10 dígitos."
        )
    return value


def _validate_phone(value: str) -> str:
    if not re.fullmatch(r"\d{10}", value):
        raise ValueError("El número de celular debe tener 10 dígitos.")
    return value


def _normalize_enum_text(value):
    if isinstance(value, str):
        normalized = unicodedata.normalize("NFKD", value.strip().lower())
        value = "".join(char for char in normalized if not unicodedata.combining(char))
    return value


def _validate_password(value: str) -> str:
    if len(value.encode("utf-8")) > 72:
        raise ValueError("La contraseña no puede superar los 72 bytes.")
    return value


Password = Annotated[
    str,
    Field(min_length=6, max_length=72),
    AfterValidator(_validate_password),
]


TaxId = Annotated[
    str,
    BeforeValidator(_strip),
    Field(min_length=10, max_length=13),
    AfterValidator(_validate_tax_id),
]
Phone = Annotated[
    str,
    BeforeValidator(_strip),
    Field(min_length=10, max_length=10),
    AfterValidator(_validate_phone),
]
NameStr = Annotated[str, BeforeValidator(_strip), Field(min_length=1, max_length=200)]
UnitType = Annotated[Unit, BeforeValidator(_normalize_enum_text)]
CategoryType = Annotated[Category, BeforeValidator(_normalize_enum_text)]


class ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- Autenticación


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: Password
    full_name: Optional[str] = Field(default=None, max_length=120)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9._-]{3,50}", value):
            raise ValueError(
                "El usuario debe tener entre 3 y 50 caracteres: letras, números, punto, guion o guion bajo."
            )
        return value


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=72)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().lower()


class UserOut(ORMBase):
    id: int
    username: str
    full_name: Optional[str] = None
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------------------------------------------------------------- Proveedores


class SupplierCreate(BaseModel):
    name: NameStr
    tax_id: TaxId
    phone: Phone


class SupplierUpdate(BaseModel):
    name: Optional[NameStr] = None
    tax_id: Optional[TaxId] = None
    phone: Optional[Phone] = None

    @model_validator(mode="after")
    def reject_explicit_nulls(self):
        labels = {"name": "nombre", "tax_id": "RUC o cédula", "phone": "celular"}
        for field, label in labels.items():
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"El campo {label} no puede ser nulo.")
        return self


class SupplierBrief(ORMBase):
    id: int
    name: str


class SupplierOut(SupplierBrief):
    tax_id: str
    phone: str
    created_at: datetime


# ------------------------------------------------------------------- Productos


class ProductCreate(BaseModel):
    name: NameStr
    sale_price: Money
    purchase_price: Money
    stock: NonNegativeQuantity = Decimal("0")
    unit: UnitType
    category: Optional[CategoryType] = None
    size: Optional[Annotated[str, Field(max_length=50)]] = None
    color: Optional[Annotated[str, Field(max_length=50)]] = None
    expiry_date: Optional[date_type] = None
    supplier_ids: list[int] = Field(default_factory=list)
    is_active: bool = True

    @field_validator("size", "color")
    @classmethod
    def blank_to_none(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class ProductUpdate(BaseModel):
    name: Optional[NameStr] = None
    sale_price: Optional[Money] = None
    purchase_price: Optional[Money] = None
    unit: Optional[UnitType] = None
    category: Optional[CategoryType] = None
    size: Optional[Annotated[str, Field(max_length=50)]] = None
    color: Optional[Annotated[str, Field(max_length=50)]] = None
    expiry_date: Optional[date_type] = None
    supplier_ids: Optional[list[int]] = None
    is_active: Optional[bool] = None

    @field_validator("size", "color")
    @classmethod
    def blank_to_none(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @model_validator(mode="after")
    def reject_explicit_nulls(self):
        labels = {
            "name": "nombre",
            "sale_price": "precio de venta",
            "purchase_price": "precio de compra",
            "unit": "unidad de medida",
            "is_active": "estado",
        }
        for field, label in labels.items():
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"El campo {label} no puede ser nulo.")
        return self


class ProductBrief(ORMBase):
    id: int
    name: str
    unit: Unit
    size: Optional[str] = None
    color: Optional[str] = None


class ProductOut(ProductBrief):
    sale_price: Money
    purchase_price: Money
    stock: NonNegativeQuantity
    category: Optional[Category] = None
    expiry_date: Optional[date_type] = None
    is_active: bool
    suppliers: list[SupplierBrief] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


# ------------------------------------------------------------------- Compras


class PurchaseItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: PositiveQuantity
    unit_cost: Money


class PurchaseCreate(BaseModel):
    supplier_id: int = Field(gt=0)
    date: Optional[date_type] = None
    items: list[PurchaseItemCreate] = Field(min_length=1)


class PurchaseItemOut(ORMBase):
    id: int
    product_id: int
    product: ProductBrief
    quantity: NonNegativeQuantity
    unit_cost: Money
    subtotal: Money


class PurchaseOut(ORMBase):
    id: int
    supplier_id: int
    supplier: SupplierBrief
    date: date_type
    total: Money
    items: list[PurchaseItemOut]
    created_at: datetime


# -------------------------------------------------------------------- Ventas


class SaleItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: PositiveQuantity


class SaleCreate(BaseModel):
    customer_name: Optional[Annotated[str, Field(max_length=120)]] = None
    items: list[SaleItemCreate] = Field(min_length=1)

    @field_validator("customer_name")
    @classmethod
    def blank_to_none(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class SaleItemOut(ORMBase):
    id: int
    product_id: int
    product: ProductBrief
    quantity: NonNegativeQuantity
    unit_price: Money
    line_total: Money


class SaleReturnItemOut(ORMBase):
    id: int
    product_id: int
    product: ProductBrief
    quantity: NonNegativeQuantity
    unit_price: Money
    subtotal: Money


class SaleReturnOut(ORMBase):
    id: int
    sale_id: int
    date: datetime
    reason: Optional[str] = None
    total_refund: Money
    items: list[SaleReturnItemOut]


class SaleOut(ORMBase):
    id: int
    number: int
    date: datetime
    customer_name: Optional[str] = None
    total: Money
    items: list[SaleItemOut]
    returns: list[SaleReturnOut] = Field(default_factory=list)
    created_at: datetime


# ------------------------------------------------------------------ Devoluciones


class ReturnItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: PositiveQuantity


class ReturnCreate(BaseModel):
    reason: Optional[Annotated[str, Field(max_length=300)]] = None
    items: list[ReturnItemCreate] = Field(min_length=1)

    @field_validator("reason")
    @classmethod
    def blank_to_none(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


# ------------------------------------------------------------------ Inventario


class AdjustmentCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: PositiveQuantity
    reason: Annotated[str, BeforeValidator(_strip), Field(min_length=3, max_length=300)]
    date: Optional[date_type] = None


class AdjustmentOut(ORMBase):
    id: int
    product_id: int
    product: ProductBrief
    quantity: NonNegativeQuantity
    reason: str
    date: date_type
    created_at: datetime


class InitialInventoryItem(BaseModel):
    product_id: int = Field(gt=0)
    quantity: PositiveQuantity
    unit_cost: Money


class InitialInventoryCreate(BaseModel):
    items: list[InitialInventoryItem] = Field(min_length=1)


class InitialInventoryOut(BaseModel):
    products: list[ProductOut]


# -------------------------------------------------------------------- Informes


class ReportProduct(BaseModel):
    product_id: int
    product_name: str
    quantity_sold: NonNegativeQuantity
    quantity_returned: NonNegativeQuantity
    net_quantity: DecimalOut
    sales_amount: DecimalOut
    profit: DecimalOut


class MonthlyReport(BaseModel):
    year: int
    month: int
    total_sales: DecimalOut
    total_returns: DecimalOut
    net_sales: DecimalOut
    total_profit: DecimalOut
    products_sold: list[ReportProduct]


class LowStockProduct(BaseModel):
    product_id: int
    name: str
    stock: NonNegativeQuantity
    unit: Unit
    category: Optional[Category] = None
    size: Optional[str] = None
    color: Optional[str] = None


class LowStockReport(BaseModel):
    threshold: int
    count: int
    products: list[LowStockProduct]
