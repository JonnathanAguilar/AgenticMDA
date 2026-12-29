"""Registro de compras e ingreso de mercadería al inventario."""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..errors import ErrorNegocio
from ..models import Compra, CompraItem, Producto, Proveedor
from ..schemas import CompraCreate
from ..utils import (
    MAXIMO_CANTIDAD,
    MAXIMO_MONTO,
    a_decimal,
    cantidad as a_cantidad,
    dinero,
    hoy_local,
)


def cargar_compra(db: Session, compra_id: int) -> Compra:
    compra = db.scalars(
        select(Compra).where(Compra.id == compra_id)
    ).one_or_none()
    if compra is None:
        raise ErrorNegocio("No se encontró la compra.", 404)
    return compra


def _resolver_proveedor(
    db: Session, proveedor_id: Optional[int], proveedor_nombre: Optional[str]
) -> Optional[Proveedor]:
    if proveedor_id is not None:
        proveedor = db.get(Proveedor, proveedor_id)
        if proveedor is None:
            raise ErrorNegocio(
                f"No existe el proveedor con id {proveedor_id}.", 404
            )
        return proveedor

    nombre = (proveedor_nombre or "").strip()
    if not nombre:
        raise ErrorNegocio(
            "Debe indicar el proveedor con proveedor_id o proveedor_nombre "
            "(también aplica a las compras personales: nombre de la persona a la que compró).",
            422,
        )

    proveedor = db.scalar(
        select(Proveedor).where(func.lower(Proveedor.nombre) == nombre.lower())
    )
    if proveedor is None:
        proveedor = Proveedor(nombre=nombre)
        db.add(proveedor)
        db.flush()
    return proveedor


def registrar_compra(
    db: Session, datos: CompraCreate, usuario_id: Optional[int] = None
) -> Compra:
    if not datos.items:
        raise ErrorNegocio("La compra debe incluir al menos un producto.", 422)

    proveedor = _resolver_proveedor(
        db, datos.proveedor_id, datos.proveedor_nombre
    )

    identificadores = [item.producto_id for item in datos.items]
    if len(identificadores) != len(set(identificadores)):
        raise ErrorNegocio(
            "No se puede repetir el mismo producto en una compra.", 422
        )

    productos = db.scalars(
        select(Producto)
        .where(Producto.id.in_(identificadores))
        .order_by(Producto.id)
        .with_for_update()
    ).all()
    mapa_productos = {producto.id: producto for producto in productos}

    inexistentes = [
        identificador
        for identificador in identificadores
        if identificador not in mapa_productos
    ]
    if inexistentes:
        lista = ", ".join(str(valor) for valor in sorted(inexistentes))
        raise ErrorNegocio(f"No existen los productos con id: {lista}.", 404)

    compra = Compra(
        proveedor_id=proveedor.id if proveedor else None,
        tipo_compra=datos.tipo_compra,
        fecha=datos.fecha or hoy_local(),
        notas=(datos.notas or "").strip() or None,
        creado_por_id=usuario_id,
    )

    total = Decimal("0")
    for item in datos.items:
        producto = mapa_productos[item.producto_id]
        if not producto.activo:
            raise ErrorNegocio(
                f"El producto '{producto.nombre}' está inactivo. Reactívalo antes de comprarlo.",
                409,
            )

        cant = a_cantidad(item.cantidad)
        costo_anterior = a_decimal(producto.precio_compra)
        venta_anterior = a_decimal(producto.precio_venta)
        nuevo_costo = dinero(item.precio_compra_unitario)
        subtotal = dinero(cant * nuevo_costo)
        if subtotal > MAXIMO_MONTO:
            raise ErrorNegocio(
                f"El importe de la línea '{producto.nombre}' excede el máximo permitido.",
                422,
            )

        # Actualiza el costo y el inventario.
        producto.precio_compra = nuevo_costo
        nuevo_stock = a_cantidad(
            a_decimal(producto.cantidad_disponible) + cant
        )
        if nuevo_stock > MAXIMO_CANTIDAD:
            raise ErrorNegocio(
                f"El inventario de '{producto.nombre}' excede el máximo permitido.",
                422,
            )
        producto.cantidad_disponible = nuevo_stock

        # Si cambió el costo, actualiza también el precio de venta. Se
        # conserva el mismo margen que tenía el producto, salvo que se
        # indique explícitamente un nuevo precio de venta.
        if item.precio_venta_nuevo is not None:
            producto.precio_venta = dinero(item.precio_venta_nuevo)
        elif costo_anterior > 0 and nuevo_costo != costo_anterior:
            precio_calculado = dinero(venta_anterior * nuevo_costo / costo_anterior)
            if precio_calculado > 0:
                producto.precio_venta = precio_calculado

        total = dinero(total + subtotal)
        if total > MAXIMO_MONTO:
            raise ErrorNegocio(
                "El importe total de la compra excede el máximo permitido.", 422
            )
        compra.items.append(
            CompraItem(
                producto_id=producto.id,
                cantidad=cant,
                precio_compra_unitario=nuevo_costo,
                subtotal=subtotal,
                precio_venta_resultante=dinero(producto.precio_venta),
            )
        )

    compra.total = total
    db.add(compra)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ErrorNegocio(
            "No se pudo registrar la compra por un conflicto con los datos. "
            "Verifica los productos e inténtalo nuevamente.",
            409,
        ) from exc

    return cargar_compra(db, compra.id)
