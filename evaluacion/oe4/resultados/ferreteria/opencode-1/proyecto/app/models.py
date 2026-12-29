"""Modelos de la base de datos."""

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
    Integer,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .utils import a_decimal, ahora_local, hoy_local


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(
        String(255), nullable=False, unique=True, index=True
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=ahora_local
    )


class Proveedor(Base):
    __tablename__ = "proveedores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(
        String(160), nullable=False, unique=True, index=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=ahora_local
    )

    compras: Mapped[list["Compra"]] = relationship(back_populates="proveedor")


class Producto(Base):
    __tablename__ = "productos"
    __table_args__ = (
        CheckConstraint(
            "iva_porcentaje IN (0, 5, 15)", name="ck_productos_iva_valido"
        ),
        CheckConstraint(
            "cantidad_disponible >= 0", name="ck_productos_stock_no_negativo"
        ),
        CheckConstraint(
            "cantidad_minima >= 0", name="ck_productos_minimo_no_negativo"
        ),
        CheckConstraint(
            "precio_venta >= 0", name="ck_productos_precio_venta_no_negativo"
        ),
        CheckConstraint(
            "precio_compra >= 0", name="ck_productos_precio_compra_no_negativo"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    unidad_medida: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unidad"
    )
    precio_venta: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0")
    )
    precio_compra: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0")
    )
    cantidad_disponible: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0")
    )
    cantidad_minima: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0")
    )
    iva_porcentaje: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("15")
    )
    activo: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=ahora_local
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=ahora_local, onupdate=ahora_local
    )

    @property
    def bajo_minimo(self) -> bool:
        return self.cantidad_disponible <= self.cantidad_minima

    @property
    def faltante(self) -> Decimal:
        diferencia = self.cantidad_minima - self.cantidad_disponible
        return diferencia if diferencia > 0 else Decimal("0")


class Compra(Base):
    __tablename__ = "compras"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    proveedor_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("proveedores.id"), nullable=True
    )
    tipo_compra: Mapped[str] = mapped_column(
        String(20), nullable=False, default="proveedor"
    )
    fecha: Mapped[date] = mapped_column(
        Date, nullable=False, default=hoy_local, index=True
    )
    total: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0")
    )
    notas: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    creado_por_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id"), nullable=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=ahora_local
    )

    proveedor: Mapped[Optional[Proveedor]] = relationship(
        back_populates="compras", lazy="joined"
    )
    items: Mapped[list["CompraItem"]] = relationship(
        back_populates="compra",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="CompraItem.id",
    )

    @property
    def proveedor_nombre(self) -> Optional[str]:
        return self.proveedor.nombre if self.proveedor else None


class CompraItem(Base):
    __tablename__ = "compra_items"
    __table_args__ = (
        CheckConstraint("cantidad > 0", name="ck_compra_items_cantidad_positiva"),
        CheckConstraint(
            "precio_compra_unitario >= 0",
            name="ck_compra_items_precio_no_negativo",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    compra_id: Mapped[int] = mapped_column(
        ForeignKey("compras.id", ondelete="CASCADE"), nullable=False, index=True
    )
    producto_id: Mapped[int] = mapped_column(
        ForeignKey("productos.id"), nullable=False, index=True
    )
    cantidad: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    precio_compra_unitario: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    precio_venta_resultante: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    compra: Mapped[Compra] = relationship(back_populates="items")
    producto: Mapped[Producto] = relationship(lazy="joined")

    @property
    def producto_nombre(self) -> str:
        return self.producto.nombre


class Venta(Base):
    __tablename__ = "ventas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tipo_documento: Mapped[str] = mapped_column(String(20), nullable=False)
    fecha: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=ahora_local, index=True
    )
    cliente_nombre: Mapped[str] = mapped_column(String(160), nullable=False)
    cliente_identificacion: Mapped[Optional[str]] = mapped_column(
        String(40), nullable=True
    )
    cliente_telefono: Mapped[Optional[str]] = mapped_column(
        String(40), nullable=True
    )
    cliente_direccion: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True
    )
    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0")
    )
    descuento_porcentaje: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0")
    )
    descuento_monto: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0")
    )
    base_imponible: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0")
    )
    iva_monto: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0")
    )
    total: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0")
    )
    numero_comprobante: Mapped[Optional[str]] = mapped_column(
        String(30), nullable=True, unique=True
    )
    clave_acceso: Mapped[Optional[str]] = mapped_column(
        String(60), nullable=True, unique=True
    )
    estado_comprobante: Mapped[str] = mapped_column(
        String(30), nullable=False, default="no_aplica"
    )
    creado_por_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id"), nullable=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=ahora_local
    )

    items: Mapped[list["VentaItem"]] = relationship(
        back_populates="venta",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="VentaItem.id",
    )


class VentaItem(Base):
    __tablename__ = "venta_items"
    __table_args__ = (
        CheckConstraint("cantidad > 0", name="ck_venta_items_cantidad_positiva"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    venta_id: Mapped[int] = mapped_column(
        ForeignKey("ventas.id", ondelete="CASCADE"), nullable=False, index=True
    )
    producto_id: Mapped[int] = mapped_column(
        ForeignKey("productos.id"), nullable=False, index=True
    )
    cantidad: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    precio_unitario: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )
    iva_porcentaje: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False
    )
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    descuento_monto: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False
    )
    base_imponible: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False
    )
    iva_monto: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    venta: Mapped[Venta] = relationship(back_populates="items")
    producto: Mapped[Producto] = relationship(lazy="joined")

    @property
    def producto_nombre(self) -> str:
        return self.producto.nombre

    @property
    def producto_unidad_medida(self) -> str:
        return self.producto.unidad_medida


class Proforma(Base):
    __tablename__ = "proformas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    numero: Mapped[Optional[str]] = mapped_column(
        String(30), nullable=True, unique=True
    )
    fecha: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=ahora_local
    )
    fecha_validez: Mapped[date] = mapped_column(Date, nullable=False)
    cliente_nombre: Mapped[str] = mapped_column(String(160), nullable=False)
    cliente_identificacion: Mapped[Optional[str]] = mapped_column(
        String(40), nullable=True
    )
    cliente_telefono: Mapped[Optional[str]] = mapped_column(
        String(40), nullable=True
    )
    cliente_direccion: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True
    )
    tipo_documento: Mapped[str] = mapped_column(
        String(20), nullable=False, default="factura"
    )
    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0")
    )
    descuento_porcentaje: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0")
    )
    descuento_monto: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0")
    )
    base_imponible: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0")
    )
    iva_monto: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0")
    )
    total: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0")
    )
    estado: Mapped[str] = mapped_column(
        String(20), nullable=False, default="vigente", index=True
    )
    venta_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("ventas.id"), nullable=True
    )
    notas: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    creado_por_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id"), nullable=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=ahora_local
    )

    items: Mapped[list["ProformaItem"]] = relationship(
        back_populates="proforma",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="ProformaItem.id",
    )

    @property
    def vencida(self) -> bool:
        return self.estado == "vigente" and self.fecha_validez < hoy_local()


class ProformaItem(Base):
    __tablename__ = "proforma_items"
    __table_args__ = (
        CheckConstraint(
            "cantidad > 0", name="ck_proforma_items_cantidad_positiva"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    proforma_id: Mapped[int] = mapped_column(
        ForeignKey("proformas.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    producto_id: Mapped[int] = mapped_column(
        ForeignKey("productos.id"), nullable=False, index=True
    )
    cantidad: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    precio_unitario: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )
    iva_porcentaje: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False
    )
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    descuento_monto: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False
    )
    base_imponible: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False
    )
    iva_monto: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    proforma: Mapped[Proforma] = relationship(back_populates="items")
    producto: Mapped[Producto] = relationship(lazy="joined")

    @property
    def producto_nombre(self) -> str:
        return self.producto.nombre

    @property
    def producto_unidad_medida(self) -> str:
        return self.producto.unidad_medida


class Prestamo(Base):
    __tablename__ = "prestamos"
    __table_args__ = (
        CheckConstraint("cantidad > 0", name="ck_prestamos_cantidad_positiva"),
        CheckConstraint(
            "cantidad_devuelta >= 0 AND cantidad_devuelta <= cantidad",
            name="ck_prestamos_devuelto_valido",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    producto_id: Mapped[int] = mapped_column(
        ForeignKey("productos.id"), nullable=False, index=True
    )
    cantidad: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    cantidad_devuelta: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=Decimal("0")
    )
    amigo: Mapped[str] = mapped_column(String(160), nullable=False)
    fecha: Mapped[date] = mapped_column(
        Date, nullable=False, default=hoy_local, index=True
    )
    estado: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pendiente", index=True
    )
    notas: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    venta_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("ventas.id"), nullable=True
    )
    creado_por_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id"), nullable=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=ahora_local
    )

    producto: Mapped[Producto] = relationship(lazy="joined")

    @property
    def producto_nombre(self) -> str:
        return self.producto.nombre

    @property
    def cantidad_pendiente(self) -> Decimal:
        pendiente = a_decimal(self.cantidad) - a_decimal(self.cantidad_devuelta)
        return pendiente if pendiente > 0 else Decimal("0")


class Gasto(Base):
    __tablename__ = "gastos"
    __table_args__ = (
        CheckConstraint("monto > 0", name="ck_gastos_monto_positivo"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fecha: Mapped[date] = mapped_column(
        Date, nullable=False, default=hoy_local, index=True
    )
    concepto: Mapped[str] = mapped_column(String(255), nullable=False)
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    creado_por_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id"), nullable=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=ahora_local
    )
