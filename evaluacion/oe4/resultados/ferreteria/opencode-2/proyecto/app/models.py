"""Modelos de datos del negocio."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .config import ahora_utc, hoy_local
from .database import Base

MONTO = Numeric(14, 2)
PRECIO = Numeric(12, 2)
CANTIDAD = Numeric(14, 3)


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    nombre: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=ahora_utc, server_default=func.now()
    )


class Proveedor(Base):
    __tablename__ = "proveedores"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150), unique=True, index=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=ahora_utc, server_default=func.now()
    )


class Producto(Base):
    __tablename__ = "productos"
    __table_args__ = (
        CheckConstraint("iva_porcentaje IN (0, 5, 15)", name="ck_producto_iva"),
        CheckConstraint("precio_venta >= 0", name="ck_producto_precio_venta"),
        CheckConstraint("precio_compra >= 0", name="ck_producto_precio_compra"),
        CheckConstraint("stock >= 0", name="ck_producto_stock"),
        CheckConstraint("stock_minimo >= 0", name="ck_producto_stock_minimo"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150), unique=True, index=True)
    unidad: Mapped[str] = mapped_column(String(20), default="unidad")
    precio_venta: Mapped[Decimal] = mapped_column(PRECIO, default=Decimal("0.00"))
    precio_compra: Mapped[Decimal] = mapped_column(PRECIO, default=Decimal("0.00"))
    stock: Mapped[Decimal] = mapped_column(CANTIDAD, default=Decimal("0.000"))
    stock_minimo: Mapped[Decimal] = mapped_column(CANTIDAD, default=Decimal("0.000"))
    iva_porcentaje: Mapped[int] = mapped_column(SmallInteger, default=15)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=ahora_utc, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=ahora_utc,
        onupdate=ahora_utc,
        server_default=func.now(),
    )

    @property
    def bajo_stock(self) -> bool:
        return Decimal(self.stock) <= Decimal(self.stock_minimo)


class Compra(Base):
    __tablename__ = "compras"

    id: Mapped[int] = mapped_column(primary_key=True)
    proveedor_id: Mapped[int] = mapped_column(ForeignKey("proveedores.id"))
    fecha: Mapped[date] = mapped_column(Date, index=True)
    total: Mapped[Decimal] = mapped_column(MONTO, default=Decimal("0.00"))
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=ahora_utc, server_default=func.now()
    )

    proveedor: Mapped[Proveedor] = relationship(lazy="joined")
    items: Mapped[list[CompraItem]] = relationship(
        back_populates="compra",
        cascade="all, delete-orphan",
        order_by="CompraItem.id",
    )


class CompraItem(Base):
    __tablename__ = "compra_items"
    __table_args__ = (
        CheckConstraint("cantidad > 0", name="ck_compra_item_cantidad"),
        CheckConstraint("costo_unitario >= 0", name="ck_compra_item_costo"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    compra_id: Mapped[int] = mapped_column(ForeignKey("compras.id", ondelete="CASCADE"))
    producto_id: Mapped[int] = mapped_column(ForeignKey("productos.id"))
    nombre_producto: Mapped[str] = mapped_column(String(150))
    cantidad: Mapped[Decimal] = mapped_column(CANTIDAD)
    costo_unitario: Mapped[Decimal] = mapped_column(PRECIO)
    subtotal: Mapped[Decimal] = mapped_column(MONTO)

    compra: Mapped[Compra] = relationship(back_populates="items")
    producto: Mapped[Producto] = relationship(lazy="joined")


class Venta(Base):
    __tablename__ = "ventas"
    __table_args__ = (
        CheckConstraint("tipo_comprobante IN ('factura', 'nota_venta')", name="ck_venta_tipo"),
        CheckConstraint(
            "descuento_porcentaje IN (0, 2, 3)", name="ck_venta_descuento"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[str | None] = mapped_column(String(30), unique=True, nullable=True)
    tipo_comprobante: Mapped[str] = mapped_column(String(20), index=True)
    cliente_nombre: Mapped[str] = mapped_column(String(150))
    cliente_identificacion: Mapped[str] = mapped_column(String(20))
    cliente_telefono: Mapped[str] = mapped_column(String(30), default="")
    cliente_direccion: Mapped[str] = mapped_column(String(250), default="")
    fecha: Mapped[date] = mapped_column(Date, index=True)
    descuento_porcentaje: Mapped[int] = mapped_column(SmallInteger, default=0)
    subtotal: Mapped[Decimal] = mapped_column(MONTO)
    descuento_monto: Mapped[Decimal] = mapped_column(MONTO)
    base_imponible: Mapped[Decimal] = mapped_column(MONTO)
    iva_monto: Mapped[Decimal] = mapped_column(MONTO)
    total: Mapped[Decimal] = mapped_column(MONTO)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=ahora_utc, server_default=func.now()
    )

    usuario: Mapped[Usuario] = relationship(lazy="joined")
    items: Mapped[list[VentaItem]] = relationship(
        back_populates="venta",
        cascade="all, delete-orphan",
        order_by="VentaItem.id",
    )
    comprobante: Mapped[Comprobante | None] = relationship(
        back_populates="venta",
        cascade="all, delete-orphan",
        uselist=False,
    )
    prestamos: Mapped[list[Prestamo]] = relationship(
        back_populates="venta", order_by="Prestamo.id"
    )


class VentaItem(Base):
    __tablename__ = "venta_items"
    __table_args__ = (CheckConstraint("cantidad > 0", name="ck_venta_item_cantidad"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    venta_id: Mapped[int] = mapped_column(ForeignKey("ventas.id", ondelete="CASCADE"))
    producto_id: Mapped[int] = mapped_column(ForeignKey("productos.id"))
    nombre_producto: Mapped[str] = mapped_column(String(150))
    unidad: Mapped[str] = mapped_column(String(20))
    cantidad: Mapped[Decimal] = mapped_column(CANTIDAD)
    precio_unitario: Mapped[Decimal] = mapped_column(PRECIO)
    iva_porcentaje: Mapped[int] = mapped_column(SmallInteger)
    subtotal: Mapped[Decimal] = mapped_column(MONTO)
    descuento: Mapped[Decimal] = mapped_column(MONTO)
    base_imponible: Mapped[Decimal] = mapped_column(MONTO)
    iva: Mapped[Decimal] = mapped_column(MONTO)
    total: Mapped[Decimal] = mapped_column(MONTO)

    venta: Mapped[Venta] = relationship(back_populates="items")
    producto: Mapped[Producto] = relationship(lazy="joined")


class Proforma(Base):
    __tablename__ = "proformas"
    __table_args__ = (
        CheckConstraint(
            "descuento_porcentaje IN (0, 2, 3)", name="ck_proforma_descuento"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[str | None] = mapped_column(String(30), unique=True, nullable=True)
    cliente_nombre: Mapped[str] = mapped_column(String(150))
    cliente_identificacion: Mapped[str] = mapped_column(String(20))
    cliente_telefono: Mapped[str] = mapped_column(String(30), default="")
    cliente_direccion: Mapped[str] = mapped_column(String(250), default="")
    fecha: Mapped[date] = mapped_column(Date, index=True)
    fecha_validez: Mapped[date] = mapped_column(Date, index=True)
    descuento_porcentaje: Mapped[int] = mapped_column(SmallInteger, default=0)
    subtotal: Mapped[Decimal] = mapped_column(MONTO)
    descuento_monto: Mapped[Decimal] = mapped_column(MONTO)
    base_imponible: Mapped[Decimal] = mapped_column(MONTO)
    iva_monto: Mapped[Decimal] = mapped_column(MONTO)
    total: Mapped[Decimal] = mapped_column(MONTO)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=ahora_utc, server_default=func.now()
    )

    usuario: Mapped[Usuario] = relationship(lazy="joined")
    items: Mapped[list[ProformaItem]] = relationship(
        back_populates="proforma",
        cascade="all, delete-orphan",
        order_by="ProformaItem.id",
    )

    @property
    def vencida(self) -> bool:
        return self.fecha_validez < hoy_local()


class ProformaItem(Base):
    __tablename__ = "proforma_items"
    __table_args__ = (
        CheckConstraint("cantidad > 0", name="ck_proforma_item_cantidad"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    proforma_id: Mapped[int] = mapped_column(
        ForeignKey("proformas.id", ondelete="CASCADE")
    )
    producto_id: Mapped[int] = mapped_column(ForeignKey("productos.id"))
    nombre_producto: Mapped[str] = mapped_column(String(150))
    unidad: Mapped[str] = mapped_column(String(20))
    cantidad: Mapped[Decimal] = mapped_column(CANTIDAD)
    precio_unitario: Mapped[Decimal] = mapped_column(PRECIO)
    iva_porcentaje: Mapped[int] = mapped_column(SmallInteger)
    subtotal: Mapped[Decimal] = mapped_column(MONTO)
    descuento: Mapped[Decimal] = mapped_column(MONTO)
    base_imponible: Mapped[Decimal] = mapped_column(MONTO)
    iva: Mapped[Decimal] = mapped_column(MONTO)
    total: Mapped[Decimal] = mapped_column(MONTO)

    proforma: Mapped[Proforma] = relationship(back_populates="items")
    producto: Mapped[Producto] = relationship(lazy="joined")


class Prestamo(Base):
    __tablename__ = "prestamos"
    __table_args__ = (
        CheckConstraint("cantidad > 0", name="ck_prestamo_cantidad"),
        CheckConstraint(
            "estado IN ('pendiente', 'devuelto')", name="ck_prestamo_estado"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    venta_id: Mapped[int | None] = mapped_column(
        ForeignKey("ventas.id", ondelete="SET NULL"), nullable=True
    )
    producto_id: Mapped[int] = mapped_column(ForeignKey("productos.id"))
    nombre_producto: Mapped[str] = mapped_column(String(150))
    cantidad: Mapped[Decimal] = mapped_column(CANTIDAD)
    amigo_nombre: Mapped[str] = mapped_column(String(150))
    fecha: Mapped[date] = mapped_column(Date, index=True)
    estado: Mapped[str] = mapped_column(String(20), default="pendiente", index=True)
    fecha_devolucion: Mapped[date | None] = mapped_column(Date, nullable=True)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=ahora_utc, server_default=func.now()
    )

    venta: Mapped[Venta | None] = relationship(back_populates="prestamos")
    producto: Mapped[Producto] = relationship(lazy="joined")


class Gasto(Base):
    __tablename__ = "gastos"
    __table_args__ = (CheckConstraint("monto > 0", name="ck_gasto_monto"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    concepto: Mapped[str] = mapped_column(String(200))
    monto: Mapped[Decimal] = mapped_column(MONTO)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=ahora_utc, server_default=func.now()
    )


class Comprobante(Base):
    __tablename__ = "comprobantes"

    id: Mapped[int] = mapped_column(primary_key=True)
    venta_id: Mapped[int] = mapped_column(
        ForeignKey("ventas.id", ondelete="CASCADE"), unique=True
    )
    numero: Mapped[str] = mapped_column(String(30))
    clave_acceso: Mapped[str] = mapped_column(String(49), unique=True)
    tipo: Mapped[str] = mapped_column(String(30), default="FACTURA_ELECTRONICA")
    estado: Mapped[str] = mapped_column(String(20), default="AUTORIZADO")
    fecha_emision: Mapped[date] = mapped_column(Date)
    xml: Mapped[str] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=ahora_utc, server_default=func.now()
    )

    venta: Mapped[Venta] = relationship(back_populates="comprobante")
