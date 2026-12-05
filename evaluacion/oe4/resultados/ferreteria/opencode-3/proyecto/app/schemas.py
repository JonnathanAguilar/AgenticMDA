"""Esquemas de entrada y salida de la API (documentados en OpenAPI)."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .utils import hoy_local

# ---------------------------------------------------------------------------
# Tipos auxiliares
# ---------------------------------------------------------------------------
Monto = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
MontoPositivo = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
Cantidad = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]
CantidadNoNegativa = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=3)]

Unidad = str

UNIDADES_VALIDAS = {
    "UNIDAD",
    "LITRO",
    "GALON",
    "METRO",
    "ROLLO",
    "VOLQUETADA",
    "KILO",
    "BULTO",
    "SACO",
    "DOCENA",
    "CAJA",
    "TABLA",
}
ALIASES_UNIDAD = {
    "UNIDADES": "UNIDAD",
    "LITROS": "LITRO",
    "GALONES": "GALON",
    "METROS": "METRO",
    "ROLLOS": "ROLLO",
    "VOLQUETADAS": "VOLQUETADA",
    "KILOS": "KILO",
    "BULTOS": "BULTO",
    "SACOS": "SACO",
    "DOCENAS": "DOCENA",
    "CAJAS": "CAJA",
    "TABLAS": "TABLA",
}

IVA_VALIDOS = (Decimal("0"), Decimal("5"), Decimal("15"))


def _normalizar_unidad(valor: object) -> object:
    if valor is None:
        return valor
    normalizada = str(valor).strip().upper().replace("_", " ")
    normalizada = ALIASES_UNIDAD.get(normalizada, normalizada)
    if normalizada not in UNIDADES_VALIDAS:
        raise ValueError(
            "La unidad debe ser UNIDAD, LITRO, GALON, METRO, ROLLO, VOLQUETADA, "
            "KILO, BULTO, SACO, DOCENA, CAJA o TABLA"
        )
    return normalizada


def _normalizar_tipo_venta(valor: object) -> object:
    if not isinstance(valor, str):
        return valor
    normalizado = valor.strip().upper().replace("-", "_").replace(" ", "_")
    aliases = {
        "NOTA": "NOTA_VENTA",
        "NOTAVENTA": "NOTA_VENTA",
        "NOTA_DE_VENTA": "NOTA_VENTA",
        "FACTURACION_ELECTRONICA": "FACTURA",
    }
    return aliases.get(normalizado, normalizado)


def _normalizar_tipo_compra(valor: object) -> object:
    if not isinstance(valor, str):
        return valor
    normalizado = valor.strip().upper()
    aliases = {"PROVEEDORES": "PROVEEDOR", "COMPRA_PERSONAL": "PERSONAL"}
    return aliases.get(normalizado, normalizado)


def _validar_iva(valor: Optional[Decimal]) -> Optional[Decimal]:
    if valor is None:
        return valor
    if Decimal(str(valor)) not in IVA_VALIDOS:
        raise ValueError("El IVA debe ser 0, 5 o 15 por ciento")
    return valor


def _validar_descuento(valor: Optional[int]) -> Optional[int]:
    if valor is None:
        return valor
    if valor not in (0, 2, 3):
        raise ValueError("El descuento solo puede ser 0, 2 o 3 por ciento")
    return valor


def _texto_no_vacio(valor: object) -> object:
    if valor is None:
        return valor
    limpio = str(valor).strip()
    if not limpio:
        raise ValueError("Este campo no puede estar vacío")
    return limpio


# ---------------------------------------------------------------------------
# Autenticación y usuarios
# ---------------------------------------------------------------------------
class UsuarioCreate(BaseModel):
    nombre: str = Field(min_length=1, max_length=150, description="Nombre completo de la persona")
    usuario: str = Field(min_length=3, max_length=80, description="Nombre de usuario para ingresar")
    password: str = Field(min_length=4, max_length=128, description="Contraseña")

    @field_validator("nombre", "usuario")
    @classmethod
    def validar_texto(cls, valor: object) -> object:
        return _texto_no_vacio(valor)


class LoginRequest(BaseModel):
    usuario: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=128)


class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    usuario: str
    creado_en: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioOut


# ---------------------------------------------------------------------------
# Proveedores
# ---------------------------------------------------------------------------
class ProveedorCreate(BaseModel):
    nombre: str = Field(min_length=1, max_length=200, description="Único dato que se guarda del proveedor")

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, valor: object) -> object:
        return _texto_no_vacio(valor)


class ProveedorUpdate(BaseModel):
    nombre: str = Field(min_length=1, max_length=200)

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, valor: object) -> object:
        return _texto_no_vacio(valor)


class ProveedorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    creado_en: datetime


# ---------------------------------------------------------------------------
# Productos
# ---------------------------------------------------------------------------
class ProductoCreate(BaseModel):
    nombre: str = Field(min_length=1, max_length=200)
    unidad: Unidad = Field(default="UNIDAD", description="Unidad de venta del producto")
    precio_venta: Monto = Field(default=Decimal("0"), description="Precio de venta sin IVA")
    precio_compra: Monto = Field(default=Decimal("0"), description="Precio de compra")
    cantidad_disponible: CantidadNoNegativa = Field(default=Decimal("0"))
    cantidad_minima: CantidadNoNegativa = Field(
        default=Decimal("0"), description="Cantidad mínima para generar la alerta de stock bajo"
    )
    iva_porcentaje: Decimal = Field(default=Decimal("15"), description="IVA: 0, 5 o 15")
    proveedor_id: Optional[int] = Field(default=None, description="Proveedor habitual (opcional)")

    @field_validator("iva_porcentaje")
    @classmethod
    def validar_iva(cls, valor: Decimal) -> Decimal:
        return _validar_iva(valor)

    @field_validator("unidad", mode="before")
    @classmethod
    def normalizar_unidad(cls, valor: object) -> object:
        return _normalizar_unidad(valor)

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, valor: object) -> object:
        return _texto_no_vacio(valor)


class ProductoUpdate(BaseModel):
    nombre: Optional[str] = Field(default=None, min_length=1, max_length=200)
    unidad: Optional[Unidad] = None
    precio_venta: Optional[Monto] = None
    precio_compra: Optional[Monto] = None
    cantidad_disponible: Optional[CantidadNoNegativa] = None
    cantidad_minima: Optional[CantidadNoNegativa] = None
    iva_porcentaje: Optional[Decimal] = None
    proveedor_id: Optional[int] = None
    activo: Optional[bool] = None

    @field_validator("iva_porcentaje")
    @classmethod
    def validar_iva(cls, valor: Optional[Decimal]) -> Optional[Decimal]:
        return _validar_iva(valor)

    @field_validator("unidad", mode="before")
    @classmethod
    def normalizar_unidad(cls, valor: object) -> object:
        return _normalizar_unidad(valor)

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, valor: object) -> object:
        return _texto_no_vacio(valor)


class ProductoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    unidad: str
    precio_venta: float
    precio_compra: float
    cantidad_disponible: float
    cantidad_minima: float
    iva_porcentaje: float
    proveedor_id: Optional[int]
    proveedor: Optional[ProveedorOut]
    activo: bool
    bajo_stock: bool
    faltante: float
    creado_en: datetime
    actualizado_en: datetime


# ---------------------------------------------------------------------------
# Ventas
# ---------------------------------------------------------------------------
class VentaItemCreate(BaseModel):
    producto_id: int = Field(gt=0)
    cantidad: Cantidad


class VentaCreate(BaseModel):
    tipo: Literal["FACTURA", "NOTA_VENTA"] = Field(
        description="FACTURA cobra IVA; NOTA_VENTA se emite sin IVA"
    )
    cliente_nombre: str = Field(default="Consumidor final", max_length=200)
    cliente_identificacion: str = Field(default="9999999999", max_length=50)
    cliente_telefono: str = Field(default="", max_length=50)
    cliente_direccion: str = Field(default="", max_length=300)
    descuento_porcentaje: int = Field(
        default=0, description="Descuento sobre el subtotal, antes del IVA: 0, 2 o 3"
    )
    items: list[VentaItemCreate] = Field(min_length=1)
    permitir_prestamo: bool = Field(
        default=False,
        description="Si falta mercadería, completar la venta con producto prestado por otro ferretero",
    )
    amigo_nombre: str = Field(default="Amigo ferretería", max_length=200)
    fecha: Optional[datetime] = Field(default=None, description="Fecha de la venta (por defecto, ahora)")

    @field_validator("descuento_porcentaje")
    @classmethod
    def validar_descuento(cls, valor: int) -> int:
        return _validar_descuento(valor)

    @field_validator("tipo", mode="before")
    @classmethod
    def normalizar_tipo(cls, valor: object) -> object:
        return _normalizar_tipo_venta(valor)


class VentaItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    producto_id: int
    nombre_producto: str
    cantidad: float
    precio_unitario: float
    iva_porcentaje: float
    subtotal: float
    descuento: float
    base_imponible: float
    iva: float
    total: float


class FacturaElectronicaRequest(BaseModel):
    reenviar: bool = Field(
        default=False,
        description="Si la factura ya fue emitida, vuelve a generar la clave y el número de autorización",
    )


class VentaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    numero: str
    tipo: str
    cliente_nombre: str
    cliente_identificacion: str
    cliente_telefono: str
    cliente_direccion: str
    fecha: datetime
    subtotal: float
    descuento_porcentaje: float
    descuento: float
    base_imponible: float
    iva: float
    total: float
    estado: str
    factura_electronica_estado: Optional[str]
    clave_acceso: Optional[str]
    numero_autorizacion: Optional[str]
    fecha_autorizacion: Optional[datetime]
    usuario_id: int
    items: list[VentaItemOut]


# ---------------------------------------------------------------------------
# Proformas
# ---------------------------------------------------------------------------
class ProformaItemCreate(BaseModel):
    producto_id: int = Field(gt=0)
    cantidad: Cantidad


class ProformaCreate(BaseModel):
    cliente_nombre: str = Field(default="Consumidor final", max_length=200)
    cliente_identificacion: str = Field(default="9999999999", max_length=50)
    cliente_telefono: str = Field(default="", max_length=50)
    cliente_direccion: str = Field(default="", max_length=300)
    fecha_validez: date = Field(
        default_factory=lambda: hoy_local() + timedelta(days=15),
        description="Fecha hasta la cual la proforma conserva su validez",
    )
    descuento_porcentaje: int = Field(default=0, description="0, 2 o 3 por ciento, antes del IVA")
    items: list[ProformaItemCreate] = Field(min_length=1)

    @field_validator("descuento_porcentaje")
    @classmethod
    def validar_descuento(cls, valor: int) -> int:
        return _validar_descuento(valor)


class ProformaConvertirRequest(BaseModel):
    tipo: Literal["FACTURA", "NOTA_VENTA"] = Field(
        default="FACTURA", description="Documento con el que se cerrará la venta"
    )
    descuento_porcentaje: Optional[int] = Field(
        default=None, description="Si se omite, se mantiene el descuento de la proforma"
    )
    permitir_prestamo: bool = False
    amigo_nombre: str = Field(default="Amigo ferretería", max_length=200)
    cliente_nombre: Optional[str] = Field(default=None, max_length=200)
    cliente_identificacion: Optional[str] = Field(default=None, max_length=50)
    cliente_telefono: Optional[str] = Field(default=None, max_length=50)
    cliente_direccion: Optional[str] = Field(default=None, max_length=300)

    @field_validator("descuento_porcentaje")
    @classmethod
    def validar_descuento(cls, valor: Optional[int]) -> Optional[int]:
        return _validar_descuento(valor)

    @field_validator("tipo", mode="before")
    @classmethod
    def normalizar_tipo(cls, valor: object) -> object:
        return _normalizar_tipo_venta(valor)


class ProformaItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    producto_id: int
    nombre_producto: str
    cantidad: float
    precio_unitario: float
    iva_porcentaje: float
    subtotal: float
    descuento: float
    base_imponible: float
    iva: float
    total: float


class ProformaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    numero: str
    cliente_nombre: str
    cliente_identificacion: str
    cliente_telefono: str
    cliente_direccion: str
    fecha: datetime
    fecha_validez: date
    subtotal: float
    descuento_porcentaje: float
    descuento: float
    base_imponible: float
    iva: float
    total: float
    estado: str
    vigente: bool
    venta_id: Optional[int]
    usuario_id: int
    items: list[ProformaItemOut]


# ---------------------------------------------------------------------------
# Compras
# ---------------------------------------------------------------------------
class CompraItemCreate(BaseModel):
    producto_id: int = Field(gt=0)
    cantidad: Cantidad
    precio_compra: Monto = Field(description="Precio al que se compró cada unidad")
    precio_venta: Optional[Monto] = Field(
        default=None,
        description="Nuevo precio de venta (si cambió el costo, el dueño actualiza ambos precios)",
    )


class CompraCreate(BaseModel):
    tipo: Literal["PROVEEDOR", "PERSONAL"] = Field(
        default="PROVEEDOR",
        description="PERSONAL para compras hechas directamente por el dueño",
    )
    proveedor_id: Optional[int] = Field(default=None, description="Proveedor registrado")
    proveedor_nombre: Optional[str] = Field(
        default=None,
        max_length=200,
        description="Nombre del proveedor o de la persona a la que se le compró",
    )
    fecha_recepcion: date = Field(
        default_factory=hoy_local, description="Fecha en que la mercadería llegó al local"
    )
    items: list[CompraItemCreate] = Field(min_length=1)

    @field_validator("tipo", mode="before")
    @classmethod
    def normalizar_tipo(cls, valor: object) -> object:
        return _normalizar_tipo_compra(valor)


class CompraItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    producto_id: int
    nombre_producto: str
    cantidad: float
    precio_compra: float
    precio_venta_nuevo: Optional[float]
    subtotal: float


class CompraOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    numero: str
    tipo: str
    proveedor_id: Optional[int]
    proveedor_nombre: str
    proveedor: Optional[ProveedorOut]
    fecha_recepcion: date
    total: float
    usuario_id: int
    items: list[CompraItemOut]


# ---------------------------------------------------------------------------
# Préstamos entre ferreterías
# ---------------------------------------------------------------------------
class PrestamoCreate(BaseModel):
    producto_id: int = Field(gt=0)
    cantidad: Cantidad
    amigo_nombre: str = Field(min_length=1, max_length=200)
    fecha: date = Field(default_factory=hoy_local)
    observaciones: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("amigo_nombre")
    @classmethod
    def validar_amigo(cls, valor: object) -> object:
        return _texto_no_vacio(valor)


class DevolucionPrestamoCreate(BaseModel):
    cantidad: Cantidad = Field(description="Cantidad de producto que se repone al amigo")


class PrestamoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    producto_id: int
    nombre_producto: str
    cantidad: float
    cantidad_devuelta: float
    cantidad_pendiente: float
    amigo_nombre: str
    fecha: date
    venta_id: Optional[int]
    observaciones: Optional[str]
    estado: str
    creado_en: datetime


# ---------------------------------------------------------------------------
# Gastos
# ---------------------------------------------------------------------------
class GastoCreate(BaseModel):
    fecha: date = Field(default_factory=hoy_local)
    descripcion: str = Field(min_length=1, max_length=300)
    categoria: Optional[str] = Field(default=None, max_length=100)
    monto: MontoPositivo

    @field_validator("descripcion")
    @classmethod
    def validar_descripcion(cls, valor: object) -> object:
        return _texto_no_vacio(valor)


class GastoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    fecha: date
    descripcion: str
    categoria: Optional[str]
    monto: float
    usuario_id: int


# ---------------------------------------------------------------------------
# Informes
# ---------------------------------------------------------------------------
class ReporteDiarioOut(BaseModel):
    fecha: date
    total_ventas: float
    cantidad_ventas: int
    total_compras: float
    cantidad_compras: int
    total_gastos: float
    cantidad_gastos: int
    ventas: list[VentaOut]
    compras: list[CompraOut]
    gastos: list[GastoOut]


class GastoCategoriaOut(BaseModel):
    categoria: str
    total: float


class ReporteMensualOut(BaseModel):
    anio: int
    mes: int
    ingresos: float
    egresos: float
    utilidad: float
    total_compras_mercaderia: float
    cantidad_ventas: int
    cantidad_compras: int
    cantidad_gastos: int
    total_facturas: float
    total_notas_venta: float
    gastos_por_categoria: list[GastoCategoriaOut]


class UltimaCompraOut(BaseModel):
    producto_id: int
    producto_nombre: str
    fecha_recepcion: date
    proveedor: str
    cantidad: float
    precio_compra: float
    compra_id: int
    numero_compra: str
