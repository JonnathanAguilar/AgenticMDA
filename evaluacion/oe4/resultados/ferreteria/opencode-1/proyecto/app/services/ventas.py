"""Registro de ventas y movimientos de inventario asociados."""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..errors import ErrorNegocio
from ..models import Prestamo, Producto, Venta, VentaItem
from ..schemas import TipoDocumento
from ..utils import a_decimal, normalizar_fecha
from .calculos import ItemSolicitado, calcular_totales
from .comprobantes import asignar_numeracion


def cargar_venta(db: Session, venta_id: int) -> Venta:
    venta = db.scalars(select(Venta).where(Venta.id == venta_id)).one_or_none()
    if venta is None:
        raise ErrorNegocio("No se encontró la venta.", 404)
    return venta


def registrar_venta(
    db: Session,
    *,
    tipo_documento: TipoDocumento,
    cliente_nombre: str,
    cliente_identificacion: Optional[str],
    cliente_telefono: Optional[str],
    cliente_direccion: Optional[str],
    descuento_porcentaje: Decimal,
    items: list[ItemSolicitado],
    fecha=None,
    permitir_prestamo: bool = False,
    amigo_prestamo: Optional[str] = None,
    usuario_id: Optional[int] = None,
    commit: bool = True,
) -> Venta:
    """Registra una venta, descuenta inventario y genera el comprobante."""
    nombre_cliente = (cliente_nombre or "").strip()
    if not nombre_cliente:
        raise ErrorNegocio("El nombre del cliente es obligatorio.", 422)
    if not items:
        raise ErrorNegocio("La venta debe incluir al menos un producto.", 422)

    identificadores = [item.producto_id for item in items]
    if len(identificadores) != len(set(identificadores)):
        raise ErrorNegocio(
            "No se puede repetir el mismo producto en una venta.", 422
        )

    # Bloquea los productos para que dos ventas simultáneas no dejen el
    # inventario negativo.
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

    for item in items:
        producto = mapa_productos[item.producto_id]
        if not producto.activo:
            raise ErrorNegocio(
                f"El producto '{producto.nombre}' está inactivo y no se puede vender.",
                409,
            )

    faltantes: list[tuple[ItemSolicitado, Producto, Decimal]] = []
    for item in items:
        producto = mapa_productos[item.producto_id]
        disponible = a_decimal(producto.cantidad_disponible)
        requerido = a_decimal(item.cantidad)
        if requerido > disponible:
            faltantes.append((item, producto, requerido - disponible))

    if faltantes and not permitir_prestamo:
        detalle = "; ".join(
            f"{producto.nombre}: faltan {cantidad_normalizada(falta)}"
            for _, producto, falta in faltantes
        )
        raise ErrorNegocio(
            "No hay suficiente mercadería para esta venta. "
            f"{detalle}. Puede completar la venta con productos prestados "
            "indicando permitir_prestamo=true y el nombre del amigo.",
            409,
        )

    amigo = (amigo_prestamo or "").strip()
    if faltantes and not amigo:
        raise ErrorNegocio(
            "Para completar la venta con mercadería prestada debe indicar el nombre del amigo en amigo_prestamo.",
            422,
        )

    totales = calcular_totales(
        items=items,
        productos=mapa_productos,
        tipo_documento=tipo_documento,
        descuento_porcentaje=descuento_porcentaje,
    )

    venta = Venta(
        tipo_documento=tipo_documento,
        fecha=normalizar_fecha(fecha),
        cliente_nombre=nombre_cliente,
        cliente_identificacion=(cliente_identificacion or "").strip() or None,
        cliente_telefono=(cliente_telefono or "").strip() or None,
        cliente_direccion=(cliente_direccion or "").strip() or None,
        subtotal=totales.subtotal,
        descuento_porcentaje=a_decimal(descuento_porcentaje),
        descuento_monto=totales.descuento_monto,
        base_imponible=totales.base_imponible,
        iva_monto=totales.iva_monto,
        total=totales.total,
        creado_por_id=usuario_id,
    )
    db.add(venta)
    db.flush()

    for linea in totales.lineas:
        db.add(
            VentaItem(
                venta_id=venta.id,
                producto_id=linea.producto.id,
                cantidad=linea.cantidad,
                precio_unitario=linea.precio_unitario,
                iva_porcentaje=linea.iva_porcentaje,
                subtotal=linea.subtotal,
                descuento_monto=linea.descuento_monto,
                base_imponible=linea.base_imponible,
                iva_monto=linea.iva_monto,
                total=linea.total,
            )
        )

    asignar_numeracion(venta)

    # Descuenta el inventario. Si falta mercadería y el negocio autorizó el
    # préstamo, el faltante se registra como préstamo recibido del amigo.
    faltantes_por_producto = {
        producto.id: falta for _, producto, falta in faltantes
    }
    for linea in totales.lineas:
        producto = linea.producto
        disponible = a_decimal(producto.cantidad_disponible)
        falta = faltantes_por_producto.get(producto.id)
        if falta is not None and falta > 0:
            producto.cantidad_disponible = Decimal("0.000")
            db.add(
                Prestamo(
                    producto_id=producto.id,
                    cantidad=falta,
                    cantidad_devuelta=Decimal("0.000"),
                    amigo=amigo,
                    fecha=venta.fecha.date(),
                    estado="pendiente",
                    notas=f"Préstamo para completar la venta {venta.numero_comprobante or venta.id}.",
                    venta_id=venta.id,
                    creado_por_id=usuario_id,
                )
            )
        else:
            producto.cantidad_disponible = disponible - linea.cantidad

    if commit:
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ErrorNegocio(
                "No se pudo registrar la venta por un conflicto con los datos. "
                "Verifica los productos e inténtalo nuevamente.",
                409,
            ) from exc
        return cargar_venta(db, venta.id)

    return venta


def cantidad_normalizada(valor: Decimal) -> str:
    texto = f"{a_decimal(valor):.3f}".rstrip("0").rstrip(".")
    return texto or "0"
