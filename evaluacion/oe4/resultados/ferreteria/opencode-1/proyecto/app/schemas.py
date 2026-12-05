"""Esquemas de entrada y salida de la API."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
)

from .utils import a_decimal

# ---------------------------------------------------------------------------
# Tipos y validaciones comunes
# ---------------------------------------------------------------------------

UnidadMedida = Literal[
    "unidad", "litro", "galon", "metro", "rollo", "volquetada", "otro"
]
TipoDocumento = Literal["factura", "nota_venta"]
TipoCompra = Literal["proveedor", "personal"]

CantidadPositiva = Annotated[
    Decimal, Field(gt=0, max_digits=14, decimal_places=3)
]
CantidadNoNegativa = Annotated[
    Decimal, Field(ge=0, max_digits=14, decimal_places=3)
]
Precio = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
PrecioPositivo = Annotated[
    Decimal, Field(gt=0, max_digits=12, decimal_places=2)
]

DESCUENTOS_VALIDOS = (Decimal("0"), Decimal("2"), Decimal("3"))
IVAS_VALIDOS = (Decimal("0"), Decimal("5"), Decimal("15"))


def validar_descuento(valor: Decimal) -> Decimal:
    numero = a_decimal(valor)
    if numero not in DESCUENTOS_VALIDOS:
        raise ValueError(
            "El descuento solo puede ser 0 %, 2 % o 3 %. No se aplican otros porcentajes."
        )
    return numero.quantize(Decimal("0.01"))


def validar_iva(valor: Decimal) -> Decimal:
    numero = a_decimal(valor)
    if numero not in IVAS_VALIDOS:
        raise ValueError("El IVA de un producto solo puede ser 0 %, 5 % o 15 %.")
    return numero.quantize(Decimal("0.01"))


class ModeloSalida(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _texto_desde_numero(valor):
    """Permite recibir identificaciones y teléfonos como números."""
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float, Decimal)):
        return str(valor)
    return valor


# ---------------------------------------------------------------------------
# Autenticación y usuarios
# ---------------------------------------------------------------------------


class UsuarioCreate(BaseModel):
    nombre: Annotated[str, Field(min_length=1, max_length=120)]
    email: EmailStr
    password: Annotated[str, Field(min_length=6, max_length=128)]

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "nombre": "Dueño del local",
                "email": "dueno@ferreteria.com",
                "password": "clave-segura",
            }
        }
    )


class LoginIn(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=128)]

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "email": "dueno@ferreteria.com",
                "password": "clave-segura",
            }
        }
    )


class UsuarioOut(ModeloSalida):
    id: int
    nombre: str
    email: str
    creado_en: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expira_en_segundos: int
    usuario: UsuarioOut


class EstadoInicialOut(BaseModel):
    requiere_registro_inicial: bool
    usuarios_registrados: int


# ---------------------------------------------------------------------------
# Proveedores
# ---------------------------------------------------------------------------


class ProveedorCreate(BaseModel):
    nombre: Annotated[str, Field(min_length=1, max_length=160)]

    model_config = ConfigDict(
        json_schema_extra={"example": {"nombre": "Distribuidora El Constructor"}}
    )


class ProveedorUpdate(BaseModel):
    nombre: Optional[Annotated[str, Field(min_length=1, max_length=160)]] = None


class ProveedorOut(ModeloSalida):
    id: int
    nombre: str
    creado_en: datetime


# ---------------------------------------------------------------------------
# Productos
# ---------------------------------------------------------------------------


class ProductoCreate(BaseModel):
    nombre: Annotated[str, Field(min_length=1, max_length=160)]
    unidad_medida: UnidadMedida = "unidad"
    precio_venta: Precio
    precio_compra: Precio
    cantidad_disponible: CantidadNoNegativa = Decimal("0")
    cantidad_minima: CantidadNoNegativa = Decimal("0")
    iva_porcentaje: Decimal = Field(
        description="Porcentaje de IVA: 0, 5 o 15."
    )

    @field_validator("iva_porcentaje")
    @classmethod
    def _iva(cls, valor: Decimal) -> Decimal:
        return validar_iva(valor)

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "nombre": "Pintura blanca 1 galón",
                "unidad_medida": "galon",
                "precio_venta": 28.50,
                "precio_compra": 21.00,
                "cantidad_disponible": 10,
                "cantidad_minima": 3,
                "iva_porcentaje": 15,
            }
        }
    )


class ProductoUpdate(BaseModel):
    nombre: Optional[Annotated[str, Field(min_length=1, max_length=160)]] = None
    unidad_medida: Optional[UnidadMedida] = None
    precio_venta: Optional[Precio] = None
    precio_compra: Optional[Precio] = None
    cantidad_disponible: Optional[CantidadNoNegativa] = None
    cantidad_minima: Optional[CantidadNoNegativa] = None
    iva_porcentaje: Optional[Decimal] = None
    activo: Optional[bool] = None

    @field_validator("iva_porcentaje")
    @classmethod
    def _iva(cls, valor: Optional[Decimal]) -> Optional[Decimal]:
        if valor is None:
            return valor
        return validar_iva(valor)


class ProductoOut(ModeloSalida):
    id: int
    nombre: str
    unidad_medida: str
    precio_venta: float
    precio_compra: float
    cantidad_disponible: float
    cantidad_minima: float
    iva_porcentaje: float
    activo: bool
    bajo_minimo: bool
    faltante: float
    creado_en: datetime
    actualizado_en: datetime


# ---------------------------------------------------------------------------
# Compras
# ---------------------------------------------------------------------------


class CompraItemCreate(BaseModel):
    producto_id: int
    cantidad: CantidadPositiva
    precio_compra_unitario: Precio
    precio_venta_nuevo: Optional[PrecioPositivo] = Field(
        default=None,
        description=(
            "Precio de venta a aplicar. Si se omite y cambia el precio de compra, "
            "se conserva el mismo margen de venta que tenía el producto."
        ),
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "producto_id": 1,
                "cantidad": 10,
                "precio_compra_unitario": 21.00,
            }
        }
    )


class CompraCreate(BaseModel):
    proveedor_id: Optional[int] = Field(
        default=None, description="Proveedor registrado. Usar junto con tipo_compra=proveedor."
    )
    proveedor_nombre: Optional[Annotated[str, Field(min_length=1, max_length=160)]] = Field(
        default=None,
        description=(
            "Nombre del proveedor o de la persona a la que se le compró. "
            "Se crea automáticamente si no existe."
        ),
    )
    tipo_compra: TipoCompra = Field(
        default="proveedor",
        description="proveedor: compra a través de un proveedor; personal: compra directa.",
    )
    fecha: Optional[date] = Field(
        default=None, description="Fecha en que la mercadería llegó al local."
    )
    notas: Optional[Annotated[str, Field(max_length=500)]] = None
    items: Annotated[list[CompraItemCreate], Field(min_length=1)]

    @field_validator("items")
    @classmethod
    def _sin_duplicados(cls, items: list[CompraItemCreate]) -> list[CompraItemCreate]:
        ids = [item.producto_id for item in items]
        if len(ids) != len(set(ids)):
            raise ValueError(
                "No se puede repetir el mismo producto en una compra. "
                "Junta las cantidades en una sola línea."
            )
        return items

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "proveedor_nombre": "Distribuidora El Constructor",
                "tipo_compra": "proveedor",
                "fecha": "2026-11-29",
                "notas": "Llegó en la mañana",
                "items": [
                    {
                        "producto_id": 1,
                        "cantidad": 10,
                        "precio_compra_unitario": 21.00,
                    }
                ],
            }
        }
    )


class CompraItemOut(ModeloSalida):
    id: int
    producto_id: int
    producto_nombre: str
    cantidad: float
    precio_compra_unitario: float
    subtotal: float
    precio_venta_resultante: float


class CompraOut(ModeloSalida):
    id: int
    proveedor_id: Optional[int]
    proveedor_nombre: Optional[str]
    tipo_compra: str
    fecha: date
    total: float
    notas: Optional[str]
    items: list[CompraItemOut]
    creado_en: datetime


# ---------------------------------------------------------------------------
# Ventas y comprobantes
# ---------------------------------------------------------------------------


class VentaItemCreate(BaseModel):
    producto_id: int
    cantidad: CantidadPositiva
    precio_unitario: Optional[PrecioPositivo] = Field(
        default=None,
        description="Si se omite se usa el precio de venta vigente del producto.",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {"producto_id": 1, "cantidad": 2}
        }
    )


class VentaCreate(BaseModel):
    tipo_documento: TipoDocumento = Field(
        default="factura",
        description=(
            "factura: suma el IVA de cada producto. "
            "nota_venta: no suma IVA (el cliente no paga IVA)."
        ),
    )
    cliente_nombre: Annotated[str, Field(min_length=1, max_length=160)]
    cliente_identificacion: Optional[Annotated[str, Field(max_length=40)]] = ""
    cliente_telefono: Optional[Annotated[str, Field(max_length=40)]] = ""
    cliente_direccion: Optional[Annotated[str, Field(max_length=255)]] = ""
    descuento_porcentaje: Decimal = Field(
        default=Decimal("0"),
        description="Descuento sobre el valor de la venta, antes del IVA: 0 %, 2 % o 3 %.",
    )
    fecha: Optional[datetime] = Field(
        default=None, description="Fecha de la venta; por defecto la fecha actual."
    )
    permitir_prestamo: bool = Field(
        default=False,
        description=(
            "Si falta mercadería, permite completar la venta con productos "
            "prestados por un amigo. El faltante queda registrado como préstamo."
        ),
    )
    amigo_prestamo: Optional[Annotated[str, Field(min_length=1, max_length=160)]] = Field(
        default=None, description="Nombre del amigo que presta la mercadería faltante."
    )
    items: Annotated[list[VentaItemCreate], Field(min_length=1)]

    @field_validator("descuento_porcentaje")
    @classmethod
    def _descuento(cls, valor: Decimal) -> Decimal:
        return validar_descuento(valor)

    @field_validator(
        "cliente_identificacion",
        "cliente_telefono",
        "cliente_direccion",
        mode="before",
    )
    @classmethod
    def _campos_cliente_texto(cls, valor):
        return _texto_desde_numero(valor)

    @field_validator("items")
    @classmethod
    def _sin_duplicados(cls, items: list[VentaItemCreate]) -> list[VentaItemCreate]:
        ids = [item.producto_id for item in items]
        if len(ids) != len(set(ids)):
            raise ValueError(
                "No se puede repetir el mismo producto en una venta. "
                "Junta las cantidades en una sola línea."
            )
        return items

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "tipo_documento": "factura",
                "cliente_nombre": "María Pérez",
                "cliente_identificacion": "1712345678",
                "cliente_telefono": "0991234567",
                "cliente_direccion": "Av. Principal 123",
                "descuento_porcentaje": 2,
                "items": [
                    {"producto_id": 1, "cantidad": 2},
                    {"producto_id": 2, "cantidad": 5.5},
                ],
            }
        }
    )


class VentaItemOut(ModeloSalida):
    id: int
    producto_id: int
    producto_nombre: str
    producto_unidad_medida: str
    cantidad: float
    precio_unitario: float
    iva_porcentaje: float
    subtotal: float
    descuento_monto: float
    base_imponible: float
    iva_monto: float
    total: float


class VentaOut(ModeloSalida):
    id: int
    tipo_documento: str
    fecha: datetime
    cliente_nombre: str
    cliente_identificacion: Optional[str]
    cliente_telefono: Optional[str]
    cliente_direccion: Optional[str]
    subtotal: float
    descuento_porcentaje: float
    descuento_monto: float
    base_imponible: float
    iva_monto: float
    total: float
    numero_comprobante: Optional[str]
    clave_acceso: Optional[str]
    estado_comprobante: str
    items: list[VentaItemOut]
    creado_en: datetime


class VentaResumenOut(ModeloSalida):
    id: int
    tipo_documento: str
    fecha: datetime
    cliente_nombre: str
    numero_comprobante: Optional[str]
    total: float


class ComprobanteOut(BaseModel):
    venta_id: int
    numero_comprobante: Optional[str]
    clave_acceso: Optional[str]
    estado_comprobante: str
    xml: str


# ---------------------------------------------------------------------------
# Proformas
# ---------------------------------------------------------------------------


class ProformaItemCreate(BaseModel):
    producto_id: int
    cantidad: CantidadPositiva
    precio_unitario: Optional[PrecioPositivo] = Field(
        default=None,
        description="Si se omite se usa el precio de venta vigente del producto.",
    )


class ProformaCreate(BaseModel):
    cliente_nombre: Annotated[str, Field(min_length=1, max_length=160)]
    cliente_identificacion: Optional[Annotated[str, Field(max_length=40)]] = ""
    cliente_telefono: Optional[Annotated[str, Field(max_length=40)]] = ""
    cliente_direccion: Optional[Annotated[str, Field(max_length=255)]] = ""
    fecha_validez: date = Field(
        description="Fecha hasta la cual es válida la proforma."
    )
    tipo_documento: TipoDocumento = Field(
        default="factura",
        description="Tipo de documento que se emitirá al convertir la proforma en venta.",
    )
    descuento_porcentaje: Decimal = Field(
        default=Decimal("0"), description="0 %, 2 % o 3 %."
    )
    fecha: Optional[datetime] = None
    notas: Optional[Annotated[str, Field(max_length=500)]] = None
    items: Annotated[list[ProformaItemCreate], Field(min_length=1)]

    @field_validator("descuento_porcentaje")
    @classmethod
    def _descuento(cls, valor: Decimal) -> Decimal:
        return validar_descuento(valor)

    @field_validator(
        "cliente_identificacion",
        "cliente_telefono",
        "cliente_direccion",
        mode="before",
    )
    @classmethod
    def _campos_cliente_texto(cls, valor):
        return _texto_desde_numero(valor)

    @field_validator("items")
    @classmethod
    def _sin_duplicados(
        cls, items: list[ProformaItemCreate]
    ) -> list[ProformaItemCreate]:
        ids = [item.producto_id for item in items]
        if len(ids) != len(set(ids)):
            raise ValueError(
                "No se puede repetir el mismo producto en una proforma. "
                "Junta las cantidades en una sola línea."
            )
        return items

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "cliente_nombre": "Constructora Los Álamos",
                "cliente_identificacion": "1790012345001",
                "cliente_telefono": "022345678",
                "cliente_direccion": "Calle 10 y Av. 5",
                "fecha_validez": "2026-12-15",
                "tipo_documento": "factura",
                "descuento_porcentaje": 2,
                "items": [{"producto_id": 1, "cantidad": 20}],
            }
        }
    )


class ProformaItemOut(ModeloSalida):
    id: int
    producto_id: int
    producto_nombre: str
    producto_unidad_medida: str
    cantidad: float
    precio_unitario: float
    iva_porcentaje: float
    subtotal: float
    descuento_monto: float
    base_imponible: float
    iva_monto: float
    total: float


class ProformaOut(ModeloSalida):
    id: int
    numero: Optional[str]
    fecha: datetime
    fecha_validez: date
    cliente_nombre: str
    cliente_identificacion: Optional[str]
    cliente_telefono: Optional[str]
    cliente_direccion: Optional[str]
    tipo_documento: str
    subtotal: float
    descuento_porcentaje: float
    descuento_monto: float
    base_imponible: float
    iva_monto: float
    total: float
    estado: str
    vencida: bool
    venta_id: Optional[int]
    notas: Optional[str]
    items: list[ProformaItemOut]
    creado_en: datetime


class ProformaConversionIn(BaseModel):
    tipo_documento: Optional[TipoDocumento] = Field(
        default=None,
        description="Si se omite se usa el tipo de documento de la proforma.",
    )
    descuento_porcentaje: Optional[Decimal] = Field(
        default=None, description="Si se omite se usa el descuento de la proforma."
    )
    permitir_prestamo: bool = False
    amigo_prestamo: Optional[Annotated[str, Field(min_length=1, max_length=160)]] = None

    @field_validator("descuento_porcentaje")
    @classmethod
    def _descuento(cls, valor: Optional[Decimal]) -> Optional[Decimal]:
        if valor is None:
            return valor
        return validar_descuento(valor)


class ConversionProformaOut(BaseModel):
    venta: VentaOut
    proforma: ProformaOut


# ---------------------------------------------------------------------------
# Préstamos de mercadería
# ---------------------------------------------------------------------------


class PrestamoCreate(BaseModel):
    producto_id: int
    cantidad: CantidadPositiva
    amigo: Annotated[str, Field(min_length=1, max_length=160)]
    fecha: Optional[date] = None
    notas: Optional[Annotated[str, Field(max_length=500)]] = None

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "producto_id": 1,
                "cantidad": 5,
                "amigo": "Ferretería del barrio",
                "notas": "Se repone la próxima semana",
            }
        }
    )


class DevolucionPrestamoIn(BaseModel):
    cantidad: Optional[CantidadPositiva] = Field(
        default=None,
        description="Cantidad que se repone al amigo. Si se omite se repone todo el saldo.",
    )


class PrestamoOut(ModeloSalida):
    id: int
    producto_id: int
    producto_nombre: str
    cantidad: float
    cantidad_devuelta: float
    cantidad_pendiente: float
    amigo: str
    fecha: date
    estado: str
    notas: Optional[str]
    venta_id: Optional[int]
    creado_en: datetime


# ---------------------------------------------------------------------------
# Gastos
# ---------------------------------------------------------------------------


class GastoCreate(BaseModel):
    concepto: Annotated[str, Field(min_length=1, max_length=255)]
    monto: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    fecha: Optional[date] = Field(
        default=None, description="Por defecto la fecha actual."
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "concepto": "Arriendo del local",
                "monto": 350.00,
                "fecha": "2026-11-01",
            }
        }
    )


class GastoOut(ModeloSalida):
    id: int
    fecha: date
    concepto: str
    monto: float
    creado_en: datetime


# ---------------------------------------------------------------------------
# Informes
# ---------------------------------------------------------------------------


class ReporteDiaOut(BaseModel):
    fecha: date
    cantidad_ventas: int
    total_ventas: float
    cantidad_compras: int
    total_compras: float
    ventas: list[VentaOut]
    compras: list[CompraOut]


class ReporteMesOut(BaseModel):
    anio: int
    mes: int
    ingresos: float
    egresos: float
    utilidad: float
    cantidad_ventas: int
    cantidad_gastos: int
    compras_mercaderia: float
    ventas: list[VentaResumenOut]
    gastos: list[GastoOut]


class UltimaCompraOut(BaseModel):
    producto_id: int
    producto_nombre: str
    fecha: date
    proveedor_nombre: Optional[str]
    cantidad: float
    precio_compra_unitario: float
    compra_id: int


class ReporteAgotadosOut(BaseModel):
    fecha: date
    cantidad: int
    productos: list[ProductoOut]
