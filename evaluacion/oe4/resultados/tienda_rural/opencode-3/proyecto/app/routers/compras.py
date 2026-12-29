"""Compras al por mayor: suben existencias y actualizan el precio de compra."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from ..database import get_db
from ..deps import usuario_actual
from ..models import (
    Compra,
    CompraItem,
    MovimientoInventario,
    Producto,
    Proveedor,
    Usuario,
    hoy_local,
)
from ..schemas import CompraIn, CompraOut
from ..util import cantidad as redondear_cantidad
from ..util import dinero

router = APIRouter(
    prefix="/compras",
    tags=["Compras"],
    dependencies=[Depends(usuario_actual)],
)


def _cargar(db: Session, compra_id: int) -> Compra:
    compra = db.scalar(
        select(Compra)
        .options(
            joinedload(Compra.proveedor),
            selectinload(Compra.items).joinedload(CompraItem.producto),
        )
        .where(Compra.id == compra_id)
    )
    if compra is None:
        raise HTTPException(status_code=404, detail="La compra no existe.")
    return compra


@router.get("", response_model=list[CompraOut], summary="Listar compras")
def listar_compras(
    proveedor_id: int | None = Query(default=None),
    desde: date | None = Query(default=None, description="Fecha inicial (inclusive)."),
    hasta: date | None = Query(default=None, description="Fecha final (inclusive)."),
    limite: int = Query(default=100, ge=1, le=500),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[CompraOut]:
    consulta = (
        select(Compra)
        .options(
            joinedload(Compra.proveedor),
            selectinload(Compra.items).joinedload(CompraItem.producto),
        )
        .order_by(Compra.fecha.desc(), Compra.id.desc())
    )
    if proveedor_id is not None:
        consulta = consulta.where(Compra.proveedor_id == proveedor_id)
    if desde is not None:
        consulta = consulta.where(Compra.fecha >= desde)
    if hasta is not None:
        consulta = consulta.where(Compra.fecha <= hasta)
    consulta = consulta.offset(desplazamiento).limit(limite)
    return [CompraOut.model_validate(c) for c in db.scalars(consulta).all()]


@router.post(
    "",
    response_model=CompraOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar una compra",
    description=(
        "Anota la fecha, el proveedor y los productos comprados con cantidad y precio unitario. "
        "La existencia sube con cada compra y el precio de compra del producto queda actualizado "
        "al de esta compra. También asocia el proveedor al producto."
    ),
)
def crear_compra(
    datos: CompraIn,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
) -> CompraOut:
    proveedor = db.get(Proveedor, datos.proveedor_id)
    if proveedor is None:
        raise HTTPException(status_code=404, detail="El proveedor no existe.")

    ids = [item.producto_id for item in datos.items]
    if len(ids) != len(set(ids)):
        raise HTTPException(
            status_code=400,
            detail="Un producto aparece repetido en la compra. Sume las cantidades en una sola línea.",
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

    compra = Compra(
        fecha=datos.fecha or hoy_local(),
        proveedor_id=proveedor.id,
        nota=datos.nota,
        creado_por_id=usuario.id,
        total=dinero(0),
    )
    db.add(compra)
    db.flush()

    total = dinero(0)
    for item in datos.items:
        producto = productos[item.producto_id]
        cantidad = redondear_cantidad(item.cantidad)
        precio = dinero(item.precio_unitario)
        subtotal = dinero(cantidad * precio)

        producto.cantidad = redondear_cantidad(producto.cantidad + cantidad)
        producto.precio_compra = precio
        if proveedor not in producto.proveedores:
            producto.proveedores.append(proveedor)

        compra.items.append(
            CompraItem(
                producto_id=producto.id,
                cantidad=cantidad,
                precio_unitario=precio,
                subtotal=subtotal,
            )
        )
        total += subtotal
        db.add(
            MovimientoInventario(
                producto_id=producto.id,
                tipo="compra",
                cantidad=cantidad,
                existencia_resultante=producto.cantidad,
                costo_unitario=precio,
                referencia_tipo="compra",
                referencia_id=compra.id,
                creado_por_id=usuario.id,
            )
        )

    compra.total = dinero(total)
    db.commit()
    return CompraOut.model_validate(_cargar(db, compra.id))


@router.get("/{compra_id}", response_model=CompraOut, summary="Ver una compra")
def ver_compra(compra_id: int, db: Session = Depends(get_db)) -> CompraOut:
    return CompraOut.model_validate(_cargar(db, compra_id))
