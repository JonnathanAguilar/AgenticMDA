"""Gestión de productos e inventario."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import obtener_usuario_actual
from ..models import Compra, CompraItem, Producto, Proveedor
from ..schemas import ProductoCreate, ProductoOut, ProductoUpdate, UltimaCompraOut

router = APIRouter(
    prefix="/productos",
    tags=["Productos"],
    dependencies=[Depends(obtener_usuario_actual)],
)


def _obtener_producto(db: Session, producto_id: int) -> Producto:
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status_code=404, detail=f"No existe el producto con id {producto_id}")
    return producto


@router.get("", response_model=list[ProductoOut], summary="Listar productos")
def listar_productos(
    q: Optional[str] = Query(default=None, description="Buscar por nombre"),
    solo_activos: bool = Query(default=True),
    bajo_stock: bool = Query(default=False, description="Solo productos en cantidad mínima o menos"),
    proveedor_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
) -> list[Producto]:
    consulta = select(Producto)
    if q:
        consulta = consulta.where(Producto.nombre.ilike(f"%{q.strip()}%"))
    if solo_activos:
        consulta = consulta.where(Producto.activo.is_(True))
    if bajo_stock:
        consulta = consulta.where(Producto.cantidad_disponible <= Producto.cantidad_minima)
    if proveedor_id is not None:
        consulta = consulta.where(Producto.proveedor_id == proveedor_id)
    return list(db.scalars(consulta.order_by(Producto.nombre)))


@router.post(
    "",
    response_model=ProductoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar producto",
)
def crear_producto(payload: ProductoCreate, db: Session = Depends(get_db)) -> Producto:
    if payload.proveedor_id is not None and db.get(Proveedor, payload.proveedor_id) is None:
        raise HTTPException(
            status_code=404, detail=f"No existe el proveedor con id {payload.proveedor_id}"
        )
    producto = Producto(
        nombre=payload.nombre.strip(),
        unidad=payload.unidad,
        precio_venta=payload.precio_venta,
        precio_compra=payload.precio_compra,
        cantidad_disponible=payload.cantidad_disponible,
        cantidad_minima=payload.cantidad_minima,
        iva_porcentaje=payload.iva_porcentaje,
        proveedor_id=payload.proveedor_id,
        activo=True,
    )
    db.add(producto)
    db.commit()
    db.refresh(producto)
    return producto


@router.get("/{producto_id}", response_model=ProductoOut, summary="Obtener producto")
def obtener_producto(producto_id: int, db: Session = Depends(get_db)) -> Producto:
    return _obtener_producto(db, producto_id)


@router.patch("/{producto_id}", response_model=ProductoOut, summary="Actualizar producto")
def actualizar_producto(
    producto_id: int, payload: ProductoUpdate, db: Session = Depends(get_db)
) -> Producto:
    producto = _obtener_producto(db, producto_id)
    datos = payload.model_dump(exclude_unset=True)
    campos_obligatorios = {
        "nombre",
        "unidad",
        "precio_venta",
        "precio_compra",
        "cantidad_disponible",
        "cantidad_minima",
        "iva_porcentaje",
        "activo",
    }
    for campo in campos_obligatorios & set(datos):
        if datos[campo] is None:
            raise HTTPException(
                status_code=422, detail=f"El campo '{campo}' no puede ser nulo"
            )
    if "proveedor_id" in datos and datos["proveedor_id"] is not None:
        if db.get(Proveedor, datos["proveedor_id"]) is None:
            raise HTTPException(
                status_code=404, detail=f"No existe el proveedor con id {datos['proveedor_id']}"
            )
    for campo, valor in datos.items():
        if isinstance(valor, str) and campo == "nombre":
            valor = valor.strip()
        setattr(producto, campo, valor)
    db.commit()
    db.refresh(producto)
    return producto


@router.delete(
    "/{producto_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Dar de baja un producto",
    description="El producto queda inactivo para conservar el historial de ventas y compras.",
)
def eliminar_producto(producto_id: int, db: Session = Depends(get_db)) -> Response:
    producto = _obtener_producto(db, producto_id)
    producto.activo = False
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{producto_id}/ultima-compra",
    response_model=UltimaCompraOut,
    summary="Última compra de un producto",
    description="Fecha, proveedor, cantidad y precio de la última vez que se compró el producto.",
)
def ultima_compra(producto_id: int, db: Session = Depends(get_db)) -> UltimaCompraOut:
    producto = _obtener_producto(db, producto_id)
    fila = db.execute(
        select(CompraItem, Compra)
        .join(Compra, CompraItem.compra_id == Compra.id)
        .where(CompraItem.producto_id == producto_id)
        .order_by(Compra.fecha_recepcion.desc(), Compra.id.desc())
        .limit(1)
    ).first()
    if fila is None:
        raise HTTPException(
            status_code=404,
            detail=f"El producto '{producto.nombre}' todavía no tiene compras registradas",
        )
    item, compra = fila
    return UltimaCompraOut(
        producto_id=producto.id,
        producto_nombre=producto.nombre,
        fecha_recepcion=compra.fecha_recepcion,
        proveedor=compra.proveedor_nombre,
        cantidad=float(item.cantidad),
        precio_compra=float(item.precio_compra),
        compra_id=compra.id,
        numero_compra=compra.numero or f"COMP-{compra.id:06d}",
    )
