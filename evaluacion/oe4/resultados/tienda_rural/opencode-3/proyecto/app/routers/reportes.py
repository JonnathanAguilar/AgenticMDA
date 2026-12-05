"""Informes de ganancia, productos vendidos y productos por agotarse."""

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..config import ZONA_HORARIA
from ..database import get_db
from ..deps import usuario_actual
from ..models import (
    Devolucion,
    DevolucionItem,
    Producto,
    Venta,
    VentaItem,
)
from ..schemas import ProductoOut, ReporteMensualOut, ReporteProductoOut
from ..util import cantidad as redondear_cantidad
from ..util import dinero, rango_mes

router = APIRouter(
    prefix="/reportes",
    tags=["Reportes"],
    dependencies=[Depends(usuario_actual)],
)


@router.get(
    "/mensual",
    response_model=ReporteMensualOut,
    summary="Informe mensual de ganancia y productos vendidos",
    description=(
        "Devuelve la ganancia total del mes y la cantidad vendida por producto. La ganancia de "
        "cada venta usa el precio de compra que tenía el producto al momento de venderlo. Las "
        "devoluciones registradas en el mes se restan de la ganancia y de los productos vendidos. "
        "El mes se calcula en la zona horaria del negocio."
    ),
)
def reporte_mensual(
    anio: int | None = Query(
        default=None, ge=2000, le=2100, description="Si se omite, se usa el año actual."
    ),
    mes: int | None = Query(
        default=None, ge=1, le=12, description="Si se omite, se usa el mes actual."
    ),
    db: Session = Depends(get_db),
) -> ReporteMensualOut:
    if anio is None or mes is None:
        hoy = datetime.now(ZONA_HORARIA)
        anio = anio or hoy.year
        mes = mes or hoy.month
    desde, hasta = rango_mes(anio, mes)

    numero_ventas, total_ventas = db.execute(
        select(
            func.count(Venta.id),
            func.coalesce(func.sum(Venta.total), Decimal("0")),
        ).where(Venta.fecha >= desde, Venta.fecha < hasta)
    ).one()

    numero_devoluciones, total_devoluciones = db.execute(
        select(
            func.count(Devolucion.id),
            func.coalesce(func.sum(Devolucion.total), Decimal("0")),
        ).where(Devolucion.fecha >= desde, Devolucion.fecha < hasta)
    ).one()

    ventas_por_producto = db.execute(
        select(
            VentaItem.producto_id,
            func.sum(VentaItem.cantidad),
            func.sum(VentaItem.ganancia),
        )
        .join(Venta, Venta.id == VentaItem.venta_id)
        .where(Venta.fecha >= desde, Venta.fecha < hasta)
        .group_by(VentaItem.producto_id)
    ).all()

    devoluciones_por_producto = db.execute(
        select(
            DevolucionItem.producto_id,
            func.sum(DevolucionItem.cantidad),
            func.sum(DevolucionItem.ganancia),
        )
        .join(Devolucion, Devolucion.id == DevolucionItem.devolucion_id)
        .where(Devolucion.fecha >= desde, Devolucion.fecha < hasta)
        .group_by(DevolucionItem.producto_id)
    ).all()

    acumulado: dict[int, dict[str, Decimal]] = {}

    def _fila(producto_id: int) -> dict[str, Decimal]:
        return acumulado.setdefault(
            producto_id,
            {
                "cantidad": Decimal("0"),
                "ganancia": Decimal("0"),
            },
        )

    for producto_id, cantidad, ganancia in ventas_por_producto:
        fila = _fila(producto_id)
        fila["cantidad"] += cantidad or Decimal("0")
        fila["ganancia"] += ganancia or Decimal("0")

    for producto_id, cantidad, ganancia in devoluciones_por_producto:
        fila = _fila(producto_id)
        fila["cantidad"] -= cantidad or Decimal("0")
        fila["ganancia"] -= ganancia or Decimal("0")

    productos: list[ReporteProductoOut] = []
    if acumulado:
        catalogo = {
            p.id: p
            for p in db.scalars(
                select(Producto).where(Producto.id.in_(acumulado.keys()))
            ).all()
        }
        for producto_id in sorted(
            acumulado, key=lambda pid: (catalogo[pid].nombre if pid in catalogo else "", pid)
        ):
            producto = catalogo.get(producto_id)
            productos.append(
                ReporteProductoOut(
                    producto_id=producto_id,
                    nombre=producto.nombre if producto else "(producto eliminado)",
                    unidad_medida=producto.unidad_medida if producto else "unidad",
                    cantidad_vendida=float(
                        redondear_cantidad(acumulado[producto_id]["cantidad"])
                    ),
                    ganancia=float(dinero(acumulado[producto_id]["ganancia"])),
                )
            )

    total_ventas_d = dinero(total_ventas or 0)
    total_devoluciones_d = dinero(total_devoluciones or 0)
    ganancia_total = dinero(
        sum((fila["ganancia"] for fila in acumulado.values()), Decimal("0"))
    )
    productos_vendidos = redondear_cantidad(
        sum((fila["cantidad"] for fila in acumulado.values()), Decimal("0"))
    )

    return ReporteMensualOut(
        anio=anio,
        mes=mes,
        desde=desde,
        hasta=hasta,
        numero_ventas=int(numero_ventas or 0),
        numero_devoluciones=int(numero_devoluciones or 0),
        total_ventas=float(total_ventas_d),
        total_devoluciones=float(total_devoluciones_d),
        ventas_netas=float(dinero(total_ventas_d - total_devoluciones_d)),
        productos_vendidos_total=float(productos_vendidos),
        ganancia_total=float(ganancia_total),
        productos=productos,
    )


@router.get(
    "/agotandose",
    response_model=list[ProductoOut],
    summary="Productos por agotarse",
    description=(
        "Lista los productos activos que tienen 3 o menos unidades en existencia (regla del "
        "negocio). Incluye los que ya están en cero."
    ),
)
def productos_agotandose(
    limite: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[ProductoOut]:
    productos = db.scalars(
        select(Producto)
        .options(selectinload(Producto.proveedores))
        .where(Producto.activo.is_(True), Producto.cantidad <= 3)
        .order_by(Producto.cantidad, Producto.nombre)
        .limit(limite)
    ).all()
    return [ProductoOut.model_validate(p) for p in productos]
