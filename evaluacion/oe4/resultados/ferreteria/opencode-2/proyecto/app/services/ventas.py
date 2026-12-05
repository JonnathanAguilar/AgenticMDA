"""Registro de ventas con control de inventario y préstamos."""

from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import hoy_local
from ..models import Prestamo, Producto, Usuario, Venta, VentaItem
from ..schemas import VentaIn
from ..utils import a_decimal, cantidad, dinero
from .facturacion import generar_comprobante

CIEN = Decimal("100")


def _formatear_cantidad(valor: Decimal) -> str:
    texto = f"{a_decimal(valor):.3f}".rstrip("0").rstrip(".")
    return texto or "0"


def obtener_productos_bloqueados(
    db: Session, producto_ids: list[int]
) -> dict[int, Producto]:
    if not producto_ids:
        return {}
    filas = (
        db.execute(
            select(Producto)
            .where(Producto.id.in_(producto_ids))
            .order_by(Producto.id)
            .with_for_update()
        )
        .scalars()
        .all()
    )
    return {producto.id: producto for producto in filas}


def registrar_venta(db: Session, datos: VentaIn, usuario: Usuario) -> Venta:
    if datos.descuento_porcentaje not in (0, 2, 3):
        raise HTTPException(
            status_code=400,
            detail="El descuento solo puede ser del 2 % o 3 % (o 0 si no hay descuento).",
        )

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

    productos = obtener_productos_bloqueados(db, sorted(cantidades))
    inexistentes = [pid for pid in cantidades if pid not in productos]
    if inexistentes:
        raise HTTPException(
            status_code=400,
            detail=(
                "No existen los productos con id: "
                + ", ".join(str(pid) for pid in inexistentes)
                + "."
            ),
        )

    faltantes: dict[int, Decimal] = {}
    for producto_id, solicitado in cantidades.items():
        disponible = a_decimal(productos[producto_id].stock)
        if solicitado > disponible:
            faltantes[producto_id] = solicitado - disponible

    amigo = (datos.amigo_nombre or "").strip()
    if faltantes:
        if not datos.permitir_prestamo:
            detalle = "; ".join(
                f"{productos[pid].nombre}: disponible "
                f"{_formatear_cantidad(productos[pid].stock)}, solicitado "
                f"{_formatear_cantidad(cantidades[pid])}"
                for pid in faltantes
            )
            raise HTTPException(
                status_code=409,
                detail=(
                    "No hay stock suficiente. " + detalle + ". Si el faltante se "
                    "cubre con productos prestados, envíe permitir_prestamo=true y "
                    "el nombre del amigo en amigo_nombre."
                ),
            )
        if not amigo:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Para completar la venta con productos prestados debe indicar "
                    "el nombre del amigo en amigo_nombre."
                ),
            )

    es_factura = datos.tipo_comprobante == "factura"
    descuento_pct = Decimal(datos.descuento_porcentaje)

    venta = Venta(
        numero=None,
        tipo_comprobante=datos.tipo_comprobante,
        cliente_nombre=datos.cliente.nombre,
        cliente_identificacion=datos.cliente.identificacion,
        cliente_telefono=datos.cliente.telefono,
        cliente_direccion=datos.cliente.direccion,
        fecha=hoy_local(),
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
        iva_linea = (
            dinero(base_linea * Decimal(producto.iva_porcentaje) / CIEN)
            if es_factura
            else Decimal("0.00")
        )
        total_linea = dinero(base_linea + iva_linea)

        venta.items.append(
            VentaItem(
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

    venta.subtotal = dinero(subtotal_total)
    venta.descuento_monto = dinero(descuento_total)
    venta.base_imponible = dinero(base_total)
    venta.iva_monto = dinero(iva_total)
    venta.total = dinero(total_total)

    db.add(venta)
    db.flush()

    venta.numero = (
        f"001-001-{venta.id:09d}"
        if es_factura
        else f"NV-001-{venta.id:09d}"
    )

    for producto_id, solicitado in cantidades.items():
        producto = productos[producto_id]
        disponible = a_decimal(producto.stock)
        if solicitado <= disponible:
            producto.stock = cantidad(disponible - solicitado)
        else:
            producto.stock = Decimal("0.000")
            db.add(
                Prestamo(
                    venta_id=venta.id,
                    producto_id=producto_id,
                    nombre_producto=producto.nombre,
                    cantidad=cantidad(solicitado - disponible),
                    amigo_nombre=amigo,
                    fecha=venta.fecha,
                    estado="pendiente",
                )
            )

    if es_factura:
        db.add(generar_comprobante(venta))

    db.commit()

    return db.execute(
        select(Venta)
        .options(
            selectinload(Venta.items),
            selectinload(Venta.prestamos),
            selectinload(Venta.comprobante),
        )
        .where(Venta.id == venta.id)
    ).scalar_one()
