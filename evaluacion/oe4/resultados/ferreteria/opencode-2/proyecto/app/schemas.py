"""Esquemas de entrada y salida de la API."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .config import hoy_local

Unidad = Literal["unidad", "litro", "galon", "metro", "rollo", "volquetada"]
PorcentajeIva = Literal[0, 5, 15]
TipoComprobante = Literal["factura", "nota_venta"]


def _texto(valor: str) -> str:
    if isinstance(valor, str):
        limpio = valor.strip()
        if not limpio:
            raise ValueError("El campo no puede estar vacío.")
        return limpio
    return valor


class Salida(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Autenticación y usuarios
# ---------------------------------------------------------------------------


class CredencialesIn(BaseModel):
    usuario: str = Field(min_length=3, max_length=50, examples=["dueno"])
    password: str = Field(min_length=6, max_length=128, examples=["clave123"])

    _limpiar_usuario = field_validator("usuario")(_texto)


class RegistroIn(CredencialesIn):
    nombre: str = Field(min_length=1, max_length=120, examples=["Juan Pérez"])

    _limpiar_nombre = field_validator("nombre")(_texto)


class UsuarioIn(BaseModel):
    usuario: str = Field(min_length=3, max_length=50)
    nombre: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=6, max_length=128)

    _limpiar_usuario = field_validator("usuario")(_texto)
    _limpiar_nombre = field_validator("nombre")(_texto)


class UsuarioOut(Salida):
    id: int
    usuario: str
    nombre: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioOut


# ---------------------------------------------------------------------------
# Proveedores
# ---------------------------------------------------------------------------


class ProveedorIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=150, examples=["Ferretería El Vecino"])

    _limpiar_nombre = field_validator("nombre")(_texto)


class ProveedorOut(Salida):
    id: int
    nombre: str


# ---------------------------------------------------------------------------
# Productos
# ---------------------------------------------------------------------------


class ProductoIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=150, examples=["Cemento gris 50 kg"])
    unidad: Unidad = Field(default="unidad", examples=["unidad"])
    precio_venta: Decimal = Field(
        ge=0, max_digits=12, decimal_places=2, examples=[8.50]
    )
    precio_compra: Decimal = Field(
        ge=0, max_digits=12, decimal_places=2, examples=[6.20]
    )
    stock: Decimal = Field(
        default=Decimal("0"), ge=0, max_digits=14, decimal_places=3
    )
    stock_minimo: Decimal = Field(
        default=Decimal("0"), ge=0, max_digits=14, decimal_places=3
    )
    iva_porcentaje: PorcentajeIva = Field(default=15, examples=[15])

    _limpiar_nombre = field_validator("nombre")(_texto)


class ProductoActualizarIn(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=150)
    unidad: Unidad | None = None
    precio_venta: Decimal | None = Field(
        default=None, ge=0, max_digits=12, decimal_places=2
    )
    precio_compra: Decimal | None = Field(
        default=None, ge=0, max_digits=12, decimal_places=2
    )
    stock: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=3
    )
    stock_minimo: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=3
    )
    iva_porcentaje: PorcentajeIva | None = None

    _limpiar_nombre = field_validator("nombre")(_texto)


class ProductoOut(Salida):
    id: int
    nombre: str
    unidad: str
    precio_venta: float
    precio_compra: float
    stock: float
    stock_minimo: float
    iva_porcentaje: int
    bajo_stock: bool


class UltimaCompraOut(BaseModel):
    producto_id: int
    producto_nombre: str
    compra_id: int
    fecha: date
    proveedor: str
    cantidad: float
    costo_unitario: float


# ---------------------------------------------------------------------------
# Compras
# ---------------------------------------------------------------------------


class CompraItemIn(BaseModel):
    producto_id: int = Field(gt=0)
    cantidad: Decimal = Field(gt=0, max_digits=14, decimal_places=3, examples=[10])
    costo_unitario: Decimal = Field(
        ge=0, max_digits=12, decimal_places=2, examples=[6.20]
    )
    precio_venta_nuevo: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=12,
        decimal_places=2,
        description=(
            "Nuevo precio de venta. Si el costo cambia y no se envía, "
            "se conserva el mismo margen porcentual anterior."
        ),
    )


class CompraIn(BaseModel):
    proveedor_id: int = Field(gt=0)
    fecha: date = Field(
        default_factory=hoy_local,
        description="Fecha en que la mercadería llegó al local.",
    )
    items: list[CompraItemIn] = Field(min_length=1)


class CompraItemOut(Salida):
    id: int
    producto_id: int
    nombre_producto: str
    cantidad: float
    costo_unitario: float
    subtotal: float


class CompraOut(Salida):
    id: int
    proveedor: ProveedorOut
    fecha: date
    total: float
    creado_en: datetime
    items: list[CompraItemOut]


# ---------------------------------------------------------------------------
# Clientes, ventas y comprobantes
# ---------------------------------------------------------------------------


class ClienteIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=150, examples=["María López"])
    identificacion: str = Field(
        min_length=1, max_length=20, examples=["0912345678"]
    )
    telefono: str = Field(default="", max_length=30, examples=["0991234567"])
    direccion: str = Field(default="", max_length=250, examples=["Av. Principal 123"])

    _limpiar_nombre = field_validator("nombre")(_texto)
    _limpiar_identificacion = field_validator("identificacion")(_texto)


class VentaItemIn(BaseModel):
    producto_id: int = Field(gt=0)
    cantidad: Decimal = Field(gt=0, max_digits=14, decimal_places=3, examples=[2])


class VentaIn(BaseModel):
    tipo_comprobante: TipoComprobante = Field(
        examples=["factura"],
        description="factura aplica IVA; nota_venta no cobra IVA.",
    )
    cliente: ClienteIn
    descuento_porcentaje: Literal[0, 2, 3] = Field(
        default=0, description="Solo se permite 0, 2 o 3 por ciento."
    )
    items: list[VentaItemIn] = Field(min_length=1)
    permitir_prestamo: bool = Field(
        default=False,
        description=(
            "Si no hay stock suficiente, autoriza completar la venta con "
            "productos prestados por un amigo."
        ),
    )
    amigo_nombre: str | None = Field(
        default=None,
        max_length=150,
        description="Nombre del amigo ferretero que presta la mercadería faltante.",
    )


class VentaItemOut(Salida):
    id: int
    producto_id: int
    nombre_producto: str
    unidad: str
    cantidad: float
    precio_unitario: float
    iva_porcentaje: int
    subtotal: float
    descuento: float
    base_imponible: float
    iva: float
    total: float


class ComprobanteOut(Salida):
    numero: str
    clave_acceso: str
    tipo: str
    estado: str
    fecha_emision: date


class PrestamoOut(Salida):
    id: int
    venta_id: int | None
    producto_id: int
    nombre_producto: str
    cantidad: float
    amigo_nombre: str
    fecha: date
    estado: str
    fecha_devolucion: date | None


class VentaOut(Salida):
    id: int
    numero: str
    tipo_comprobante: str
    cliente_nombre: str
    cliente_identificacion: str
    cliente_telefono: str
    cliente_direccion: str
    fecha: date
    descuento_porcentaje: int
    subtotal: float
    descuento_monto: float
    base_imponible: float
    iva_monto: float
    total: float
    creado_en: datetime
    items: list[VentaItemOut]
    comprobante: ComprobanteOut | None = None
    prestamos: list[PrestamoOut] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Proformas
# ---------------------------------------------------------------------------


class ProformaIn(BaseModel):
    cliente: ClienteIn
    fecha_validez: date = Field(
        description="Fecha hasta la cual es válida la proforma."
    )
    descuento_porcentaje: Literal[0, 2, 3] = 0
    items: list[VentaItemIn] = Field(min_length=1)

    @model_validator(mode="after")
    def validar_validez(self):
        if self.fecha_validez < hoy_local():
            raise ValueError("La fecha de validez no puede ser anterior a hoy.")
        return self


class ProformaItemOut(Salida):
    id: int
    producto_id: int
    nombre_producto: str
    unidad: str
    cantidad: float
    precio_unitario: float
    iva_porcentaje: int
    subtotal: float
    descuento: float
    base_imponible: float
    iva: float
    total: float


class ProformaOut(Salida):
    id: int
    numero: str
    cliente_nombre: str
    cliente_identificacion: str
    cliente_telefono: str
    cliente_direccion: str
    fecha: date
    fecha_validez: date
    vencida: bool
    descuento_porcentaje: int
    subtotal: float
    descuento_monto: float
    base_imponible: float
    iva_monto: float
    total: float
    items: list[ProformaItemOut]


class ConversionProformaIn(BaseModel):
    tipo_comprobante: TipoComprobante = "factura"
    permitir_prestamo: bool = False
    amigo_nombre: str | None = None


# ---------------------------------------------------------------------------
# Gastos
# ---------------------------------------------------------------------------


class GastoIn(BaseModel):
    fecha: date = Field(default_factory=hoy_local)
    concepto: str = Field(
        min_length=1, max_length=200, examples=["Arriendo del local"]
    )
    monto: Decimal = Field(gt=0, max_digits=12, decimal_places=2, examples=[250.00])

    _limpiar_concepto = field_validator("concepto")(_texto)


class GastoOut(Salida):
    id: int
    fecha: date
    concepto: str
    monto: float


# ---------------------------------------------------------------------------
# Reportes
# ---------------------------------------------------------------------------


class VentaDiaOut(BaseModel):
    id: int
    numero: str
    tipo_comprobante: str
    cliente_nombre: str
    total: float
    creado_en: datetime


class CompraDiaOut(BaseModel):
    id: int
    proveedor: str
    fecha: date
    total: float


class ReporteDiaOut(BaseModel):
    fecha: date
    ventas_cantidad: int
    ventas_total: float
    ventas: list[VentaDiaOut]
    compras_cantidad: int
    compras_total: float
    compras: list[CompraDiaOut]


class GastoDetalleOut(BaseModel):
    id: int
    fecha: date
    concepto: str
    monto: float


class ReporteMesOut(BaseModel):
    anio: int
    mes: int
    ingresos: float
    egresos: float
    utilidad: float
    ventas_cantidad: int
    compras_cantidad: int
    compras_total: float
    gastos_cantidad: int
    gastos: list[GastoDetalleOut]


class StockBajoOut(BaseModel):
    producto_id: int
    nombre: str
    unidad: str
    stock: float
    stock_minimo: float
    faltante: float


class MensajeOut(BaseModel):
    detalle: str
