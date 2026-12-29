"""Endpoints del catálogo de productos."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import usuario_actual
from ..errors import ErrorNegocio
from ..models import Producto
from ..schemas import ProductoCreate, ProductoOut, ProductoUpdate

router = APIRouter(
    prefix="/productos",
    tags=["Productos"],
    dependencies=[Depends(usuario_actual)],
)


@router.post(
    "",
    response_model=ProductoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra un producto",
    description=(
        "El IVA debe ser 0 %, 5 % o 15 %. La unidad de medida puede ser "
        "unidad, litro, galón, metro, rollo, volquetada u otro. La cantidad "
        "mínima es individual y sirve para avisar cuándo el producto se está agotando."
    ),
)
def crear_producto(
    datos: ProductoCreate, db: Session = Depends(get_db)
) -> Producto:
    nombre = datos.nombre.strip()
    if not nombre:
        raise ErrorNegocio("El nombre del producto es obligatorio.", 422)
    producto = Producto(
        nombre=nombre,
        unidad_medida=datos.unidad_medida,
        precio_venta=datos.precio_venta,
        precio_compra=datos.precio_compra,
        cantidad_disponible=datos.cantidad_disponible,
        cantidad_minima=datos.cantidad_minima,
        iva_porcentaje=datos.iva_porcentaje,
        activo=True,
    )
    db.add(producto)
    db.commit()
    db.refresh(producto)
    return producto


@router.get(
    "",
    response_model=list[ProductoOut],
    summary="Lista y busca productos",
)
def listar_productos(
    q: Optional[str] = Query(default=None, description="Busca por nombre."),
    solo_bajo_minimo: bool = Query(
        default=False,
        description="Devuelve solo los productos cuya cantidad llegó al mínimo o está por debajo.",
    ),
    incluir_inactivos: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[Producto]:
    consulta = select(Producto)
    if not incluir_inactivos:
        consulta = consulta.where(Producto.activo.is_(True))
    if q and q.strip():
        consulta = consulta.where(Producto.nombre.ilike(f"%{q.strip()}%"))
    if solo_bajo_minimo:
        consulta = consulta.where(
            Producto.cantidad_disponible <= Producto.cantidad_minima
        )
    consulta = consulta.order_by(Producto.nombre)
    return list(db.scalars(consulta).all())


@router.get(
    "/{producto_id}",
    response_model=ProductoOut,
    summary="Consulta un producto",
)
def obtener_producto(
    producto_id: int, db: Session = Depends(get_db)
) -> Producto:
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise ErrorNegocio("No se encontró el producto.", 404)
    return producto


@router.patch(
    "/{producto_id}",
    response_model=ProductoOut,
    summary="Actualiza un producto",
    description=(
        "Permite corregir precios, mínimo, IVA y datos del producto. "
        "La cantidad disponible se modifica normalmente con compras, ventas y "
        "préstamos; este campo queda para ajustes de inventario."
    ),
)
def actualizar_producto(
    producto_id: int,
    datos: ProductoUpdate,
    db: Session = Depends(get_db),
) -> Producto:
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise ErrorNegocio("No se encontró el producto.", 404)

    cambios = datos.model_dump(exclude_unset=True)
    for campo, valor in cambios.items():
        if campo == "nombre" and valor is not None:
            valor = valor.strip()
            if not valor:
                raise ErrorNegocio(
                    "El nombre del producto no puede estar vacío.", 422
                )
        if valor is not None:
            setattr(producto, campo, valor)

    db.commit()
    db.refresh(producto)
    return producto


@router.delete(
    "/{producto_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Desactiva un producto",
    description=(
        "El producto no se borra para conservar el historial de ventas y "
        "compras; simplemente deja de estar activo."
    ),
)
def desactivar_producto(
    producto_id: int, db: Session = Depends(get_db)
) -> Response:
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise ErrorNegocio("No se encontró el producto.", 404)
    producto.activo = False
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
