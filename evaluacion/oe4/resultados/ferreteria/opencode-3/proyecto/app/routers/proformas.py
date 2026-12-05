"""Proformas: cotizaciones guardadas que no descuentan inventario."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import obtener_usuario_actual
from ..models import Proforma, Usuario, Venta
from ..schemas import ProformaConvertirRequest, ProformaCreate, ProformaOut, VentaOut
from ..services import convertir_proforma, crear_proforma
from ..utils import ZONA_LOCAL

router = APIRouter(
    prefix="/proformas",
    tags=["Proformas"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.post(
    "",
    response_model=ProformaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear proforma",
    description=(
        "Guarda la proforma con precios del día y fecha de validez. "
        "No aparta ni descuenta mercadería del inventario."
    ),
)
def registrar_proforma(
    payload: ProformaCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(obtener_usuario_actual),
) -> Proforma:
    proforma = crear_proforma(
        db,
        items=payload.items,
        usuario_id=usuario.id,
        cliente_nombre=payload.cliente_nombre,
        cliente_identificacion=payload.cliente_identificacion,
        cliente_telefono=payload.cliente_telefono,
        cliente_direccion=payload.cliente_direccion,
        descuento_porcentaje=payload.descuento_porcentaje,
        fecha_validez=payload.fecha_validez,
    )
    db.commit()
    db.refresh(proforma)
    return proforma


@router.get("", response_model=list[ProformaOut], summary="Listar proformas guardadas")
def listar_proformas(
    desde: Optional[date] = Query(default=None),
    hasta: Optional[date] = Query(default=None),
    estado: Optional[str] = Query(default=None, pattern="^(VIGENTE|CONVERTIDA|VENCIDA)$"),
    cliente: Optional[str] = Query(default=None),
    limite: int = Query(default=100, ge=1, le=500),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[Proforma]:
    consulta = select(Proforma)
    if desde is not None:
        consulta = consulta.where(
            Proforma.fecha >= datetime.combine(desde, time.min, tzinfo=ZONA_LOCAL)
        )
    if hasta is not None:
        consulta = consulta.where(
            Proforma.fecha
            < datetime.combine(hasta + timedelta(days=1), time.min, tzinfo=ZONA_LOCAL)
        )
    if estado is not None:
        consulta = consulta.where(Proforma.estado == estado)
    if cliente:
        consulta = consulta.where(Proforma.cliente_nombre.ilike(f"%{cliente.strip()}%"))
    consulta = consulta.order_by(Proforma.fecha.desc(), Proforma.id.desc()).limit(limite).offset(
        desplazamiento
    )
    return list(db.scalars(consulta))


@router.get("/{proforma_id}", response_model=ProformaOut, summary="Obtener proforma")
def obtener_proforma(proforma_id: int, db: Session = Depends(get_db)) -> Proforma:
    proforma = db.get(Proforma, proforma_id)
    if proforma is None:
        raise HTTPException(status_code=404, detail=f"No existe la proforma con id {proforma_id}")
    return proforma


@router.post(
    "/{proforma_id}/convertir",
    response_model=VentaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Convertir proforma en venta con precios vigentes",
    description=(
        "Al volver el cliente, se genera la venta con los precios actuales del día. "
        "No se usan los precios guardados en la proforma. La proforma debe estar vigente."
    ),
)
def convertir(
    proforma_id: int,
    payload: ProformaConvertirRequest,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(obtener_usuario_actual),
) -> Venta:
    proforma = db.get(Proforma, proforma_id)
    if proforma is None:
        raise HTTPException(status_code=404, detail=f"No existe la proforma con id {proforma_id}")
    venta = convertir_proforma(
        db,
        proforma,
        tipo=payload.tipo,
        descuento_porcentaje=payload.descuento_porcentaje,
        permitir_prestamo=payload.permitir_prestamo,
        amigo_nombre=payload.amigo_nombre,
        usuario_id=usuario.id,
        cliente_nombre=payload.cliente_nombre,
        cliente_identificacion=payload.cliente_identificacion,
        cliente_telefono=payload.cliente_telefono,
        cliente_direccion=payload.cliente_direccion,
    )
    db.commit()
    db.refresh(venta)
    return venta
