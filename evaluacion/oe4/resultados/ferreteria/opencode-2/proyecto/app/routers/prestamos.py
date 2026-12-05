"""Préstamos de mercadería entre ferreterías."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..config import hoy_local
from ..database import get_db
from ..models import Prestamo, Producto
from ..schemas import PrestamoOut
from ..security import obtener_usuario_actual
from ..utils import a_decimal, cantidad
from ..services.ventas import obtener_productos_bloqueados

router = APIRouter(
    prefix="/prestamos",
    tags=["Préstamos"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.get("", response_model=list[PrestamoOut], summary="Listar préstamos")
def listar_prestamos(
    estado: str | None = Query(
        default=None, pattern="^(pendiente|devuelto)$"
    ),
    db: Session = Depends(get_db),
):
    consulta = (
        select(Prestamo)
        .options(joinedload(Prestamo.producto))
        .order_by(Prestamo.fecha.desc(), Prestamo.id.desc())
    )
    if estado:
        consulta = consulta.where(Prestamo.estado == estado)
    return db.execute(consulta).scalars().unique().all()


@router.post(
    "/{prestamo_id}/devolver",
    response_model=PrestamoOut,
    summary="Registrar la devolución de un préstamo",
    description=(
        "Marca el préstamo como devuelto y descuenta del inventario la cantidad "
        "que se entrega al amigo. Si no hay stock suficiente responde 400."
    ),
    responses={
        400: {"description": "El préstamo ya fue devuelto o no hay stock suficiente."},
        404: {"description": "Préstamo no encontrado."},
    },
)
def devolver_prestamo(prestamo_id: int, db: Session = Depends(get_db)):
    prestamo = db.get(Prestamo, prestamo_id)
    if prestamo is None:
        raise HTTPException(status_code=404, detail="Préstamo no encontrado.")
    if prestamo.estado == "devuelto":
        raise HTTPException(
            status_code=400, detail="El préstamo ya fue registrado como devuelto."
        )

    productos = obtener_productos_bloqueados(db, [prestamo.producto_id])
    producto = productos.get(prestamo.producto_id)
    if producto is None:
        raise HTTPException(status_code=404, detail="El producto del préstamo no existe.")

    pendiente = a_decimal(prestamo.cantidad)
    disponible = a_decimal(producto.stock)
    if disponible < pendiente:
        raise HTTPException(
            status_code=400,
            detail=(
                f"No hay stock suficiente para devolver {pendiente} "
                f"{producto.unidad} de {producto.nombre}. Disponible: {disponible}."
            ),
        )

    producto.stock = cantidad(disponible - pendiente)
    prestamo.estado = "devuelto"
    prestamo.fecha_devolucion = hoy_local()
    db.commit()
    db.refresh(prestamo)
    return prestamo
