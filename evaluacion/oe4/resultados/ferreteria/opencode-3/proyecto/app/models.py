"""Modelos de datos de la ferretería."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .utils import ahora_local, hoy_local


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(150), nullable=False)
    usuario: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora_local, nullable=False)


class Proveedor(Base):
    __tablename__ = "proveedores"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora_local, nullable=False)


class Producto(Base):
    __tablename__ = "productos"
    __table_args__ = (
        CheckConstraint("iva_porcentaje IN (0, 5, 15)", name="ck_producto_iva"),
        CheckConstraint("precio_venta >= 0 AND precio_compra >= 0", name="ck_producto_precios"),
        CheckConstraint(
            "cantidad_disponible >= 0 AND cantidad_minima >= 0", name="ck_producto_cantidades"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    unidad: Mapped[str] = mapped_column(String(30), nullable=False, default="UNIDAD")
    precio_venta: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    precio_compra: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    cantidad_disponible: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    cantidad_minima: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    iva_porcentaje: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=15)
    proveedor_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("proveedores.id", ondelete="SET NULL"), nullable=True
    )
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora_local, nullable=False)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=ahora_local, onupdate=ahora_local, nullable=False
    )

    proveedor: Mapped[Optional[Proveedor]] = relationship(lazy="selectin")

    @property
    def bajo_stock(self) -> bool:
        return self.cantidad_disponible <= self.cantidad_minima

    @property
    def faltante(self) -> Decimal:
        diferencia = self.cantidad_minima - self.cantidad_disponible
        return diferencia if diferencia > 0 else Decimal("0")


class Compra(Base):
    __tablename__ = "compras"

    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[Optional[str]] = mapped_column(String(30), unique=True, nullable=True)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False, default="PROVEEDOR")
    proveedor_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("proveedores.id", ondelete="SET NULL"), nullable=True
    )
    # Nombre del proveedor o de la persona a la que se le compró (compras personales).
    proveedor_nombre: Mapped[str] = mapped_column(String(200), nullable=False)
    fecha_recepcion: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora_local, nullable=False)

    proveedor: Mapped[Optional[Proveedor]] = relationship(lazy="joined")
    items: Mapped[list["CompraItem"]] = relationship(
        back_populates="compra",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="CompraItem.id",
    )


class CompraItem(Base):
    __tablename__ = "compra_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    compra_id: Mapped[int] = mapped_column(ForeignKey("compras.id", ondelete="CASCADE"), nullable=False)
    producto_id: Mapped[int] = mapped_column(ForeignKey("productos.id"), nullable=False)
    nombre_producto: Mapped[str] = mapped_column(String(200), nullable=False)
    cantidad: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    precio_compra: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    precio_venta_nuevo: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    compra: Mapped[Compra] = relationship(back_populates="items")


class Venta(Base):
    __tablename__ = "ventas"

    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[Optional[str]] = mapped_column(String(30), unique=True, nullable=True)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)  # FACTURA | NOTA_VENTA
    cliente_nombre: Mapped[str] = mapped_column(String(200), nullable=False)
    cliente_identificacion: Mapped[str] = mapped_column(String(50), nullable=False, default="")
    cliente_telefono: Mapped[str] = mapped_column(String(50), nullable=False, default="")
    cliente_direccion: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    fecha: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=ahora_local, nullable=False, index=True
    )
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    descuento_porcentaje: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    descuento: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    base_imponible: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    iva: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="EMITIDA")
    factura_electronica_estado: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    clave_acceso: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    numero_autorizacion: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    fecha_autorizacion: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora_local, nullable=False)

    items: Mapped[list["VentaItem"]] = relationship(
        back_populates="venta",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="VentaItem.id",
    )


class VentaItem(Base):
    __tablename__ = "venta_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    venta_id: Mapped[int] = mapped_column(ForeignKey("ventas.id", ondelete="CASCADE"), nullable=False)
    producto_id: Mapped[int] = mapped_column(ForeignKey("productos.id"), nullable=False)
    nombre_producto: Mapped[str] = mapped_column(String(200), nullable=False)
    cantidad: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    precio_unitario: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    iva_porcentaje: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    descuento: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    base_imponible: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    iva: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    venta: Mapped[Venta] = relationship(back_populates="items")


class Proforma(Base):
    __tablename__ = "proformas"

    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[Optional[str]] = mapped_column(String(30), unique=True, nullable=True)
    cliente_nombre: Mapped[str] = mapped_column(String(200), nullable=False)
    cliente_identificacion: Mapped[str] = mapped_column(String(50), nullable=False, default="")
    cliente_telefono: Mapped[str] = mapped_column(String(50), nullable=False, default="")
    cliente_direccion: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    fecha: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=ahora_local, nullable=False, index=True
    )
    fecha_validez: Mapped[date] = mapped_column(Date, nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    descuento_porcentaje: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    descuento: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    base_imponible: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    iva: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="VIGENTE")
    venta_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("ventas.id", ondelete="SET NULL"), nullable=True
    )
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora_local, nullable=False)

    items: Mapped[list["ProformaItem"]] = relationship(
        back_populates="proforma",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="ProformaItem.id",
    )

    @property
    def vigente(self) -> bool:
        return self.estado == "VIGENTE" and self.fecha_validez >= hoy_local()


class ProformaItem(Base):
    __tablename__ = "proforma_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    proforma_id: Mapped[int] = mapped_column(
        ForeignKey("proformas.id", ondelete="CASCADE"), nullable=False
    )
    producto_id: Mapped[int] = mapped_column(ForeignKey("productos.id"), nullable=False)
    nombre_producto: Mapped[str] = mapped_column(String(200), nullable=False)
    cantidad: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    precio_unitario: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    iva_porcentaje: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    descuento: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    base_imponible: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    iva: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    proforma: Mapped[Proforma] = relationship(back_populates="items")


class Prestamo(Base):
    """Productos que se pidieron prestados a otro ferretero y que deben reponerse."""

    __tablename__ = "prestamos"

    id: Mapped[int] = mapped_column(primary_key=True)
    producto_id: Mapped[int] = mapped_column(ForeignKey("productos.id"), nullable=False)
    nombre_producto: Mapped[str] = mapped_column(String(200), nullable=False)
    cantidad: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    cantidad_devuelta: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    amigo_nombre: Mapped[str] = mapped_column(String(200), nullable=False)
    fecha: Mapped[date] = mapped_column(Date, nullable=False)
    venta_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("ventas.id", ondelete="SET NULL"), nullable=True
    )
    observaciones: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora_local, nullable=False)

    @property
    def cantidad_pendiente(self) -> Decimal:
        pendiente = self.cantidad - self.cantidad_devuelta
        return pendiente if pendiente > 0 else Decimal("0")

    @property
    def estado(self) -> str:
        return "PENDIENTE" if self.cantidad_pendiente > 0 else "DEVUELTO"


class Gasto(Base):
    """Otros gastos del local (no incluye compras de mercadería)."""

    __tablename__ = "gastos"

    id: Mapped[int] = mapped_column(primary_key=True)
    fecha: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    descripcion: Mapped[str] = mapped_column(String(300), nullable=False)
    categoria: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    monto: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora_local, nullable=False)
