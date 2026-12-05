"""Lógica de negocio compartida por los routers."""
from __future__ import annotations

import secrets
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import (
    Compra,
    CompraItem,
    Prestamo,
    Producto,
    Proforma,
    ProformaItem,
    Proveedor,
    Venta,
    VentaItem,
)
from .utils import ZONA_LOCAL, cantidad as redondear_cantidad, dec, hoy_local, monto as redondear_monto

CIEN = Decimal("100")
DESCUENTOS_VALIDOS = (Decimal("0"), Decimal("2"), Decimal("3"))


# ---------------------------------------------------------------------------
# Validaciones y búsquedas auxiliares
# ---------------------------------------------------------------------------
def validar_descuento(valor: object) -> Decimal:
    porcentaje = dec(valor)
    if porcentaje not in DESCUENTOS_VALIDOS:
        raise HTTPException(
            status_code=400,
            detail="El descuento solo puede ser 0, 2 o 3 por ciento",
        )
    return porcentaje


def _productos_bloqueados(db: Session, ids: set[int]) -> dict[int, Producto]:
    productos = db.scalars(
        select(Producto).where(Producto.id.in_(ids)).with_for_update()
    ).all()
    return {producto.id: producto for producto in productos}


def _validar_items_no_vacios(items: Sequence[object]) -> None:
    if not items:
        raise HTTPException(status_code=400, detail="Debe registrar al menos un producto")


def _demanda_por_producto(items: Sequence[object]) -> dict[int, Decimal]:
    demanda: dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
    for item in items:
        cantidad_item = dec(item.cantidad)
        if cantidad_item <= 0:
            raise HTTPException(status_code=400, detail="Las cantidades deben ser mayores a cero")
        demanda[item.producto_id] += cantidad_item
    return {producto_id: redondear_cantidad(cantidad) for producto_id, cantidad in demanda.items()}


def _fecha_venta(fecha: Optional[datetime]) -> datetime:
    if fecha is None:
        return datetime.now(ZONA_LOCAL)
    if fecha.tzinfo is None:
        return fecha.replace(tzinfo=ZONA_LOCAL)
    return fecha


# ---------------------------------------------------------------------------
# Ventas
# ---------------------------------------------------------------------------
def crear_venta(
    db: Session,
    *,
    tipo: str,
    items: Sequence[object],
    usuario_id: int,
    cliente_nombre: str,
    cliente_identificacion: str,
    cliente_telefono: str,
    cliente_direccion: str,
    descuento_porcentaje: object,
    permitir_prestamo: bool,
    amigo_nombre: str,
    fecha: Optional[datetime] = None,
) -> Venta:
    if tipo not in ("FACTURA", "NOTA_VENTA"):
        raise HTTPException(status_code=400, detail="El tipo de venta debe ser FACTURA o NOTA_VENTA")
    _validar_items_no_vacios(items)
    porcentaje = validar_descuento(descuento_porcentaje)
    demanda = _demanda_por_producto(items)

    productos = _productos_bloqueados(db, set(demanda))
    faltantes_ids = sorted(set(demanda) - set(productos))
    if faltantes_ids:
        raise HTTPException(
            status_code=404,
            detail=f"No existe el producto con id {faltantes_ids[0]}",
        )

    problemas_stock: list[str] = []
    for producto_id, requerido in demanda.items():
        producto = productos[producto_id]
        if not producto.activo:
            raise HTTPException(
                status_code=400,
                detail=f"El producto '{producto.nombre}' está inactivo y no se puede vender",
            )
        disponible = dec(producto.cantidad_disponible)
        if requerido > disponible and not permitir_prestamo:
            problemas_stock.append(
                f"'{producto.nombre}': disponible {disponible}, solicitado {requerido}"
            )
    if problemas_stock:
        raise HTTPException(
            status_code=409,
            detail=(
                "Stock insuficiente para completar la venta: "
                + "; ".join(problemas_stock)
                + ". Puede habilitar 'permitir_prestamo' para completar con mercadería prestada."
            ),
        )

    fecha_venta = _fecha_venta(fecha)
    venta = Venta(
        numero=None,
        tipo=tipo,
        cliente_nombre=(cliente_nombre or "").strip() or "Consumidor final",
        cliente_identificacion=(cliente_identificacion or "").strip(),
        cliente_telefono=(cliente_telefono or "").strip(),
        cliente_direccion=(cliente_direccion or "").strip(),
        fecha=fecha_venta,
        descuento_porcentaje=porcentaje,
        estado="EMITIDA",
        usuario_id=usuario_id,
    )
    db.add(venta)
    db.flush()

    total_subtotal = Decimal("0")
    total_descuento = Decimal("0")
    total_base = Decimal("0")
    total_iva = Decimal("0")

    for item in items:
        producto = productos[item.producto_id]
        cantidad_item = dec(item.cantidad)
        precio_unitario = dec(producto.precio_venta)
        subtotal_linea = redondear_monto(precio_unitario * cantidad_item)
        descuento_linea = redondear_monto(subtotal_linea * porcentaje / CIEN)
        base_linea = redondear_monto(subtotal_linea - descuento_linea)
        iva_linea = (
            redondear_monto(base_linea * dec(producto.iva_porcentaje) / CIEN)
            if tipo == "FACTURA"
            else Decimal("0.00")
        )
        total_linea = redondear_monto(base_linea + iva_linea)

        venta.items.append(
            VentaItem(
                producto_id=producto.id,
                nombre_producto=producto.nombre,
                cantidad=cantidad_item,
                precio_unitario=precio_unitario,
                iva_porcentaje=dec(producto.iva_porcentaje),
                subtotal=subtotal_linea,
                descuento=descuento_linea,
                base_imponible=base_linea,
                iva=iva_linea,
                total=total_linea,
            )
        )
        total_subtotal += subtotal_linea
        total_descuento += descuento_linea
        total_base += base_linea
        total_iva += iva_linea

    venta.subtotal = redondear_monto(total_subtotal)
    venta.descuento = redondear_monto(total_descuento)
    venta.base_imponible = redondear_monto(total_base)
    venta.iva = redondear_monto(total_iva)
    venta.total = redondear_monto(venta.base_imponible + venta.iva)

    db.flush()
    venta.numero = f"{'FAC' if tipo == 'FACTURA' else 'NV'}-{venta.id:06d}"

    # Descontar del inventario lo disponible y registrar lo prestado por faltante.
    amigo = (amigo_nombre or "").strip() or "Amigo ferretería"
    for producto_id, requerido in demanda.items():
        producto = productos[producto_id]
        disponible = dec(producto.cantidad_disponible)
        consumido = requerido if requerido <= disponible else disponible
        producto.cantidad_disponible = redondear_cantidad(disponible - consumido)
        faltante = redondear_cantidad(requerido - consumido)
        if faltante > 0:
            db.add(
                Prestamo(
                    producto_id=producto.id,
                    nombre_producto=producto.nombre,
                    cantidad=faltante,
                    cantidad_devuelta=Decimal("0"),
                    amigo_nombre=amigo,
                    fecha=fecha_venta.date(),
                    venta_id=venta.id,
                    observaciones="Mercadería prestada para completar la venta",
                )
            )

    db.flush()
    return venta


def emitir_factura_electronica(
    db: Session, venta: Venta, reenviar: bool = False
) -> Venta:
    if venta.tipo != "FACTURA":
        raise HTTPException(
            status_code=400,
            detail="Solo las facturas pueden emitirse electrónicamente; las notas de venta no llevan IVA",
        )
    if venta.factura_electronica_estado == "EMITIDA" and venta.clave_acceso and not reenviar:
        return venta

    # Emisión simulada dentro del mismo sistema. La estructura de los campos
    # permite sustituirla por la integración real con el SRI.
    venta.clave_acceso = "".join(str(secrets.randbelow(10)) for _ in range(49))
    venta.numero_autorizacion = "".join(str(secrets.randbelow(10)) for _ in range(10))
    venta.fecha_autorizacion = datetime.now(ZONA_LOCAL)
    venta.factura_electronica_estado = "EMITIDA"
    db.flush()
    return venta


# ---------------------------------------------------------------------------
# Proformas
# ---------------------------------------------------------------------------
def crear_proforma(
    db: Session,
    *,
    items: Sequence[object],
    usuario_id: int,
    cliente_nombre: str,
    cliente_identificacion: str,
    cliente_telefono: str,
    cliente_direccion: str,
    descuento_porcentaje: object,
    fecha_validez: date,
) -> Proforma:
    _validar_items_no_vacios(items)
    porcentaje = validar_descuento(descuento_porcentaje)
    demanda = _demanda_por_producto(items)
    productos = _productos_bloqueados(db, set(demanda))
    faltantes_ids = sorted(set(demanda) - set(productos))
    if faltantes_ids:
        raise HTTPException(
            status_code=404,
            detail=f"No existe el producto con id {faltantes_ids[0]}",
        )
    for producto in productos.values():
        if not producto.activo:
            raise HTTPException(
                status_code=400,
                detail=f"El producto '{producto.nombre}' está inactivo y no se puede proformar",
            )

    fecha_actual = datetime.now(ZONA_LOCAL)
    if fecha_validez < fecha_actual.date():
        raise HTTPException(
            status_code=400,
            detail="La fecha de validez de la proforma no puede ser anterior a hoy",
        )

    proforma = Proforma(
        numero=None,
        cliente_nombre=(cliente_nombre or "").strip() or "Consumidor final",
        cliente_identificacion=(cliente_identificacion or "").strip(),
        cliente_telefono=(cliente_telefono or "").strip(),
        cliente_direccion=(cliente_direccion or "").strip(),
        fecha=fecha_actual,
        fecha_validez=fecha_validez,
        descuento_porcentaje=porcentaje,
        estado="VIGENTE",
        usuario_id=usuario_id,
    )
    db.add(proforma)
    db.flush()

    total_subtotal = Decimal("0")
    total_descuento = Decimal("0")
    total_base = Decimal("0")
    total_iva = Decimal("0")

    # La proforma muestra precios del día y el IVA; no aparta ni descuenta stock.
    for item in items:
        producto = productos[item.producto_id]
        cantidad_item = dec(item.cantidad)
        precio_unitario = dec(producto.precio_venta)
        subtotal_linea = redondear_monto(precio_unitario * cantidad_item)
        descuento_linea = redondear_monto(subtotal_linea * porcentaje / CIEN)
        base_linea = redondear_monto(subtotal_linea - descuento_linea)
        iva_linea = redondear_monto(base_linea * dec(producto.iva_porcentaje) / CIEN)
        total_linea = redondear_monto(base_linea + iva_linea)

        proforma.items.append(
            ProformaItem(
                producto_id=producto.id,
                nombre_producto=producto.nombre,
                cantidad=cantidad_item,
                precio_unitario=precio_unitario,
                iva_porcentaje=dec(producto.iva_porcentaje),
                subtotal=subtotal_linea,
                descuento=descuento_linea,
                base_imponible=base_linea,
                iva=iva_linea,
                total=total_linea,
            )
        )
        total_subtotal += subtotal_linea
        total_descuento += descuento_linea
        total_base += base_linea
        total_iva += iva_linea

    proforma.subtotal = redondear_monto(total_subtotal)
    proforma.descuento = redondear_monto(total_descuento)
    proforma.base_imponible = redondear_monto(total_base)
    proforma.iva = redondear_monto(total_iva)
    proforma.total = redondear_monto(proforma.base_imponible + proforma.iva)

    db.flush()
    proforma.numero = f"PROF-{proforma.id:06d}"
    db.flush()
    return proforma


def convertir_proforma(
    db: Session,
    proforma: Proforma,
    *,
    tipo: str,
    descuento_porcentaje: Optional[int],
    permitir_prestamo: bool,
    amigo_nombre: str,
    usuario_id: int,
    cliente_nombre: Optional[str],
    cliente_identificacion: Optional[str],
    cliente_telefono: Optional[str],
    cliente_direccion: Optional[str],
) -> Venta:
    if proforma.estado == "CONVERTIDA":
        raise HTTPException(status_code=409, detail="La proforma ya fue convertida en venta")
    if proforma.fecha_validez < hoy_local():
        raise HTTPException(
            status_code=400,
            detail=f"La proforma venció el {proforma.fecha_validez.isoformat()} y no puede convertirse en venta",
        )

    porcentaje = (
        validar_descuento(descuento_porcentaje)
        if descuento_porcentaje is not None
        else dec(proforma.descuento_porcentaje)
    )

    # Los precios se toman del producto en el momento de la venta, no de la proforma.
    venta = crear_venta(
        db,
        tipo=tipo,
        items=proforma.items,
        usuario_id=usuario_id,
        cliente_nombre=cliente_nombre if cliente_nombre is not None else proforma.cliente_nombre,
        cliente_identificacion=(
            cliente_identificacion
            if cliente_identificacion is not None
            else proforma.cliente_identificacion
        ),
        cliente_telefono=(
            cliente_telefono if cliente_telefono is not None else proforma.cliente_telefono
        ),
        cliente_direccion=(
            cliente_direccion if cliente_direccion is not None else proforma.cliente_direccion
        ),
        descuento_porcentaje=porcentaje,
        permitir_prestamo=permitir_prestamo,
        amigo_nombre=amigo_nombre,
    )
    proforma.estado = "CONVERTIDA"
    proforma.venta_id = venta.id
    db.flush()
    return venta


# ---------------------------------------------------------------------------
# Compras
# ---------------------------------------------------------------------------
def _buscar_o_crear_proveedor(db: Session, nombre: str) -> Proveedor:
    nombre_limpio = nombre.strip()
    proveedor = db.scalar(
        select(Proveedor).where(func.lower(Proveedor.nombre) == nombre_limpio.lower())
    )
    if proveedor is None:
        proveedor = Proveedor(nombre=nombre_limpio)
        db.add(proveedor)
        db.flush()
    return proveedor


def _resolver_proveedor_compra(
    db: Session,
    tipo: str,
    proveedor_id: Optional[int],
    proveedor_nombre: Optional[str],
) -> tuple[Optional[Proveedor], str]:
    proveedor: Optional[Proveedor] = None
    if proveedor_id is not None:
        proveedor = db.get(Proveedor, proveedor_id)
        if proveedor is None:
            raise HTTPException(status_code=404, detail=f"No existe el proveedor con id {proveedor_id}")

    nombre = (proveedor_nombre or "").strip()

    if tipo == "PERSONAL":
        if nombre:
            return proveedor, nombre
        if proveedor is not None:
            return proveedor, proveedor.nombre
        raise HTTPException(
            status_code=400,
            detail="En una compra personal debe indicar a quién le compró (proveedor_nombre)",
        )

    if tipo != "PROVEEDOR":
        raise HTTPException(status_code=400, detail="El tipo de compra debe ser PROVEEDOR o PERSONAL")

    if proveedor is not None:
        return proveedor, proveedor.nombre
    if nombre:
        proveedor = _buscar_o_crear_proveedor(db, nombre)
        return proveedor, proveedor.nombre
    raise HTTPException(
        status_code=400,
        detail="Debe indicar el proveedor de la compra (proveedor_id o proveedor_nombre)",
    )


def crear_compra(
    db: Session,
    *,
    tipo: str,
    proveedor_id: Optional[int],
    proveedor_nombre: Optional[str],
    fecha_recepcion: date,
    items: Sequence[object],
    usuario_id: int,
) -> Compra:
    _validar_items_no_vacios(items)
    _demanda_por_producto(items)  # valida cantidades positivas

    proveedor, nombre_proveedor = _resolver_proveedor_compra(
        db, tipo, proveedor_id, proveedor_nombre
    )

    ids = {item.producto_id for item in items}
    productos = _productos_bloqueados(db, ids)
    faltantes_ids = sorted(ids - set(productos))
    if faltantes_ids:
        raise HTTPException(
            status_code=404,
            detail=f"No existe el producto con id {faltantes_ids[0]}",
        )

    compra = Compra(
        numero=None,
        tipo=tipo,
        proveedor_id=proveedor.id if proveedor else None,
        proveedor_nombre=nombre_proveedor,
        fecha_recepcion=fecha_recepcion,
        total=Decimal("0"),
        usuario_id=usuario_id,
    )
    db.add(compra)
    db.flush()

    total = Decimal("0")
    for item in items:
        producto = productos[item.producto_id]
        cantidad_item = redondear_cantidad(item.cantidad)
        precio_compra = redondear_monto(item.precio_compra)
        precio_venta_nuevo = (
            redondear_monto(item.precio_venta) if item.precio_venta is not None else None
        )
        subtotal_linea = redondear_monto(precio_compra * cantidad_item)

        compra.items.append(
            CompraItem(
                producto_id=producto.id,
                nombre_producto=producto.nombre,
                cantidad=cantidad_item,
                precio_compra=precio_compra,
                precio_venta_nuevo=precio_venta_nuevo,
                subtotal=subtotal_linea,
            )
        )

        producto.cantidad_disponible = redondear_cantidad(
            dec(producto.cantidad_disponible) + cantidad_item
        )
        producto.precio_compra = precio_compra
        if precio_venta_nuevo is not None:
            producto.precio_venta = precio_venta_nuevo
        total += subtotal_linea

    compra.total = redondear_monto(total)
    db.flush()
    compra.numero = f"COMP-{compra.id:06d}"
    db.flush()
    return compra


# ---------------------------------------------------------------------------
# Préstamos
# ---------------------------------------------------------------------------
def devolver_prestamo(db: Session, prestamo: Prestamo, cantidad_devuelta: object) -> Prestamo:
    cantidad_item = redondear_cantidad(cantidad_devuelta)
    if cantidad_item <= 0:
        raise HTTPException(status_code=400, detail="La cantidad a devolver debe ser mayor a cero")
    pendiente = dec(prestamo.cantidad_pendiente)
    if cantidad_item > pendiente:
        raise HTTPException(
            status_code=400,
            detail=(
                f"No puede devolver {cantidad_item}; solo quedan {pendiente} pendientes "
                f"del préstamo de '{prestamo.nombre_producto}'"
            ),
        )
    prestamo.cantidad_devuelta = redondear_cantidad(dec(prestamo.cantidad_devuelta) + cantidad_item)
    db.flush()
    return prestamo
