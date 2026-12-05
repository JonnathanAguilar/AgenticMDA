"""Informes del negocio."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import usuario_actual
from ..errors import ErrorNegocio
from ..models import Compra, CompraItem, Gasto, Producto, Proveedor, Venta
from ..schemas import (
    CompraOut,
    GastoOut,
    ProductoOut,
    ReporteAgotadosOut,
    ReporteDiaOut,
    ReporteMesOut,
    UltimaCompraOut,
    VentaOut,
    VentaResumenOut,
)
from ..utils import (
    a_decimal,
    dinero,
    fin_dia,
    hoy_local,
    inicio_dia,
    rango_mes,
)

router = APIRouter(
    prefix="/reportes",
    tags=["Informes"],
    dependencies=[Depends(usuario_actual)],
)


def _suma(valor) -> Decimal:
    return dinero(a_decimal(valor or 0))


@router.get(
    "/dia",
    response_model=ReporteDiaOut,
    summary="Total de ventas y compras del día, con su desglose",
)
def reporte_dia(
    fecha: Optional[date] = Query(
        default=None, description="Día del informe; por defecto hoy."
    ),
    db: Session = Depends(get_db),
) -> ReporteDiaOut:
    dia = fecha or hoy_local()
    inicio = inicio_dia(dia)
    fin = fin_dia(dia)

    ventas = list(
        db.scalars(
            select(Venta)
            .where(Venta.fecha >= inicio, Venta.fecha < fin)
            .order_by(Venta.fecha, Venta.id)
        ).all()
    )
    compras = list(
        db.scalars(
            select(Compra)
            .where(Compra.fecha == dia)
            .order_by(Compra.fecha, Compra.id)
        ).all()
    )

    return ReporteDiaOut(
        fecha=dia,
        cantidad_ventas=len(ventas),
        total_ventas=float(
            _suma(sum((venta.total for venta in ventas), Decimal("0")))
        ),
        cantidad_compras=len(compras),
        total_compras=float(
            _suma(sum((compra.total for compra in compras), Decimal("0")))
        ),
        ventas=[VentaOut.model_validate(venta) for venta in ventas],
        compras=[CompraOut.model_validate(compra) for compra in compras],
    )


@router.get(
    "/mes",
    response_model=ReporteMesOut,
    summary="Ingresos, egresos y utilidad del mes",
    description=(
        "Los ingresos son el total de las ventas del mes. Los egresos incluyen "
        "solo los gastos del local, no las compras de mercadería. La utilidad "
        "es la diferencia entre ingresos y egresos."
    ),
)
def reporte_mes(
    anio: Optional[int] = Query(default=None, ge=2000, le=2100),
    mes: Optional[int] = Query(default=None, ge=1, le=12),
    db: Session = Depends(get_db),
) -> ReporteMesOut:
    hoy = hoy_local()
    anio_final = anio or hoy.year
    mes_final = mes or hoy.month
    primer_dia, dia_siguiente = rango_mes(anio_final, mes_final)
    inicio = inicio_dia(primer_dia)
    fin = inicio_dia(dia_siguiente)

    ventas = list(
        db.scalars(
            select(Venta)
            .where(Venta.fecha >= inicio, Venta.fecha < fin)
            .order_by(Venta.fecha, Venta.id)
        ).all()
    )
    gastos = list(
        db.scalars(
            select(Gasto)
            .where(Gasto.fecha >= primer_dia, Gasto.fecha < dia_siguiente)
            .order_by(Gasto.fecha, Gasto.id)
        ).all()
    )

    total_ventas = _suma(
        sum((venta.total for venta in ventas), Decimal("0"))
    )
    total_gastos = _suma(sum((gasto.monto for gasto in gastos), Decimal("0")))
    total_compras = _suma(
        db.scalar(
            select(func.coalesce(func.sum(Compra.total), 0)).where(
                Compra.fecha >= primer_dia, Compra.fecha < dia_siguiente
            )
        )
    )
    utilidad = dinero(total_ventas - total_gastos)

    return ReporteMesOut(
        anio=anio_final,
        mes=mes_final,
        ingresos=float(total_ventas),
        egresos=float(total_gastos),
        utilidad=float(utilidad),
        cantidad_ventas=len(ventas),
        cantidad_gastos=len(gastos),
        compras_mercaderia=float(total_compras),
        ventas=[VentaResumenOut.model_validate(venta) for venta in ventas],
        gastos=[GastoOut.model_validate(gasto) for gasto in gastos],
    )


@router.get(
    "/agotados",
    response_model=ReporteAgotadosOut,
    summary="Productos que llegaron a su cantidad mínima o están por debajo",
    description=(
        "Aviso diario de productos por agotarse: se incluye el producto cuando "
        "la cantidad disponible llega a la cantidad mínima y empieza a bajar."
    ),
)
def reporte_agotados(
    db: Session = Depends(get_db),
) -> ReporteAgotadosOut:
    productos = list(
        db.scalars(
            select(Producto)
            .where(
                Producto.activo.is_(True),
                Producto.cantidad_disponible <= Producto.cantidad_minima,
            )
            .order_by(Producto.nombre)
        ).all()
    )
    return ReporteAgotadosOut(
        fecha=hoy_local(),
        cantidad=len(productos),
        productos=[ProductoOut.model_validate(producto) for producto in productos],
    )


@router.get(
    "/ultima-compra/{producto_id}",
    response_model=UltimaCompraOut,
    summary="Última compra registrada de un producto",
    description=(
        "Muestra la fecha de la última compra, el proveedor, la cantidad "
        "adquirida y el precio de compra."
    ),
    responses={404: {"description": "Producto sin compras registradas."}},
)
def ultima_compra(
    producto_id: int, db: Session = Depends(get_db)
) -> UltimaCompraOut:
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise ErrorNegocio("No se encontró el producto.", 404)

    fila = db.execute(
        select(CompraItem, Compra, Proveedor)
        .join(Compra, CompraItem.compra_id == Compra.id)
        .outerjoin(Proveedor, Compra.proveedor_id == Proveedor.id)
        .where(CompraItem.producto_id == producto_id)
        .order_by(Compra.fecha.desc(), Compra.id.desc())
        .limit(1)
    ).first()

    if fila is None:
        raise ErrorNegocio(
            f"Aún no se registran compras del producto '{producto.nombre}'.", 404
        )

    item, compra, proveedor = fila
    return UltimaCompraOut(
        producto_id=producto.id,
        producto_nombre=producto.nombre,
        fecha=compra.fecha,
        proveedor_nombre=proveedor.nombre if proveedor else None,
        cantidad=float(item.cantidad),
        precio_compra_unitario=float(item.precio_compra_unitario),
        compra_id=compra.id,
    )


@router.get(
    "/ultimas-compras",
    response_model=list[UltimaCompraOut],
    summary="Última compra de todos los productos",
)
def ultimas_compras(
    db: Session = Depends(get_db),
) -> list[UltimaCompraOut]:
    filas = db.execute(
        select(CompraItem, Compra, Proveedor)
        .join(Compra, CompraItem.compra_id == Compra.id)
        .outerjoin(Proveedor, Compra.proveedor_id == Proveedor.id)
        .order_by(Compra.fecha.desc(), Compra.id.desc(), CompraItem.id.desc())
    ).all()

    vistas: set[int] = set()
    resultado: list[UltimaCompraOut] = []
    for item, compra, proveedor in filas:
        if item.producto_id in vistas:
            continue
        vistas.add(item.producto_id)
        resultado.append(
            UltimaCompraOut(
                producto_id=item.producto_id,
                producto_nombre=item.producto_nombre,
                fecha=compra.fecha,
                proveedor_nombre=proveedor.nombre if proveedor else None,
                cantidad=float(item.cantidad),
                precio_compra_unitario=float(item.precio_compra_unitario),
                compra_id=compra.id,
            )
        )
    return resultado
