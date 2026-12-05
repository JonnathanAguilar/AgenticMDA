"""Catálogo de productos e inventario disponible."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..deps import usuario_actual
from ..models import MovimientoInventario, Producto, Proveedor
from ..schemas import (
    AjusteCantidadIn,
    Categoria,
    ProductoIn,
    ProductoOut,
    ProductoUpdate,
    UnidadMedida,
)
from ..util import cantidad as redondear_cantidad
from ..util import dinero

router = APIRouter(
    prefix="/productos",
    tags=["Productos"],
    dependencies=[Depends(usuario_actual)],
)


def _cargar(db: Session, producto_id: int) -> Producto:
    producto = db.scalar(
        select(Producto)
        .options(selectinload(Producto.proveedores))
        .where(Producto.id == producto_id)
    )
    if producto is None:
        raise HTTPException(status_code=404, detail="El producto no existe.")
    return producto


def _proveedores(db: Session, ids: set[int]) -> list[Proveedor]:
    if not ids:
        return []
    encontrados = db.scalars(select(Proveedor).where(Proveedor.id.in_(ids))).all()
    faltantes = ids - {p.id for p in encontrados}
    if faltantes:
        raise HTTPException(
            status_code=404,
            detail=f"No existe el proveedor con id {sorted(faltantes)[0]}.",
        )
    return list(encontrados)


@router.get("", response_model=list[ProductoOut], summary="Listar productos")
def listar_productos(
    buscar: str | None = Query(default=None, description="Busca por nombre, talla o color."),
    categoria: Categoria | None = Query(default=None),
    unidad_medida: UnidadMedida | None = Query(default=None),
    agotandose: bool = Query(
        default=False,
        description="Solo productos con existencia de 3 o menos (productos por agotarse).",
    ),
    activo: bool | None = Query(default=None),
    limite: int = Query(default=100, ge=1, le=500),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[ProductoOut]:
    consulta = select(Producto).options(selectinload(Producto.proveedores))
    if buscar:
        patron = f"%{buscar.strip()}%"
        consulta = consulta.where(
            or_(
                Producto.nombre.ilike(patron),
                Producto.talla.ilike(patron),
                Producto.color.ilike(patron),
            )
        )
    if categoria is not None:
        consulta = consulta.where(Producto.categoria == categoria.value)
    if unidad_medida is not None:
        consulta = consulta.where(Producto.unidad_medida == unidad_medida.value)
    if agotandose:
        consulta = consulta.where(Producto.cantidad <= 3)
    if activo is not None:
        consulta = consulta.where(Producto.activo.is_(activo))
    consulta = (
        consulta.order_by(Producto.nombre, Producto.id)
        .offset(desplazamiento)
        .limit(limite)
    )
    return [ProductoOut.model_validate(p) for p in db.scalars(consulta).all()]


@router.post(
    "",
    response_model=ProductoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un producto",
    description=(
        "Registra el producto con su existencia inicial y el precio al que se compró. "
        "Para ropa, cada combinación de prenda, talla y color debe registrarse como un producto "
        "distinto. Las cantidades aceptan hasta 3 decimales (0.5 = media libra)."
    ),
)
def crear_producto(datos: ProductoIn, db: Session = Depends(get_db)) -> ProductoOut:
    ids_proveedores = set(datos.proveedor_ids)
    if datos.proveedor_id is not None:
        ids_proveedores.add(datos.proveedor_id)
    proveedores = _proveedores(db, ids_proveedores)

    existencia = redondear_cantidad(datos.cantidad)
    producto = Producto(
        nombre=datos.nombre,
        categoria=datos.categoria.value,
        talla=datos.talla,
        color=datos.color,
        fecha_vencimiento=datos.fecha_vencimiento,
        precio_venta=dinero(datos.precio_venta),
        precio_compra=dinero(datos.precio_compra),
        cantidad=existencia,
        unidad_medida=datos.unidad_medida.value,
        activo=datos.activo,
        proveedores=proveedores,
    )
    db.add(producto)
    db.flush()

    if existencia > 0:
        db.add(
            MovimientoInventario(
                producto_id=producto.id,
                tipo="inventario_inicial",
                cantidad=existencia,
                existencia_resultante=existencia,
                costo_unitario=producto.precio_compra,
                motivo="Existencia inicial al registrar el producto",
            )
        )

    db.commit()
    return ProductoOut.model_validate(_cargar(db, producto.id))


@router.get("/{producto_id}", response_model=ProductoOut, summary="Ver un producto")
def ver_producto(producto_id: int, db: Session = Depends(get_db)) -> ProductoOut:
    return ProductoOut.model_validate(_cargar(db, producto_id))


@router.patch(
    "/{producto_id}",
    response_model=ProductoOut,
    summary="Actualizar un producto",
    description=(
        "Permite corregir datos, precios y proveedores. Si se envía `cantidad`, se interpreta "
        "como la existencia final deseada y se registra un ajuste en la bitácora."
    ),
)
def actualizar_producto(
    producto_id: int,
    datos: ProductoUpdate,
    db: Session = Depends(get_db),
) -> ProductoOut:
    producto = db.scalar(
        select(Producto).where(Producto.id == producto_id).with_for_update()
    )
    if producto is None:
        raise HTTPException(status_code=404, detail="El producto no existe.")

    cambios = datos.model_dump(exclude_unset=True)

    ids_union: set[int] | None = None
    if "proveedor_ids" in cambios and cambios["proveedor_ids"] is not None:
        ids_union = set(cambios["proveedor_ids"])
    if cambios.get("proveedor_id") is not None:
        ids_union = (ids_union or set()) | {cambios["proveedor_id"]}
    if ids_union is not None:
        producto.proveedores = _proveedores(db, ids_union)

    if "nombre" in cambios and cambios["nombre"] is not None:
        producto.nombre = cambios["nombre"]
    if "categoria" in cambios and cambios["categoria"] is not None:
        producto.categoria = (
            cambios["categoria"].value
            if isinstance(cambios["categoria"], Categoria)
            else str(cambios["categoria"])
        )
    if "talla" in cambios:
        producto.talla = cambios["talla"]
    if "color" in cambios:
        producto.color = cambios["color"]
    if "fecha_vencimiento" in cambios:
        producto.fecha_vencimiento = cambios["fecha_vencimiento"]
    if "precio_venta" in cambios and cambios["precio_venta"] is not None:
        producto.precio_venta = dinero(cambios["precio_venta"])
    if "precio_compra" in cambios and cambios["precio_compra"] is not None:
        producto.precio_compra = dinero(cambios["precio_compra"])
    if "unidad_medida" in cambios and cambios["unidad_medida"] is not None:
        producto.unidad_medida = (
            cambios["unidad_medida"].value
            if isinstance(cambios["unidad_medida"], UnidadMedida)
            else str(cambios["unidad_medida"])
        )
    if "activo" in cambios and cambios["activo"] is not None:
        producto.activo = cambios["activo"]

    if "cantidad" in cambios and cambios["cantidad"] is not None:
        nueva = redondear_cantidad(cambios["cantidad"])
        diferencia = nueva - producto.cantidad
        if diferencia != 0:
            producto.cantidad = nueva
            db.add(
                MovimientoInventario(
                    producto_id=producto.id,
                    tipo="ajuste",
                    cantidad=diferencia,
                    existencia_resultante=nueva,
                    costo_unitario=producto.precio_compra,
                    motivo="Ajuste manual de existencia",
                )
            )

    db.commit()
    return ProductoOut.model_validate(_cargar(db, producto_id))


@router.post(
    "/{producto_id}/ajuste",
    response_model=ProductoOut,
    summary="Ajustar la existencia de un producto",
    description="Corrige la existencia a un valor absoluto y deja constancia del motivo.",
)
def ajustar_cantidad(
    producto_id: int,
    datos: AjusteCantidadIn,
    db: Session = Depends(get_db),
) -> ProductoOut:
    producto = db.scalar(
        select(Producto).where(Producto.id == producto_id).with_for_update()
    )
    if producto is None:
        raise HTTPException(status_code=404, detail="El producto no existe.")
    nueva = redondear_cantidad(datos.cantidad)
    diferencia = nueva - producto.cantidad
    producto.cantidad = nueva
    if diferencia != 0:
        db.add(
            MovimientoInventario(
                producto_id=producto.id,
                tipo="ajuste",
                cantidad=diferencia,
                existencia_resultante=nueva,
                costo_unitario=producto.precio_compra,
                motivo=datos.motivo,
            )
        )
    db.commit()
    return ProductoOut.model_validate(_cargar(db, producto_id))


@router.post(
    "/{producto_id}/proveedores/{proveedor_id}",
    response_model=ProductoOut,
    summary="Asociar un proveedor al producto",
)
def asociar_proveedor(
    producto_id: int, proveedor_id: int, db: Session = Depends(get_db)
) -> ProductoOut:
    producto = _cargar(db, producto_id)
    proveedor = db.get(Proveedor, proveedor_id)
    if proveedor is None:
        raise HTTPException(status_code=404, detail="El proveedor no existe.")
    if proveedor not in producto.proveedores:
        producto.proveedores.append(proveedor)
    db.commit()
    return ProductoOut.model_validate(_cargar(db, producto_id))


@router.delete(
    "/{producto_id}/proveedores/{proveedor_id}",
    response_model=ProductoOut,
    summary="Quitar un proveedor del producto",
)
def desasociar_proveedor(
    producto_id: int, proveedor_id: int, db: Session = Depends(get_db)
) -> ProductoOut:
    producto = _cargar(db, producto_id)
    proveedor = db.get(Proveedor, proveedor_id)
    if proveedor is None:
        raise HTTPException(status_code=404, detail="El proveedor no existe.")
    if proveedor in producto.proveedores:
        producto.proveedores.remove(proveedor)
    db.commit()
    return ProductoOut.model_validate(_cargar(db, producto_id))
