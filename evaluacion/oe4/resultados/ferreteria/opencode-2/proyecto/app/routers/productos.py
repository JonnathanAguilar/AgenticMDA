"""Catálogo de productos e historial de última compra."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Compra, CompraItem, Producto
from ..schemas import (
    ProductoActualizarIn,
    ProductoIn,
    ProductoOut,
    UltimaCompraOut,
)
from ..security import obtener_usuario_actual
from ..utils import a_decimal, dinero

router = APIRouter(
    prefix="/productos",
    tags=["Productos"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.get("", response_model=list[ProductoOut], summary="Listar productos")
def listar_productos(
    buscar: str | None = None,
    bajo_stock: bool | None = Query(
        default=None, description="Si es true, solo productos en o bajo el mínimo."
    ),
    db: Session = Depends(get_db),
):
    consulta = select(Producto).order_by(Producto.nombre)
    if buscar:
        consulta = consulta.where(Producto.nombre.ilike(f"%{buscar.strip()}%"))
    if bajo_stock is True:
        consulta = consulta.where(Producto.stock <= Producto.stock_minimo)
    elif bajo_stock is False:
        consulta = consulta.where(Producto.stock > Producto.stock_minimo)
    return db.execute(consulta).scalars().all()


@router.post(
    "",
    response_model=ProductoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear producto",
    responses={409: {"description": "Ya existe un producto con ese nombre."}},
)
def crear_producto(datos: ProductoIn, db: Session = Depends(get_db)):
    existente = db.scalar(
        select(Producto).where(func.lower(Producto.nombre) == datos.nombre.lower())
    )
    if existente is not None:
        raise HTTPException(
            status_code=409, detail="Ya existe un producto con ese nombre."
        )

    producto = Producto(**datos.model_dump())
    db.add(producto)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Ya existe un producto con ese nombre."
        )
    db.refresh(producto)
    return producto


@router.get("/{producto_id}", response_model=ProductoOut, summary="Consultar producto")
def obtener_producto(producto_id: int, db: Session = Depends(get_db)):
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado.")
    return producto


@router.put(
    "/{producto_id}",
    response_model=ProductoOut,
    summary="Actualizar producto",
    description=(
        "Si cambia el precio de compra sin enviar precio_venta, se recalcula el "
        "precio de venta conservando el margen porcentual anterior."
    ),
    responses={409: {"description": "Ya existe un producto con ese nombre."}},
)
def actualizar_producto(
    producto_id: int, datos: ProductoActualizarIn, db: Session = Depends(get_db)
):
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado.")

    cambios = datos.model_dump(exclude_unset=True, exclude_none=True)

    nombre = cambios.get("nombre")
    if nombre is not None and nombre.lower() != producto.nombre.lower():
        existente = db.scalar(
            select(Producto).where(
                func.lower(Producto.nombre) == nombre.lower(),
                Producto.id != producto_id,
            )
        )
        if existente is not None:
            raise HTTPException(
                status_code=409, detail="Ya existe un producto con ese nombre."
            )

    if "precio_compra" in cambios and "precio_venta" not in cambios:
        anterior = a_decimal(producto.precio_compra)
        nuevo = a_decimal(cambios["precio_compra"])
        if anterior > 0 and nuevo != anterior:
            producto.precio_venta = dinero(
                a_decimal(producto.precio_venta) * nuevo / anterior
            )

    for campo, valor in cambios.items():
        setattr(producto, campo, valor)

    db.commit()
    db.refresh(producto)
    return producto


@router.get(
    "/{producto_id}/ultima-compra",
    response_model=UltimaCompraOut,
    summary="Última compra de un producto",
    description=(
        "Devuelve la fecha, el proveedor, la cantidad y el precio de compra de la "
        "última vez que se adquirió el producto."
    ),
    responses={404: {"description": "Producto no encontrado o sin compras."}},
)
def ultima_compra(producto_id: int, db: Session = Depends(get_db)):
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado.")

    fila = db.execute(
        select(CompraItem)
        .join(Compra, Compra.id == CompraItem.compra_id)
        .where(CompraItem.producto_id == producto_id)
        .order_by(Compra.fecha.desc(), Compra.id.desc(), CompraItem.id.desc())
        .limit(1)
    ).scalar_one_or_none()

    if fila is None:
        raise HTTPException(
            status_code=404,
            detail="El producto todavía no tiene compras registradas.",
        )

    return UltimaCompraOut(
        producto_id=producto.id,
        producto_nombre=producto.nombre,
        compra_id=fila.compra_id,
        fecha=fila.compra.fecha,
        proveedor=fila.compra.proveedor.nombre,
        cantidad=float(fila.cantidad),
        costo_unitario=float(fila.costo_unitario),
    )
