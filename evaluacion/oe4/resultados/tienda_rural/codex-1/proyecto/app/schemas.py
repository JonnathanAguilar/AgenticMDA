from pydantic import BaseModel, Field, ConfigDict, field_validator
from decimal import Decimal
from datetime import date, datetime
from typing import Literal

class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=8, max_length=128)
class Token(BaseModel): access_token: str; token_type: str = "bearer"
class SupplierIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    document: str
    phone: str
    @field_validator('document')
    @classmethod
    def valid_document(cls, v):
        if not (v.isdigit() and len(v) in (10,13)): raise ValueError('RUC debe tener 13 dígitos o cédula 10 dígitos')
        return v
    @field_validator('phone')
    @classmethod
    def valid_phone(cls, v):
        if not (v.isdigit() and len(v)==10): raise ValueError('El celular debe tener 10 dígitos')
        return v
class ProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    unit: Literal['libra','kilo','unidad','galón','litro']
    sale_price: Decimal = Field(ge=0)
    cost_price: Decimal = Field(ge=0)
    stock: Decimal = Field(ge=0)
    supplier_id: int | None = None
    expiry_date: date | None = None
    size: str | None = Field(default=None, max_length=40)
    color: str | None = Field(default=None, max_length=60)
class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    unit: Literal['libra','kilo','unidad','galón','litro'] | None = None
    sale_price: Decimal | None = Field(default=None, ge=0)
    cost_price: Decimal | None = Field(default=None, ge=0)
    expiry_date: date | None = None
    size: str | None = Field(default=None, max_length=40)
    color: str | None = Field(default=None, max_length=60)
class LineIn(BaseModel): product_id: int; quantity: Decimal = Field(gt=0)
class PurchaseLineIn(LineIn): unit_cost: Decimal = Field(ge=0)
class PurchaseIn(BaseModel): supplier_id: int; lines: list[PurchaseLineIn] = Field(min_length=1); purchased_at: datetime | None = None
class SaleIn(BaseModel): customer_name: str | None = Field(default=None, max_length=200); lines: list[LineIn] = Field(min_length=1)
class ReturnIn(BaseModel): sale_id: int; product_id: int; quantity: Decimal = Field(gt=0); reason: str | None = Field(default=None, max_length=300)
class AdjustmentIn(BaseModel): product_id: int; quantity: Decimal = Field(gt=0); reason: str = Field(min_length=1, max_length=300)
