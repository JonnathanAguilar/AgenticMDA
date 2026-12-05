"""Esquemas de entrada y salida de la API (documentados en OpenAPI)."""

import unicodedata
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

# Límites alineados con las columnas NUMERIC de PostgreSQL.
PRECIO_MAX = Decimal("9999999999.99")
CANTIDAD_MAX = Decimal("999999999.999")


# ---------------------------------------------------------------------------
# Utilidades de normalización
# ---------------------------------------------------------------------------
def _sin_acentos(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )


def _solo_digitos(valor: str) -> str:
    return "".join(c for c in str(valor) if c.isdigit())


class UnidadMedida(str, Enum):
    libra = "libra"
    kilo = "kilo"
    unidad = "unidad"
    galon = "galon"
    litro = "litro"

    @classmethod
    def _missing_(cls, valor):
        # Acepta "galón", "Kg", "libras", etc., también en parámetros de consulta.
        if isinstance(valor, str):
            clave = _sin_acentos(valor.strip().lower())
            canonico = _UNIDADES_ALIAS.get(clave)
            if canonico:
                return cls(canonico)
        return None


class Categoria(str, Enum):
    abarrotes = "abarrotes"
    papeleria = "papeleria"
    ropa = "ropa"
    otro = "otro"

    @classmethod
    def _missing_(cls, valor):
        if isinstance(valor, str):
            clave = _sin_acentos(valor.strip().lower())
            canonico = _CATEGORIAS_ALIAS.get(clave)
            if canonico:
                return cls(canonico)
        return None


_UNIDADES_ALIAS = {
    "libra": "libra",
    "libras": "libra",
    "lb": "libra",
    "lbs": "libra",
    "kilo": "kilo",
    "kilos": "kilo",
    "kg": "kilo",
    "kilogramo": "kilo",
    "kilogramos": "kilo",
    "unidad": "unidad",
    "unidades": "unidad",
    "u": "unidad",
    "und": "unidad",
    "galon": "galon",
    "galones": "galon",
    "gal": "galon",
    "litro": "litro",
    "litros": "litro",
    "lt": "litro",
    "l": "litro",
}

_CATEGORIAS_ALIAS = {
    "abarrotes": "abarrotes",
    "abarrote": "abarrotes",
    "comida": "abarrotes",
    "alimentos": "abarrotes",
    "papeleria": "papeleria",
    "papel": "papeleria",
    "ropa": "ropa",
    "vestimenta": "ropa",
    "otro": "otro",
    "otros": "otro",
}


def normalizar_unidad(valor: Any) -> Any:
    if isinstance(valor, str):
        clave = _sin_acentos(valor.strip().lower())
        return _UNIDADES_ALIAS.get(clave, valor.strip().lower())
    return valor


def normalizar_categoria(valor: Any) -> Any:
    if isinstance(valor, str):
        clave = _sin_acentos(valor.strip().lower())
        return _CATEGORIAS_ALIAS.get(clave, valor.strip().lower())
    return valor


def limpiar_documento(valor: Any) -> Any:
    if valor is None:
        return None
    return _solo_digitos(str(valor))


def limpiar_celular(valor: Any) -> Any:
    if valor is None:
        return None
    limpio = _solo_digitos(str(valor))
    # Acepta el formato internacional +593 9XXXXXXXX y lo guarda como 09XXXXXXXX.
    if limpio.startswith("593") and len(limpio) == 12:
        limpio = "0" + limpio[3:]
    return limpio


def validar_documento(valor: str) -> str:
    if len(valor) not in (10, 13):
        raise ValueError(
            "El documento debe ser una cédula de 10 dígitos o un RUC de 13 dígitos."
        )
    return valor


def validar_celular(valor: str) -> str:
    if len(valor) != 10:
        raise ValueError("El número de celular debe tener exactamente 10 dígitos.")
    return valor


# ---------------------------------------------------------------------------
# Autenticación y usuarios
# ---------------------------------------------------------------------------
class RegistroIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=120, examples=["María Reina"])
    usuario: str = Field(
        min_length=1,
        max_length=60,
        examples=["maria"],
        description="Nombre de usuario para iniciar sesión (se guarda en minúsculas).",
    )
    password: str = Field(min_length=1, max_length=128, examples=["secreto123"])

    @field_validator("nombre", "usuario")
    @classmethod
    def _limpiar(cls, valor: str) -> str:
        valor = valor.strip()
        if not valor:
            raise ValueError("Este campo no puede estar vacío.")
        return valor

    @field_validator("usuario")
    @classmethod
    def _minusculas(cls, valor: str) -> str:
        return valor.lower()


class LoginIn(BaseModel):
    usuario: str = Field(min_length=1, max_length=60, examples=["maria"])
    password: str = Field(min_length=1, max_length=128, examples=["secreto123"])


class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    usuario: str
    activo: bool
    creado_en: datetime


class UsuarioBreve(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioOut


class UsuarioCreadoOut(TokenOut):
    mensaje: str = "Cuenta creada correctamente."


# ---------------------------------------------------------------------------
# Proveedores
# ---------------------------------------------------------------------------
class ProveedorIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=150, examples=["Distribuidora El Cisne"])
    documento: str | None = Field(
        default=None,
        description="Cédula (10 dígitos) o RUC (13 dígitos). También se acepta enviar `ruc` o `cedula`.",
        examples=["0912345678"],
    )
    ruc: str | None = Field(default=None, description="RUC de 13 dígitos (alternativa a `documento`).")
    cedula: str | None = Field(default=None, description="Cédula de 10 dígitos (alternativa a `documento`).")
    celular: str = Field(examples=["0991234567"], description="Celular de 10 dígitos.")

    @field_validator("nombre")
    @classmethod
    def _nombre(cls, valor: str) -> str:
        valor = valor.strip()
        if not valor:
            raise ValueError("El nombre del proveedor no puede estar vacío.")
        return valor

    @field_validator("documento", "ruc", "cedula", mode="before")
    @classmethod
    def _documento(cls, valor: Any) -> Any:
        return limpiar_documento(valor)

    @field_validator("celular", mode="before")
    @classmethod
    def _celular(cls, valor: Any) -> Any:
        return limpiar_celular(valor)

    @model_validator(mode="after")
    def _resolver_documento(self) -> "ProveedorIn":
        if self.documento:
            self.documento = validar_documento(self.documento)
        elif self.ruc:
            if len(self.ruc) != 13:
                raise ValueError("El RUC debe tener exactamente 13 dígitos.")
            self.documento = self.ruc
        elif self.cedula:
            if len(self.cedula) != 10:
                raise ValueError("La cédula debe tener exactamente 10 dígitos.")
            self.documento = self.cedula
        else:
            raise ValueError("Debe indicar el RUC (13 dígitos) o la cédula (10 dígitos).")
        self.celular = validar_celular(self.celular)
        return self


class ProveedorUpdate(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=150)
    documento: str | None = None
    ruc: str | None = None
    cedula: str | None = None
    celular: str | None = None

    @field_validator("nombre")
    @classmethod
    def _nombre(cls, valor: str | None) -> str | None:
        if valor is None:
            return None
        valor = valor.strip()
        if not valor:
            raise ValueError("El nombre del proveedor no puede estar vacío.")
        return valor

    @field_validator("documento", "ruc", "cedula", mode="before")
    @classmethod
    def _documento(cls, valor: Any) -> Any:
        return limpiar_documento(valor)

    @field_validator("celular", mode="before")
    @classmethod
    def _celular(cls, valor: Any) -> Any:
        return limpiar_celular(valor)

    @model_validator(mode="after")
    def _resolver_documento(self) -> "ProveedorUpdate":
        if self.documento:
            self.documento = validar_documento(self.documento)
        elif self.ruc:
            if len(self.ruc) != 13:
                raise ValueError("El RUC debe tener exactamente 13 dígitos.")
            self.documento = self.ruc
        elif self.cedula:
            if len(self.cedula) != 10:
                raise ValueError("La cédula debe tener exactamente 10 dígitos.")
            self.documento = self.cedula
        if self.celular is not None:
            self.celular = validar_celular(self.celular)
        return self


class ProveedorBreve(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str


class ProveedorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    documento: str
    tipo_documento: str
    ruc: str | None
    cedula: str | None
    celular: str
    creado_en: datetime


# ---------------------------------------------------------------------------
# Productos
# ---------------------------------------------------------------------------
class ProductoIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=200, examples=["Arroz flor"])
    categoria: Categoria = Field(default=Categoria.otro, examples=["abarrotes"])
    talla: str | None = Field(default=None, max_length=30, examples=["M"])
    color: str | None = Field(default=None, max_length=40, examples=["Rojo"])
    fecha_vencimiento: date | None = None
    precio_venta: Decimal = Field(ge=0, le=PRECIO_MAX, examples=["1.25"], description="Precio de venta (IVA incluido si aplica).")
    precio_compra: Decimal = Field(default=Decimal("0"), ge=0, le=PRECIO_MAX, examples=["0.90"])
    cantidad: Decimal = Field(
        default=Decimal("0"),
        ge=0,
        le=CANTIDAD_MAX,
        description="Existencia inicial. Puede tener hasta 3 decimales (media libra = 0.5).",
    )
    unidad_medida: UnidadMedida = Field(examples=["libra"])
    proveedor_id: int | None = Field(default=None, description="Proveedor habitual (opcional).")
    proveedor_ids: list[int] = Field(
        default_factory=list, description="Otros proveedores del producto (opcional)."
    )
    activo: bool = True

    @field_validator("nombre")
    @classmethod
    def _nombre(cls, valor: str) -> str:
        valor = valor.strip()
        if not valor:
            raise ValueError("El nombre del producto no puede estar vacío.")
        return valor

    @field_validator("talla", "color", mode="before")
    @classmethod
    def _texto_opcional(cls, valor: Any) -> Any:
        if valor is None:
            return None
        valor = str(valor).strip()
        return valor or None

    @field_validator("categoria", mode="before")
    @classmethod
    def _categoria(cls, valor: Any) -> Any:
        return normalizar_categoria(valor)

    @field_validator("unidad_medida", mode="before")
    @classmethod
    def _unidad(cls, valor: Any) -> Any:
        return normalizar_unidad(valor)


class ProductoUpdate(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=200)
    categoria: Categoria | None = None
    talla: str | None = Field(default=None, max_length=30)
    color: str | None = Field(default=None, max_length=40)
    fecha_vencimiento: date | None = None
    precio_venta: Decimal | None = Field(default=None, ge=0, le=PRECIO_MAX)
    precio_compra: Decimal | None = Field(default=None, ge=0, le=PRECIO_MAX)
    cantidad: Decimal | None = Field(
        default=None,
        ge=0,
        le=CANTIDAD_MAX,
        description="Si se envía, ajusta la existencia al valor indicado y deja el movimiento en la bitácora.",
    )
    unidad_medida: UnidadMedida | None = None
    proveedor_id: int | None = None
    proveedor_ids: list[int] | None = None
    activo: bool | None = None

    @field_validator("nombre")
    @classmethod
    def _nombre(cls, valor: str | None) -> str | None:
        if valor is None:
            return None
        valor = valor.strip()
        if not valor:
            raise ValueError("El nombre del producto no puede estar vacío.")
        return valor

    @field_validator("talla", "color", mode="before")
    @classmethod
    def _texto_opcional(cls, valor: Any) -> Any:
        if valor is None:
            return None
        valor = str(valor).strip()
        return valor or None

    @field_validator("categoria", mode="before")
    @classmethod
    def _categoria(cls, valor: Any) -> Any:
        return normalizar_categoria(valor)

    @field_validator("unidad_medida", mode="before")
    @classmethod
    def _unidad(cls, valor: Any) -> Any:
        return normalizar_unidad(valor)


class ProductoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    categoria: Categoria
    talla: str | None
    color: str | None
    fecha_vencimiento: date | None
    precio_venta: float
    precio_compra: float
    cantidad: float
    unidad_medida: UnidadMedida
    activo: bool
    proveedores: list[ProveedorBreve] = Field(default_factory=list)
    creado_en: datetime
    actualizado_en: datetime

    @computed_field
    @property
    def en_agotamiento(self) -> bool:
        """Verdadero cuando quedan 3 o menos unidades (regla del negocio)."""
        return self.cantidad <= 3


class ProductoBreve(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    unidad_medida: UnidadMedida


class AjusteCantidadIn(BaseModel):
    cantidad: Decimal = Field(ge=0, le=CANTIDAD_MAX, description="Nueva existencia (valor absoluto).")
    motivo: str = Field(default="Ajuste de inventario", min_length=1, max_length=300)


# ---------------------------------------------------------------------------
# Compras
# ---------------------------------------------------------------------------
class CompraItemIn(BaseModel):
    producto_id: int
    cantidad: Decimal = Field(gt=0, le=CANTIDAD_MAX, examples=["10"])
    precio_unitario: Decimal = Field(ge=0, le=PRECIO_MAX, examples=["0.90"])


class CompraIn(BaseModel):
    proveedor_id: int
    fecha: date | None = Field(default=None, description="Si se omite, se usa la fecha de hoy.")
    nota: str | None = Field(default=None, max_length=300)
    items: list[CompraItemIn] = Field(min_length=1)


class CompraItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    producto_id: int
    producto: ProductoBreve
    cantidad: float
    precio_unitario: float
    subtotal: float


class CompraOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    fecha: date
    proveedor_id: int
    proveedor: ProveedorBreve
    nota: str | None
    total: float
    items: list[CompraItemOut]
    creado_en: datetime


# ---------------------------------------------------------------------------
# Ventas y devoluciones
# ---------------------------------------------------------------------------
class VentaItemIn(BaseModel):
    producto_id: int
    cantidad: Decimal = Field(gt=0, le=CANTIDAD_MAX, examples=["2.5"])


class VentaIn(BaseModel):
    cliente: str | None = Field(
        default=None,
        max_length=200,
        description="Nombre del cliente cuando pide nota de venta. Opcional.",
    )
    items: list[VentaItemIn] = Field(min_length=1)

    @field_validator("cliente")
    @classmethod
    def _cliente(cls, valor: str | None) -> str | None:
        if valor is None:
            return None
        valor = valor.strip()
        return valor or None


class VentaItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    producto_id: int
    producto: ProductoBreve
    cantidad: float
    precio_unitario: float
    costo_unitario: float
    subtotal: float
    ganancia: float
    cantidad_devuelta: float


class DevolucionItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    venta_item_id: int
    producto_id: int
    producto: ProductoBreve
    cantidad: float
    precio_unitario: float
    importe: float


class DevolucionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    venta_id: int
    venta_numero: int
    fecha: datetime
    motivo: str | None
    total: float
    items: list[DevolucionItemOut]


class VentaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    numero: int
    fecha: datetime
    cliente: str | None
    total: float
    items: list[VentaItemOut]
    devoluciones: list[DevolucionOut] = Field(default_factory=list)
    creado_por: UsuarioBreve | None = None


class DevolucionItemIn(BaseModel):
    producto_id: int | None = Field(
        default=None, description="Producto devuelto. Basta con indicar este o `venta_item_id`."
    )
    venta_item_id: int | None = Field(
        default=None, description="Línea de la venta que se devuelve (alternativa a `producto_id`)."
    )
    cantidad: Decimal = Field(gt=0, le=CANTIDAD_MAX, examples=["0.5"])

    @model_validator(mode="after")
    def _identificador(self) -> "DevolucionItemIn":
        if self.producto_id is None and self.venta_item_id is None:
            raise ValueError("Indique el producto o la línea de venta que se devuelve.")
        return self


class DevolucionIn(BaseModel):
    motivo: str | None = Field(default=None, max_length=300, examples=["Producto en buen estado"])
    items: list[DevolucionItemIn] = Field(min_length=1)


# ---------------------------------------------------------------------------
# Mermas e inventario inicial
# ---------------------------------------------------------------------------
class MermaIn(BaseModel):
    producto_id: int
    cantidad: Decimal = Field(gt=0, le=CANTIDAD_MAX)
    motivo: str = Field(min_length=1, max_length=300, examples=["Producto vencido"])
    fecha: date | None = None


class MermaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    producto_id: int
    producto: ProductoBreve
    cantidad: float
    motivo: str
    fecha: date
    creado_en: datetime


class InventarioInicialItemIn(BaseModel):
    producto_id: int
    cantidad: Decimal = Field(gt=0, le=CANTIDAD_MAX)
    precio_compra: Decimal = Field(ge=0, le=PRECIO_MAX)


class InventarioInicialIn(BaseModel):
    fecha: date | None = None
    items: list[InventarioInicialItemIn] = Field(min_length=1)


class MovimientoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    producto_id: int
    tipo: str
    cantidad: float
    existencia_resultante: float
    costo_unitario: float | None
    referencia_tipo: str | None
    referencia_id: int | None
    motivo: str | None
    creado_en: datetime


class InventarioInicialOut(BaseModel):
    mensaje: str
    movimientos: list[MovimientoOut]


# ---------------------------------------------------------------------------
# Reportes
# ---------------------------------------------------------------------------
class ReporteProductoOut(BaseModel):
    producto_id: int
    nombre: str
    unidad_medida: UnidadMedida
    cantidad_vendida: float
    ganancia: float


class ReporteMensualOut(BaseModel):
    anio: int
    mes: int
    desde: datetime
    hasta: datetime
    numero_ventas: int
    numero_devoluciones: int
    total_ventas: float
    total_devoluciones: float
    ventas_netas: float
    productos_vendidos_total: float
    ganancia_total: float
    productos: list[ReporteProductoOut]
