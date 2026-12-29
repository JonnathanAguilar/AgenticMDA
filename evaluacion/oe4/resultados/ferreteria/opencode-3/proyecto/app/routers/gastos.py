"""Otros gastos del local (los egresos que no son compras de mercadería)."""
from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import obtener_usuario_actual
from ..models import Gasto, Usuario
from ..schemas import GastoCreate, GastoOut

router = APIRouter(
    prefix="/gastos",
    tags=["Gastos"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.get("", response_model=list[GastoOut], summary="Listar gastos del local")
def listar_gastos(
    desde: Optional[date] = Query(default=None),
    hasta: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
) -> list[Gasto]:
    consulta = select(Gasto)
    if desde is not None:
        consulta = consulta.where(Gasto.fecha >= desde)
    if hasta is not None:
        consulta = consulta.where(Gasto.fecha <= hasta)
    return list(db.scalars(consulta.order_by(Gasto.fecha.desc(), Gasto.id.desc())))


@router.post(
    "",
    response_model=GastoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar gasto del local",
    description="Ejemplo: arriendo, servicios, transporte. No incluye compras de mercadería.",
)
def registrar_gasto(
    payload: GastoCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(obtener_usuario_actual),
) -> Gasto:
    gasto = Gasto(
        fecha=payload.fecha,
        descripcion=payload.descripcion.strip(),
        categoria=(payload.categoria or "").strip() or None,
        monto=payload.monto,
        usuario_id=usuario.id,
    )
    db.add(gasto)
    db.commit()
    db.refresh(gasto)
    return gasto


@router.get("/{gasto_id}", response_model=GastoOut, summary="Obtener gasto")
def obtener_gasto(gasto_id: int, db: Session = Depends(get_db)) -> Gasto:
    gasto = db.get(Gasto, gasto_id)
    if gasto is None:
        raise HTTPException(status_code=404, detail=f"No existe el gasto con id {gasto_id}")
    return gasto


@router.delete(
    "/{gasto_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar gasto",
)
def eliminar_gasto(gasto_id: int, db: Session = Depends(get_db)) -> Response:
    gasto = db.get(Gasto, gasto_id)
    if gasto is None:
        raise HTTPException(status_code=404, detail=f"No existe el gasto con id {gasto_id}")
    db.delete(gasto)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
