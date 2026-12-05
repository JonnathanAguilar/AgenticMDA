"""Endpoints de préstamos de mercadería entre ferreterías."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import usuario_actual
from ..errors import ErrorNegocio
from ..models import Prestamo, Producto, Usuario
from ..schemas import DevolucionPrestamoIn, PrestamoCreate, PrestamoOut
from ..utils import (
    MAXIMO_CANTIDAD,
    a_decimal,
    cantidad as a_cantidad,
    hoy_local,
)

router = APIRouter(
    prefix="/prestamos",
    tags=["Préstamos"],
    dependencies=[Depends(usuario_actual)],
)


def cargar_prestamo(db: Session, prestamo_id: int) -> Prestamo:
    prestamo = db.scalars(
        select(Prestamo).where(Prestamo.id == prestamo_id)
    ).one_or_none()
    if prestamo is None:
        raise ErrorNegocio("No se encontró el préstamo.", 404)
    return prestamo


@router.post(
    "",
    response_model=PrestamoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra mercadería prestada por un amigo",
    description=(
        "La mercadería prestada ingresa al inventario. Normalmente se registra "
        "automáticamente al completar una venta con permitir_prestamo=true, "
        "pero también puede registrarse antes de la venta."
    ),
    responses={404: {"description": "No existe el producto."}},
)
def crear_prestamo(
    datos: PrestamoCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
) -> Prestamo:
    producto = db.scalars(
        select(Producto)
        .where(Producto.id == datos.producto_id)
        .with_for_update()
    ).one_or_none()
    if producto is None:
        raise ErrorNegocio("No se encontró el producto.", 404)

    amigo = datos.amigo.strip()
    if not amigo:
        raise ErrorNegocio("El nombre del amigo es obligatorio.", 422)

    producto.cantidad_disponible = a_cantidad(
        a_decimal(producto.cantidad_disponible) + a_decimal(datos.cantidad)
    )
    if producto.cantidad_disponible > MAXIMO_CANTIDAD:
        raise ErrorNegocio(
            f"El inventario de '{producto.nombre}' excede el máximo permitido.",
            422,
        )

    prestamo = Prestamo(
        producto_id=producto.id,
        cantidad=datos.cantidad,
        cantidad_devuelta=Decimal("0.000"),
        amigo=amigo,
        fecha=datos.fecha or hoy_local(),
        estado="pendiente",
        notas=(datos.notas or "").strip() or None,
        creado_por_id=usuario.id,
    )
    db.add(prestamo)
    db.commit()
    return cargar_prestamo(db, prestamo.id)


@router.get(
    "",
    response_model=list[PrestamoOut],
    summary="Lista los préstamos",
)
def listar_prestamos(
    estado: Optional[Literal["pendiente", "parcial", "devuelto"]] = Query(
        default=None
    ),
    producto_id: Optional[int] = Query(default=None),
    amigo: Optional[str] = Query(default=None),
    desde: Optional[date] = Query(default=None),
    hasta: Optional[date] = Query(default=None),
    limite: int = Query(default=100, ge=1, le=500),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[Prestamo]:
    if desde and hasta and desde > hasta:
        raise ErrorNegocio("La fecha inicial no puede ser mayor que la final.", 422)

    consulta = select(Prestamo)
    if estado:
        consulta = consulta.where(Prestamo.estado == estado)
    if producto_id is not None:
        consulta = consulta.where(Prestamo.producto_id == producto_id)
    if amigo and amigo.strip():
        consulta = consulta.where(Prestamo.amigo.ilike(f"%{amigo.strip()}%"))
    if desde:
        consulta = consulta.where(Prestamo.fecha >= desde)
    if hasta:
        consulta = consulta.where(Prestamo.fecha <= hasta)

    consulta = (
        consulta.order_by(Prestamo.fecha.desc(), Prestamo.id.desc())
        .offset(desplazamiento)
        .limit(limite)
    )
    return list(db.scalars(consulta).all())


@router.get(
    "/{prestamo_id}",
    response_model=PrestamoOut,
    summary="Consulta un préstamo",
)
def obtener_prestamo(
    prestamo_id: int, db: Session = Depends(get_db)
) -> Prestamo:
    return cargar_prestamo(db, prestamo_id)


@router.post(
    "/{prestamo_id}/devolucion",
    response_model=PrestamoOut,
    summary="Repone al amigo la mercadería prestada",
    description=(
        "Descuenta del inventario la cantidad que se devuelve al amigo. Antes "
        "de reponer debe existir stock suficiente, por ejemplo después de una compra."
    ),
    responses={
        409: {"description": "El préstamo ya está devuelto o no hay stock suficiente."}
    },
)
def devolver_prestamo(
    prestamo_id: int,
    datos: Optional[DevolucionPrestamoIn] = None,
    db: Session = Depends(get_db),
) -> Prestamo:
    datos = datos or DevolucionPrestamoIn()

    # Bloquea la fila sin arrastrar la relación con el producto, porque
    # PostgreSQL no permite FOR UPDATE sobre el lado nullable de un outer join.
    bloqueado = db.scalar(
        select(Prestamo.id).where(Prestamo.id == prestamo_id).with_for_update()
    )
    if bloqueado is None:
        raise ErrorNegocio("No se encontró el préstamo.", 404)
    prestamo = db.get(Prestamo, prestamo_id)
    if prestamo is None:
        raise ErrorNegocio("No se encontró el préstamo.", 404)

    pendiente = a_decimal(prestamo.cantidad) - a_decimal(
        prestamo.cantidad_devuelta
    )
    if pendiente <= 0:
        raise ErrorNegocio("Este préstamo ya fue devuelto por completo.", 409)

    solicitada = (
        a_decimal(datos.cantidad)
        if datos.cantidad is not None
        else pendiente
    )
    if solicitada <= 0:
        raise ErrorNegocio("La cantidad a devolver debe ser mayor que cero.", 422)
    if solicitada > pendiente:
        raise ErrorNegocio(
            f"Solo quedan {pendiente} unidades pendientes de devolver.", 422
        )

    producto = db.scalars(
        select(Producto)
        .where(Producto.id == prestamo.producto_id)
        .with_for_update()
    ).one_or_none()
    if producto is None:
        raise ErrorNegocio("No se encontró el producto del préstamo.", 404)

    disponible = a_decimal(producto.cantidad_disponible)
    if disponible < solicitada:
        raise ErrorNegocio(
            "No hay existencias suficientes para reponer el préstamo. "
            f"Disponible: {disponible}, necesario: {solicitada}. "
            "Registra primero la compra de la mercadería.",
            409,
        )

    producto.cantidad_disponible = a_cantidad(disponible - solicitada)
    prestamo.cantidad_devuelta = a_cantidad(
        a_decimal(prestamo.cantidad_devuelta) + solicitada
    )
    restante = a_decimal(prestamo.cantidad) - a_decimal(
        prestamo.cantidad_devuelta
    )
    prestamo.estado = "devuelto" if restante <= 0 else "parcial"

    db.commit()
    return cargar_prestamo(db, prestamo.id)
