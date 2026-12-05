"""Endpoints de gastos del local (egresos distintos de la mercadería)."""

from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import usuario_actual
from ..errors import ErrorNegocio
from ..models import Gasto, Usuario
from ..schemas import GastoCreate, GastoOut
from ..utils import hoy_local

router = APIRouter(
    prefix="/gastos",
    tags=["Gastos"],
    dependencies=[Depends(usuario_actual)],
)


@router.post(
    "",
    response_model=GastoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra un gasto del local",
    description=(
        "Los gastos son los egresos del local distintos de la compra de "
        "mercadería (arriendo, luz, agua, transporte, etc.). Se usan para "
        "calcular la utilidad del mes."
    ),
)
def crear_gasto(
    datos: GastoCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
) -> Gasto:
    concepto = datos.concepto.strip()
    if not concepto:
        raise ErrorNegocio("El concepto del gasto es obligatorio.", 422)
    gasto = Gasto(
        concepto=concepto,
        monto=datos.monto,
        fecha=datos.fecha or hoy_local(),
        creado_por_id=usuario.id,
    )
    db.add(gasto)
    db.commit()
    db.refresh(gasto)
    return gasto


@router.get(
    "",
    response_model=list[GastoOut],
    summary="Lista los gastos",
)
def listar_gastos(
    desde: Optional[date] = Query(default=None),
    hasta: Optional[date] = Query(default=None),
    limite: int = Query(default=100, ge=1, le=500),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[Gasto]:
    if desde and hasta and desde > hasta:
        raise ErrorNegocio("La fecha inicial no puede ser mayor que la final.", 422)

    consulta = select(Gasto)
    if desde:
        consulta = consulta.where(Gasto.fecha >= desde)
    if hasta:
        consulta = consulta.where(Gasto.fecha <= hasta)
    consulta = (
        consulta.order_by(Gasto.fecha.desc(), Gasto.id.desc())
        .offset(desplazamiento)
        .limit(limite)
    )
    return list(db.scalars(consulta).all())


@router.get(
    "/{gasto_id}",
    response_model=GastoOut,
    summary="Consulta un gasto",
)
def obtener_gasto(gasto_id: int, db: Session = Depends(get_db)) -> Gasto:
    gasto = db.get(Gasto, gasto_id)
    if gasto is None:
        raise ErrorNegocio("No se encontró el gasto.", 404)
    return gasto


@router.delete(
    "/{gasto_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Elimina un gasto registrado por error",
)
def eliminar_gasto(gasto_id: int, db: Session = Depends(get_db)) -> Response:
    gasto = db.get(Gasto, gasto_id)
    if gasto is None:
        raise ErrorNegocio("No se encontró el gasto.", 404)
    db.delete(gasto)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
