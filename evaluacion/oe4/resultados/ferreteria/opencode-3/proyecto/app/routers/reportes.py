"""Informes diarios, mensuales, de stock bajo y de últimas compras."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import obtener_usuario_actual
from ..models import Compra, CompraItem, Gasto, Producto, Venta
from ..schemas import (
    GastoCategoriaOut,
    ProductoOut,
    ReporteDiarioOut,
    ReporteMensualOut,
    UltimaCompraOut,
)
from ..utils import ZONA_LOCAL, dec, hoy_local, monto as redondear_monto

router = APIRouter(
    prefix="/reportes",
    tags=["Informes"],
    dependencies=[Depends(obtener_usuario_actual)],
)


def _sumar(valores: list[Decimal]) -> Decimal:
    return redondear_monto(sum((dec(valor) for valor in valores), Decimal("0")))


@router.get(
    "/diario",
    response_model=ReporteDiarioOut,
    summary="Informe del día",
    description=(
        "Totales de ventas y compras del día, con el desglose individual de cada operación. "
        "También incluye los gastos registrados en la fecha."
    ),
)
def reporte_diario(
    fecha: Optional[date] = Query(default=None, description="Por defecto, hoy"),
    db: Session = Depends(get_db),
) -> ReporteDiarioOut:
    dia = fecha or hoy_local()
    inicio = datetime.combine(dia, time.min, tzinfo=ZONA_LOCAL)
    fin = inicio + timedelta(days=1)

    ventas = list(
        db.scalars(
            select(Venta)
            .where(Venta.fecha >= inicio, Venta.fecha < fin)
            .order_by(Venta.fecha, Venta.id)
        )
    )
    compras = list(
        db.scalars(
            select(Compra)
            .where(Compra.fecha_recepcion == dia)
            .order_by(Compra.fecha_recepcion, Compra.id)
        )
    )
    gastos = list(
        db.scalars(select(Gasto).where(Gasto.fecha == dia).order_by(Gasto.id))
    )

    return ReporteDiarioOut(
        fecha=dia,
        total_ventas=float(_sumar([venta.total for venta in ventas])),
        cantidad_ventas=len(ventas),
        total_compras=float(_sumar([compra.total for compra in compras])),
        cantidad_compras=len(compras),
        total_gastos=float(_sumar([gasto.monto for gasto in gastos])),
        cantidad_gastos=len(gastos),
        ventas=ventas,
        compras=compras,
        gastos=gastos,
    )


@router.get(
    "/mensual",
    response_model=ReporteMensualOut,
    summary="Informe mensual de ingresos, egresos y utilidad",
    description=(
        "Ingresos = total vendido en el mes. Egresos = solo los otros gastos del local, "
        "sin incluir compras de mercadería. Utilidad = ingresos - egresos."
    ),
)
def reporte_mensual(
    anio: Optional[int] = Query(default=None, ge=2000, le=2100),
    mes: Optional[int] = Query(default=None, ge=1, le=12),
    db: Session = Depends(get_db),
) -> ReporteMensualOut:
    hoy = hoy_local()
    anio_final = anio or hoy.year
    mes_final = mes or hoy.month

    inicio_mes = date(anio_final, mes_final, 1)
    fin_mes = (
        date(anio_final + 1, 1, 1)
        if mes_final == 12
        else date(anio_final, mes_final + 1, 1)
    )
    inicio_dt = datetime.combine(inicio_mes, time.min, tzinfo=ZONA_LOCAL)
    fin_dt = datetime.combine(fin_mes, time.min, tzinfo=ZONA_LOCAL)

    ventas = list(
        db.scalars(
            select(Venta).where(Venta.fecha >= inicio_dt, Venta.fecha < fin_dt)
        )
    )
    compras = list(
        db.scalars(
            select(Compra).where(
                Compra.fecha_recepcion >= inicio_mes, Compra.fecha_recepcion < fin_mes
            )
        )
    )
    gastos = list(
        db.scalars(
            select(Gasto).where(Gasto.fecha >= inicio_mes, Gasto.fecha < fin_mes)
        )
    )

    ingresos = _sumar([venta.total for venta in ventas])
    egresos = _sumar([gasto.monto for gasto in gastos])
    utilidad = redondear_monto(ingresos - egresos)
    total_facturas = _sumar([venta.total for venta in ventas if venta.tipo == "FACTURA"])
    total_notas = _sumar([venta.total for venta in ventas if venta.tipo == "NOTA_VENTA"])

    por_categoria: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for gasto in gastos:
        clave = gasto.categoria or "Sin categoría"
        por_categoria[clave] += dec(gasto.monto)
    detalle_categorias = [
        GastoCategoriaOut(categoria=categoria, total=float(redondear_monto(total)))
        for categoria, total in sorted(por_categoria.items())
    ]

    return ReporteMensualOut(
        anio=anio_final,
        mes=mes_final,
        ingresos=float(ingresos),
        egresos=float(egresos),
        utilidad=float(utilidad),
        total_compras_mercaderia=float(_sumar([compra.total for compra in compras])),
        cantidad_ventas=len(ventas),
        cantidad_compras=len(compras),
        cantidad_gastos=len(gastos),
        total_facturas=float(total_facturas),
        total_notas_venta=float(total_notas),
        gastos_por_categoria=detalle_categorias,
    )


@router.get(
    "/stock-bajo",
    response_model=list[ProductoOut],
    summary="Productos por agotarse",
    description=(
        "Devuelve los productos activos cuya cantidad disponible llegó a la cantidad mínima "
        "o está por debajo. El campo 'faltante' indica cuánto falta para la mínima."
    ),
)
def reporte_stock_bajo(db: Session = Depends(get_db)) -> list[Producto]:
    return list(
        db.scalars(
            select(Producto)
            .where(
                Producto.activo.is_(True),
                Producto.cantidad_disponible <= Producto.cantidad_minima,
            )
            .order_by(Producto.nombre)
        )
    )


@router.get(
    "/ultimas-compras",
    response_model=list[UltimaCompraOut],
    summary="Última compra de cada producto",
    description="Fecha, proveedor, cantidad y precio de la última compra de cada producto.",
)
def reporte_ultimas_compras(db: Session = Depends(get_db)) -> list[UltimaCompraOut]:
    productos = list(db.scalars(select(Producto).order_by(Producto.nombre)))
    resultado: list[UltimaCompraOut] = []
    for producto in productos:
        fila = db.execute(
            select(CompraItem, Compra)
            .join(Compra, CompraItem.compra_id == Compra.id)
            .where(CompraItem.producto_id == producto.id)
            .order_by(Compra.fecha_recepcion.desc(), Compra.id.desc())
            .limit(1)
        ).first()
        if fila is None:
            continue
        item, compra = fila
        resultado.append(
            UltimaCompraOut(
                producto_id=producto.id,
                producto_nombre=producto.nombre,
                fecha_recepcion=compra.fecha_recepcion,
                proveedor=compra.proveedor_nombre,
                cantidad=float(item.cantidad),
                precio_compra=float(item.precio_compra),
                compra_id=compra.id,
                numero_compra=compra.numero or f"COMP-{compra.id:06d}",
            )
        )
    return resultado
