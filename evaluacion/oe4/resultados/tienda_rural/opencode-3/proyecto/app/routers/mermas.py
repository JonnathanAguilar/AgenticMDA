"""Mermas: productos dañados o vencidos que salen del inventario."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..deps import usuario_actual
from ..models import Merma, MovimientoInventario, Producto, Usuario, hoy_local
from ..schemas import MermaIn, MermaOut
from ..util import cantidad as redondear_cantidad

router = APIRouter(
    prefix="/mermas",
    tags=["Mermas"],
    dependencies=[Depends(usuario_actual)],
)


def _cargar(db: Session, merma_id: int) -> Merma:
    merma = db.scalar(
        select(Merma).options(joinedload(Merma.producto)).where(Merma.id == merma_id)
    )
    if merma is None:
        raise HTTPException(status_code=404, detail="La merma no existe.")
    return merma


@router.get("", response_model=list[MermaOut], summary="Listar mermas")
def listar_mermas(
    producto_id: int | None = Query(default=None),
    desde: date | None = Query(default=None),
    hasta: date | None = Query(default=None),
    limite: int = Query(default=100, ge=1, le=500),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[MermaOut]:
    consulta = (
        select(Merma)
        .options(joinedload(Merma.producto))
        .order_by(Merma.fecha.desc(), Merma.id.desc())
    )
    if producto_id is not None:
        consulta = consulta.where(Merma.producto_id == producto_id)
    if desde is not None:
        consulta = consulta.where(Merma.fecha >= desde)
    if hasta is not None:
        consulta = consulta.where(Merma.fecha <= hasta)
    consulta = consulta.offset(desplazamiento).limit(limite)
    return [MermaOut.model_validate(m) for m in db.scalars(consulta).all()]


@router.post(
    "",
    response_model=MermaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Descontar productos dañados o vencidos",
    description=(
        "Descuenta del inventario la cantidad indicada y guarda el motivo (por ejemplo, "
        "producto dañado o vencido). No se puede descontar más de lo que hay en existencia."
    ),
)
def crear_merma(
    datos: MermaIn,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
) -> MermaOut:
    producto = db.scalar(
        select(Producto)
        .where(Producto.id == datos.producto_id)
        .with_for_update()
    )
    if producto is None:
        raise HTTPException(status_code=404, detail="El producto no existe.")

    cantidad = redondear_cantidad(datos.cantidad)
    if cantidad <= 0:
        raise HTTPException(status_code=400, detail="La cantidad debe ser mayor que cero.")
    if producto.cantidad < cantidad:
        raise HTTPException(
            status_code=400,
            detail=(
                f"No hay existencia suficiente de '{producto.nombre}' para descontar. "
                f"Disponible: {producto.cantidad}; solicitado: {cantidad}."
            ),
        )

    producto.cantidad = redondear_cantidad(producto.cantidad - cantidad)
    merma = Merma(
        producto_id=producto.id,
        cantidad=cantidad,
        motivo=datos.motivo.strip(),
        fecha=datos.fecha or hoy_local(),
        creado_por_id=usuario.id,
    )
    db.add(merma)
    db.flush()
    db.add(
        MovimientoInventario(
            producto_id=producto.id,
            tipo="merma",
            cantidad=-cantidad,
            existencia_resultante=producto.cantidad,
            costo_unitario=producto.precio_compra,
            referencia_tipo="merma",
            referencia_id=merma.id,
            motivo=merma.motivo,
            creado_por_id=usuario.id,
        )
    )
    db.commit()
    return MermaOut.model_validate(_cargar(db, merma.id))


@router.get("/{merma_id}", response_model=MermaOut, summary="Ver una merma")
def ver_merma(merma_id: int, db: Session = Depends(get_db)) -> MermaOut:
    return MermaOut.model_validate(_cargar(db, merma_id))
