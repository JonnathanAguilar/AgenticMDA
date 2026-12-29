"""Registro de compras y actualización de precios e inventario."""

from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from ..models import Compra, CompraItem, Producto, Proveedor
from ..schemas import CompraIn
from ..utils import a_decimal, cantidad, dinero
from .ventas import obtener_productos_bloqueados


def registrar_compra(db: Session, datos: CompraIn) -> Compra:
    proveedor = db.get(Proveedor, datos.proveedor_id)
    if proveedor is None:
        raise HTTPException(status_code=404, detail="El proveedor indicado no existe.")

    productos = obtener_productos_bloqueados(
        db, sorted({item.producto_id for item in datos.items})
    )
    inexistentes = [
        item.producto_id
        for item in datos.items
        if item.producto_id not in productos
    ]
    if inexistentes:
        raise HTTPException(
            status_code=400,
            detail=(
                "No existen los productos con id: "
                + ", ".join(str(pid) for pid in sorted(set(inexistentes)))
                + "."
            ),
        )

    compra = Compra(
        proveedor_id=datos.proveedor_id,
        fecha=datos.fecha,
        total=Decimal("0.00"),
    )

    total = Decimal("0.00")
    for item in datos.items:
        producto = productos[item.producto_id]
        cant = cantidad(item.cantidad)
        costo = dinero(item.costo_unitario)
        costo_anterior = dinero(producto.precio_compra)

        if item.precio_venta_nuevo is not None:
            producto.precio_venta = dinero(item.precio_venta_nuevo)
        elif costo != costo_anterior and costo_anterior > 0:
            nuevo_precio = a_decimal(producto.precio_venta) * costo / costo_anterior
            producto.precio_venta = dinero(nuevo_precio)

        producto.precio_compra = costo
        producto.stock = cantidad(a_decimal(producto.stock) + cant)

        subtotal = dinero(costo * cant)
        compra.items.append(
            CompraItem(
                producto_id=producto.id,
                nombre_producto=producto.nombre,
                cantidad=cant,
                costo_unitario=costo,
                subtotal=subtotal,
            )
        )
        total += subtotal

    compra.total = dinero(total)
    db.add(compra)
    db.commit()

    return db.execute(
        select(Compra)
        .options(
            joinedload(Compra.proveedor),
            selectinload(Compra.items),
        )
        .where(Compra.id == compra.id)
    ).scalar_one()
