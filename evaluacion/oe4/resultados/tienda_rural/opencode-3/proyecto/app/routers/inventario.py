"""Inventario inicial y bitácora de movimientos."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import usuario_actual
from ..models import MovimientoInventario, Producto, Usuario, hoy_local
from ..schemas import (
    InventarioInicialIn,
    InventarioInicialOut,
    MovimientoOut,
)
from ..util import cantidad as redondear_cantidad
from ..util import dinero

router = APIRouter(
    prefix="/inventario",
    tags=["Inventario"],
    dependencies=[Depends(usuario_actual)],
)


@router.post(
    "/inicial",
    response_model=InventarioInicialOut,
    summary="Registrar el inventario inicial",
    description=(
        "Para empezar el negocio: registra la existencia que ya se tiene de cada producto junto "
        "con el precio al que se compró. Suma la cantidad a la existencia y actualiza el precio "
        "de compra. Deja un movimiento por cada producto en la bitácora."
    ),
)
def inventario_inicial(
    datos: InventarioInicialIn,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
) -> InventarioInicialOut:
    ids = [item.producto_id for item in datos.items]
    if len(ids) != len(set(ids)):
        raise HTTPException(
            status_code=400,
            detail="Un producto aparece repetido. Envíe una sola línea por producto.",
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

    fecha = datos.fecha or hoy_local()
    movimientos: list[MovimientoInventario] = []
    for item in datos.items:
        producto = productos[item.producto_id]
        cantidad = redondear_cantidad(item.cantidad)
        if cantidad <= 0:
            raise HTTPException(
                status_code=400,
                detail=f"La cantidad de '{producto.nombre}' debe ser mayor que cero.",
            )
        precio = dinero(item.precio_compra)
        producto.cantidad = redondear_cantidad(producto.cantidad + cantidad)
        producto.precio_compra = precio
        movimiento = MovimientoInventario(
            producto_id=producto.id,
            tipo="inventario_inicial",
            cantidad=cantidad,
            existencia_resultante=producto.cantidad,
            costo_unitario=precio,
            motivo=f"Inventario inicial del {fecha.isoformat()}",
            creado_por_id=usuario.id,
        )
        db.add(movimiento)
        movimientos.append(movimiento)

    db.commit()
    for movimiento in movimientos:
        db.refresh(movimiento)
    return InventarioInicialOut(
        mensaje="Inventario inicial registrado correctamente.",
        movimientos=[MovimientoOut.model_validate(m) for m in movimientos],
    )


@router.get(
    "/movimientos",
    response_model=list[MovimientoOut],
    summary="Bitácora de movimientos de inventario",
    description=(
        "Consulta todos los movimientos: inventario inicial, compras, ventas, devoluciones, "
        "mermas y ajustes. La cantidad es positiva para entradas y negativa para salidas."
    ),
)
def listar_movimientos(
    producto_id: int | None = Query(default=None),
    tipo: str | None = Query(
        default=None,
        description="inventario_inicial, compra, venta, devolucion, merma o ajuste.",
    ),
    desde: datetime | None = Query(default=None),
    hasta: datetime | None = Query(default=None),
    limite: int = Query(default=200, ge=1, le=1000),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[MovimientoOut]:
    consulta = select(MovimientoInventario).order_by(
        MovimientoInventario.creado_en.desc(), MovimientoInventario.id.desc()
    )
    if producto_id is not None:
        consulta = consulta.where(MovimientoInventario.producto_id == producto_id)
    if tipo:
        consulta = consulta.where(MovimientoInventario.tipo == tipo)
    if desde is not None:
        consulta = consulta.where(MovimientoInventario.creado_en >= desde)
    if hasta is not None:
        consulta = consulta.where(MovimientoInventario.creado_en <= hasta)
    consulta = consulta.offset(desplazamiento).limit(limite)
    return [
        MovimientoOut.model_validate(m) for m in db.scalars(consulta).all()
    ]
