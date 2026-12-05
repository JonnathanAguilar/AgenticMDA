"""Registro y conversión de proformas (sin mover inventario)."""

from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import hoy_local
from ..models import Producto, Proforma, ProformaItem, Usuario
from ..schemas import (
    ConversionProformaIn,
    ProformaIn,
    VentaIn,
    VentaItemIn,
)
from ..utils import a_decimal, cantidad, dinero
from .ventas import registrar_venta

CIEN = Decimal("100")


def _productos(db: Session, ids: set[int]) -> dict[int, Producto]:
    if not ids:
        return {}
    filas = (
        db.execute(select(Producto).where(Producto.id.in_(sorted(ids)))).scalars().all()
    )
    return {producto.id: producto for producto in filas}


def registrar_proforma(
    db: Session, datos: ProformaIn, usuario: Usuario
) -> Proforma:
    cantidades: dict[int, Decimal] = {}
    for item in datos.items:
        valor = cantidad(item.cantidad)
        if valor <= 0:
            raise HTTPException(
                status_code=400, detail="Todas las cantidades deben ser mayores que cero."
            )
        cantidades[item.producto_id] = cantidades.get(
            item.producto_id, Decimal("0.000")
        ) + valor

    productos = _productos(db, set(cantidades))
    inexistentes = [pid for pid in cantidades if pid not in productos]
    if inexistentes:
        raise HTTPException(
            status_code=400,
            detail=(
                "No existen los productos con id: "
                + ", ".join(str(pid) for pid in sorted(inexistentes))
                + "."
            ),
        )

    descuento_pct = Decimal(datos.descuento_porcentaje)
    proforma = Proforma(
        numero=None,
        cliente_nombre=datos.cliente.nombre,
        cliente_identificacion=datos.cliente.identificacion,
        cliente_telefono=datos.cliente.telefono,
        cliente_direccion=datos.cliente.direccion,
        fecha=hoy_local(),
        fecha_validez=datos.fecha_validez,
        descuento_porcentaje=datos.descuento_porcentaje,
        subtotal=Decimal("0.00"),
        descuento_monto=Decimal("0.00"),
        base_imponible=Decimal("0.00"),
        iva_monto=Decimal("0.00"),
        total=Decimal("0.00"),
        usuario_id=usuario.id,
    )

    subtotal_total = Decimal("0.00")
    descuento_total = Decimal("0.00")
    base_total = Decimal("0.00")
    iva_total = Decimal("0.00")
    total_total = Decimal("0.00")

    for producto_id in sorted(cantidades):
        producto = productos[producto_id]
        cant = cantidades[producto_id]
        precio = dinero(producto.precio_venta)
        subtotal_linea = dinero(precio * cant)
        descuento_linea = dinero(subtotal_linea * descuento_pct / CIEN)
        base_linea = dinero(subtotal_linea - descuento_linea)
        iva_linea = dinero(base_linea * Decimal(producto.iva_porcentaje) / CIEN)
        total_linea = dinero(base_linea + iva_linea)

        proforma.items.append(
            ProformaItem(
                producto_id=producto_id,
                nombre_producto=producto.nombre,
                unidad=producto.unidad,
                cantidad=cant,
                precio_unitario=precio,
                iva_porcentaje=producto.iva_porcentaje,
                subtotal=subtotal_linea,
                descuento=descuento_linea,
                base_imponible=base_linea,
                iva=iva_linea,
                total=total_linea,
            )
        )

        subtotal_total += subtotal_linea
        descuento_total += descuento_linea
        base_total += base_linea
        iva_total += iva_linea
        total_total += total_linea

    proforma.subtotal = dinero(subtotal_total)
    proforma.descuento_monto = dinero(descuento_total)
    proforma.base_imponible = dinero(base_total)
    proforma.iva_monto = dinero(iva_total)
    proforma.total = dinero(total_total)

    db.add(proforma)
    db.flush()
    proforma.numero = f"PRO-001-{proforma.id:06d}"
    db.commit()

    return db.execute(
        select(Proforma)
        .options(selectinload(Proforma.items))
        .where(Proforma.id == proforma.id)
    ).scalar_one()


def convertir_proforma(
    db: Session,
    proforma: Proforma,
    datos: ConversionProformaIn,
    usuario: Usuario,
):
    """Crea la venta usando los precios vigentes del día, no los de la proforma."""
    items = [
        VentaItemIn(producto_id=item.producto_id, cantidad=item.cantidad)
        for item in proforma.items
    ]
    venta_in = VentaIn(
        tipo_comprobante=datos.tipo_comprobante,
        cliente={
            "nombre": proforma.cliente_nombre,
            "identificacion": proforma.cliente_identificacion,
            "telefono": proforma.cliente_telefono,
            "direccion": proforma.cliente_direccion,
        },
        descuento_porcentaje=proforma.descuento_porcentaje,
        items=items,
        permitir_prestamo=datos.permitir_prestamo,
        amigo_nombre=datos.amigo_nombre,
    )
    return registrar_venta(db, venta_in, usuario)
