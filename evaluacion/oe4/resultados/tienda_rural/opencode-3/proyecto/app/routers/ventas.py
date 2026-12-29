"""Ventas de contado y devoluciones."""

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from ..database import get_db
from ..deps import usuario_actual
from ..models import (
    Devolucion,
    DevolucionItem,
    MovimientoInventario,
    Producto,
    Usuario,
    Venta,
    VentaItem,
    ahora_utc,
)
from ..schemas import DevolucionIn, DevolucionOut, VentaIn, VentaOut
from ..util import cantidad as redondear_cantidad
from ..util import dinero, rango_dia_local

router = APIRouter(
    prefix="/ventas",
    tags=["Ventas"],
    dependencies=[Depends(usuario_actual)],
)


def _opciones_venta():
    return (
        joinedload(Venta.creado_por),
        selectinload(Venta.items).joinedload(VentaItem.producto),
        selectinload(Venta.devoluciones).options(
            joinedload(Devolucion.venta),
            selectinload(Devolucion.items).joinedload(DevolucionItem.producto),
        ),
    )


def _cargar_venta(db: Session, venta_id: int) -> Venta:
    venta = db.scalar(
        select(Venta).options(*_opciones_venta()).where(Venta.id == venta_id)
    )
    if venta is None:
        raise HTTPException(status_code=404, detail="La venta no existe.")
    return venta


def _cargar_devolucion(db: Session, devolucion_id: int) -> Devolucion:
    devolucion = db.scalar(
        select(Devolucion)
        .options(
            joinedload(Devolucion.venta),
            selectinload(Devolucion.items).joinedload(DevolucionItem.producto),
        )
        .where(Devolucion.id == devolucion_id)
    )
    if devolucion is None:
        raise HTTPException(status_code=404, detail="La devolución no existe.")
    return devolucion


@router.get("", response_model=list[VentaOut], summary="Listar ventas")
def listar_ventas(
    desde: date | None = Query(default=None, description="Fecha inicial (inclusive)."),
    hasta: date | None = Query(default=None, description="Fecha final (inclusive)."),
    cliente: str | None = Query(default=None, description="Busca por nombre del cliente."),
    numero: int | None = Query(default=None, description="Número consecutivo de la venta."),
    limite: int = Query(default=100, ge=1, le=500),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[VentaOut]:
    consulta = select(Venta).options(*_opciones_venta())
    if desde is not None:
        inicio, _ = rango_dia_local(desde, desde)
        consulta = consulta.where(Venta.fecha >= inicio)
    if hasta is not None:
        _, fin = rango_dia_local(hasta, hasta)
        consulta = consulta.where(Venta.fecha < fin)
    if cliente:
        consulta = consulta.where(Venta.cliente.ilike(f"%{cliente.strip()}%"))
    if numero is not None:
        consulta = consulta.where(Venta.numero == numero)
    consulta = (
        consulta.order_by(Venta.fecha.desc(), Venta.numero.desc())
        .offset(desplazamiento)
        .limit(limite)
    )
    return [VentaOut.model_validate(v) for v in db.scalars(consulta).all()]


@router.post(
    "",
    response_model=VentaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar una venta",
    description=(
        "Registra los productos y cantidades. El sistema asigna el número consecutivo y la fecha, "
        "y calcula el total sumando los precios (el IVA ya viene incluido y no se muestra aparte). "
        "Solo se cobra en efectivo y no se aplican descuentos. Si no hay existencia suficiente, "
        "la venta se rechaza con un mensaje claro. Se guarda el costo de cada producto al momento "
        "de la venta para calcular la ganancia."
    ),
)
def crear_venta(
    datos: VentaIn,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
) -> VentaOut:
    ids = [item.producto_id for item in datos.items]
    if len(ids) != len(set(ids)):
        raise HTTPException(
            status_code=400,
            detail="Un producto aparece repetido en la venta. Sume las cantidades en una sola línea.",
        )

    productos = {
        p.id: p
        for p in db.scalars(
            select(Producto)
            .where(Producto.id.in_(ids))
            .order_by(Producto.id)
            .with_for_update()
        ).all()
    }
    faltantes = [i for i in ids if i not in productos]
    if faltantes:
        raise HTTPException(
            status_code=404, detail=f"No existe el producto con id {faltantes[0]}."
        )

    venta = Venta(
        cliente=datos.cliente,
        creado_por_id=usuario.id,
        total=dinero(0),
    )

    # Primero se valida todo; así no se consume un número de venta si la operación se rechaza.
    lineas: list[tuple[Producto, Decimal, Decimal, Decimal, Decimal]] = []
    total = dinero(0)
    for item in datos.items:
        producto = productos[item.producto_id]
        if not producto.activo:
            raise HTTPException(
                status_code=400,
                detail=f"El producto '{producto.nombre}' está inactivo y no se puede vender.",
            )
        cantidad = redondear_cantidad(item.cantidad)
        if cantidad <= 0:
            raise HTTPException(
                status_code=400,
                detail=f"La cantidad de '{producto.nombre}' debe ser mayor que cero.",
            )
        if producto.cantidad < cantidad:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"No hay existencia suficiente de '{producto.nombre}'. "
                    f"Disponible: {producto.cantidad} {producto.unidad_medida}; "
                    f"solicitado: {cantidad} {producto.unidad_medida}."
                ),
            )

        precio = dinero(producto.precio_venta)
        costo = dinero(producto.precio_compra)
        subtotal = dinero(cantidad * precio)
        lineas.append((producto, cantidad, precio, costo, subtotal))
        total += subtotal

    db.add(venta)
    db.flush()  # asigna el número consecutivo

    for producto, cantidad, precio, costo, subtotal in lineas:
        ganancia = dinero(subtotal - dinero(cantidad * costo))
        producto.cantidad = redondear_cantidad(producto.cantidad - cantidad)
        venta.items.append(
            VentaItem(
                producto_id=producto.id,
                cantidad=cantidad,
                precio_unitario=precio,
                costo_unitario=costo,
                subtotal=subtotal,
                ganancia=ganancia,
            )
        )
        db.add(
            MovimientoInventario(
                producto_id=producto.id,
                tipo="venta",
                cantidad=-cantidad,
                existencia_resultante=producto.cantidad,
                costo_unitario=costo,
                referencia_tipo="venta",
                referencia_id=venta.id,
                creado_por_id=usuario.id,
            )
        )

    venta.total = dinero(total)
    db.commit()
    return VentaOut.model_validate(_cargar_venta(db, venta.id))


@router.get("/{venta_id}", response_model=VentaOut, summary="Ver una venta")
def ver_venta(venta_id: int, db: Session = Depends(get_db)) -> VentaOut:
    return VentaOut.model_validate(_cargar_venta(db, venta_id))


@router.post(
    "/{venta_id}/devoluciones",
    response_model=DevolucionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar una devolución (total o parcial)",
    description=(
        "Anota el producto y la cantidad devuelta. El producto vuelve al inventario y se le "
        "regresa al cliente lo que pagó por él. La devolución se descuenta de la ganancia y de "
        "los productos vendidos en los informes. No se puede devolver más de lo que se vendió."
    ),
)
def crear_devolucion(
    venta_id: int,
    datos: DevolucionIn,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
) -> DevolucionOut:
    venta = db.scalar(select(Venta).where(Venta.id == venta_id).with_for_update())
    if venta is None:
        raise HTTPException(status_code=404, detail="La venta no existe.")

    items = db.scalars(
        select(VentaItem)
        .where(VentaItem.venta_id == venta_id)
        .order_by(VentaItem.id)
    ).all()
    if not items:
        raise HTTPException(status_code=400, detail="La venta no tiene líneas para devolver.")

    por_id = {i.id: i for i in items}
    por_producto = {i.producto_id: i for i in items}

    vistos: set[int] = set()
    lineas: list[tuple[VentaItem, Decimal]] = []
    for entrada in datos.items:
        if entrada.venta_item_id is not None:
            linea = por_id.get(entrada.venta_item_id)
            if linea is None:
                raise HTTPException(
                    status_code=400,
                    detail="La línea de venta indicada no pertenece a esta venta.",
                )
            if entrada.producto_id is not None and entrada.producto_id != linea.producto_id:
                raise HTTPException(
                    status_code=400,
                    detail="El producto indicado no corresponde a la línea de venta.",
                )
        else:
            linea = por_producto.get(entrada.producto_id)  # type: ignore[arg-type]
            if linea is None:
                raise HTTPException(
                    status_code=400,
                    detail="El producto indicado no forma parte de esta venta.",
                )
        if linea.id in vistos:
            raise HTTPException(
                status_code=400,
                detail="Un producto aparece repetido en la devolución. Sume las cantidades en una sola línea.",
            )
        vistos.add(linea.id)

        cantidad = redondear_cantidad(entrada.cantidad)
        if cantidad <= 0:
            raise HTTPException(
                status_code=400,
                detail=f"La cantidad devuelta de '{linea.producto.nombre}' debe ser mayor que cero.",
            )
        disponible = redondear_cantidad(linea.cantidad - linea.cantidad_devuelta)
        if cantidad > disponible:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"No se puede devolver esa cantidad de '{linea.producto.nombre}'. "
                    f"Pendiente por devolver: {disponible}."
                ),
            )
        lineas.append((linea, cantidad))

    devolucion = Devolucion(
        venta_id=venta.id,
        fecha=ahora_utc(),
        motivo=datos.motivo,
        creado_por_id=usuario.id,
        total=dinero(0),
    )
    db.add(devolucion)
    db.flush()

    total = dinero(0)
    for linea, entrada_cantidad in lineas:
        cantidad = redondear_cantidad(entrada_cantidad)
        producto = db.scalar(
            select(Producto)
            .where(Producto.id == linea.producto_id)
            .with_for_update()
        )
        if producto is None:  # pragma: no cover - la FK lo impide
            raise HTTPException(status_code=404, detail="El producto ya no existe.")

        importe = dinero(cantidad * linea.precio_unitario)
        costo = dinero(cantidad * linea.costo_unitario)
        ganancia = dinero(importe - costo)

        nueva_devuelta = redondear_cantidad(linea.cantidad_devuelta + cantidad)
        if nueva_devuelta == linea.cantidad:
            # Al devolver la última parte se reembolsa exactamente lo que falta por
            # devolver de la línea, evitando diferencias de centavos por redondeo.
            importe = dinero(linea.subtotal - linea.importe_devuelto)
            ganancia = dinero(linea.ganancia - linea.ganancia_devuelta)

        producto.cantidad = redondear_cantidad(producto.cantidad + cantidad)
        linea.cantidad_devuelta = nueva_devuelta
        linea.importe_devuelto = dinero(linea.importe_devuelto + importe)
        linea.ganancia_devuelta = dinero(linea.ganancia_devuelta + ganancia)
        total += importe

        devolucion.items.append(
            DevolucionItem(
                venta_item_id=linea.id,
                producto_id=producto.id,
                cantidad=cantidad,
                precio_unitario=linea.precio_unitario,
                costo_unitario=linea.costo_unitario,
                importe=importe,
                ganancia=ganancia,
            )
        )
        db.add(
            MovimientoInventario(
                producto_id=producto.id,
                tipo="devolucion",
                cantidad=cantidad,
                existencia_resultante=producto.cantidad,
                costo_unitario=linea.costo_unitario,
                referencia_tipo="devolucion",
                referencia_id=devolucion.id,
                motivo=datos.motivo,
                creado_por_id=usuario.id,
            )
        )

    devolucion.total = dinero(total)
    db.commit()
    return DevolucionOut.model_validate(_cargar_devolucion(db, devolucion.id))


@router.get(
    "/{venta_id}/devoluciones",
    response_model=list[DevolucionOut],
    summary="Listar las devoluciones de una venta",
)
def listar_devoluciones(
    venta_id: int, db: Session = Depends(get_db)
) -> list[DevolucionOut]:
    if db.get(Venta, venta_id) is None:
        raise HTTPException(status_code=404, detail="La venta no existe.")
    devoluciones = db.scalars(
        select(Devolucion)
        .options(
            joinedload(Devolucion.venta),
            selectinload(Devolucion.items).joinedload(DevolucionItem.producto),
        )
        .where(Devolucion.venta_id == venta_id)
        .order_by(Devolucion.fecha, Devolucion.id)
    ).all()
    return [DevolucionOut.model_validate(d) for d in devoluciones]
