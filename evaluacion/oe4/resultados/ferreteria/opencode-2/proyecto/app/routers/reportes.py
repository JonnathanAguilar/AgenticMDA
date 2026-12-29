"""Informes de ventas, compras, utilidad y stock bajo."""

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import hoy_local
from ..database import get_db
from ..models import Compra, Gasto, Producto, Venta
from ..schemas import (
    CompraDiaOut,
    GastoDetalleOut,
    ReporteDiaOut,
    ReporteMesOut,
    StockBajoOut,
    VentaDiaOut,
)
from ..security import obtener_usuario_actual
from ..utils import a_decimal

router = APIRouter(
    prefix="/reportes",
    tags=["Reportes"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.get(
    "/dia",
    response_model=ReporteDiaOut,
    summary="Ventas y compras del día",
    description=(
        "Totales y desglose individual de cada venta y cada compra de la fecha "
        "indicada (por defecto, hoy)."
    ),
)
def reporte_dia(
    fecha: date | None = None, db: Session = Depends(get_db)
):
    dia = fecha or hoy_local()

    ventas = (
        db.execute(
            select(Venta)
            .where(Venta.fecha == dia)
            .order_by(Venta.creado_en, Venta.id)
        )
        .scalars()
        .all()
    )
    compras = (
        db.execute(
            select(Compra)
            .where(Compra.fecha == dia)
            .order_by(Compra.creado_en, Compra.id)
        )
        .scalars()
        .all()
    )

    ventas_total = sum(a_decimal(v.total) for v in ventas)
    compras_total = sum(a_decimal(c.total) for c in compras)

    return ReporteDiaOut(
        fecha=dia,
        ventas_cantidad=len(ventas),
        ventas_total=float(ventas_total),
        ventas=[
            VentaDiaOut(
                id=v.id,
                numero=v.numero or "",
                tipo_comprobante=v.tipo_comprobante,
                cliente_nombre=v.cliente_nombre,
                total=float(v.total),
                creado_en=v.creado_en,
            )
            for v in ventas
        ],
        compras_cantidad=len(compras),
        compras_total=float(compras_total),
        compras=[
            CompraDiaOut(
                id=c.id,
                proveedor=c.proveedor.nombre,
                fecha=c.fecha,
                total=float(c.total),
            )
            for c in compras
        ],
    )


@router.get(
    "/mes",
    response_model=ReporteMesOut,
    summary="Ingresos, egresos y utilidad del mes",
    description=(
        "Los ingresos son las ventas del mes. Los egresos son únicamente los otros "
        "gastos del local, sin incluir compras de mercadería. La utilidad es "
        "ingresos menos egresos."
    ),
)
def reporte_mes(
    anio: int | None = Query(default=None, ge=2000, le=2100),
    mes: int | None = Query(default=None, ge=1, le=12),
    db: Session = Depends(get_db),
):
    hoy = hoy_local()
    anio = anio or hoy.year
    mes = mes or hoy.month

    inicio = date(anio, mes, 1)
    fin = date(anio + 1, 1, 1) if mes == 12 else date(anio, mes + 1, 1)

    ingresos = a_decimal(
        db.scalar(
            select(func.coalesce(func.sum(Venta.total), 0)).where(
                Venta.fecha >= inicio, Venta.fecha < fin
            )
        )
        or 0
    )
    ventas_cantidad = (
        db.scalar(
            select(func.count())
            .select_from(Venta)
            .where(Venta.fecha >= inicio, Venta.fecha < fin)
        )
        or 0
    )

    compras_total = a_decimal(
        db.scalar(
            select(func.coalesce(func.sum(Compra.total), 0)).where(
                Compra.fecha >= inicio, Compra.fecha < fin
            )
        )
        or 0
    )
    compras_cantidad = (
        db.scalar(
            select(func.count())
            .select_from(Compra)
            .where(Compra.fecha >= inicio, Compra.fecha < fin)
        )
        or 0
    )

    gastos = (
        db.execute(
            select(Gasto)
            .where(Gasto.fecha >= inicio, Gasto.fecha < fin)
            .order_by(Gasto.fecha, Gasto.id)
        )
        .scalars()
        .all()
    )
    egresos = sum((a_decimal(g.monto) for g in gastos), a_decimal(0))
    utilidad = ingresos - egresos

    return ReporteMesOut(
        anio=anio,
        mes=mes,
        ingresos=float(ingresos),
        egresos=float(egresos),
        utilidad=float(utilidad),
        ventas_cantidad=ventas_cantidad,
        compras_cantidad=compras_cantidad,
        compras_total=float(compras_total),
        gastos_cantidad=len(gastos),
        gastos=[
            GastoDetalleOut(
                id=g.id, fecha=g.fecha, concepto=g.concepto, monto=float(g.monto)
            )
            for g in gastos
        ],
    )


@router.get(
    "/stock-bajo",
    response_model=list[StockBajoOut],
    summary="Productos por agotarse",
    description=(
        "Productos cuya cantidad disponible llegó a la cantidad mínima o está por "
        "debajo de ella."
    ),
)
def reporte_stock_bajo(db: Session = Depends(get_db)):
    productos = (
        db.execute(
            select(Producto)
            .where(Producto.stock <= Producto.stock_minimo)
            .order_by((Producto.stock - Producto.stock_minimo), Producto.nombre)
        )
        .scalars()
        .all()
    )

    resultado: list[StockBajoOut] = []
    for producto in productos:
        stock = a_decimal(producto.stock)
        minimo = a_decimal(producto.stock_minimo)
        faltante = minimo - stock
        if faltante < 0:
            faltante = a_decimal(0)
        resultado.append(
            StockBajoOut(
                producto_id=producto.id,
                nombre=producto.nombre,
                unidad=producto.unidad,
                stock=float(stock),
                stock_minimo=float(minimo),
                faltante=float(faltante),
            )
        )
    return resultado
