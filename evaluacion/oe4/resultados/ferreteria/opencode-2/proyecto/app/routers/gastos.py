"""Gastos del local (no incluyen compras de mercadería)."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Gasto
from ..schemas import GastoIn, GastoOut
from ..security import obtener_usuario_actual

router = APIRouter(
    prefix="/gastos",
    tags=["Gastos"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.get("", response_model=list[GastoOut], summary="Listar gastos del local")
def listar_gastos(
    desde: date | None = None,
    hasta: date | None = None,
    db: Session = Depends(get_db),
):
    consulta = select(Gasto).order_by(Gasto.fecha.desc(), Gasto.id.desc())
    if desde is not None:
        consulta = consulta.where(Gasto.fecha >= desde)
    if hasta is not None:
        consulta = consulta.where(Gasto.fecha <= hasta)
    return db.execute(consulta).scalars().all()


@router.post(
    "",
    response_model=GastoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un gasto",
)
def crear_gasto(datos: GastoIn, db: Session = Depends(get_db)):
    gasto = Gasto(**datos.model_dump())
    db.add(gasto)
    db.commit()
    db.refresh(gasto)
    return gasto


@router.delete(
    "/{gasto_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar un gasto",
)
def eliminar_gasto(gasto_id: int, db: Session = Depends(get_db)):
    gasto = db.get(Gasto, gasto_id)
    if gasto is None:
        raise HTTPException(status_code=404, detail="Gasto no encontrado.")
    db.delete(gasto)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
