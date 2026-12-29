"""Ventas al menor: facturas con IVA y notas de venta sin IVA."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import obtener_usuario_actual
from ..models import Usuario, Venta
from ..schemas import FacturaElectronicaRequest, VentaCreate, VentaOut
from ..services import crear_venta, emitir_factura_electronica
from ..utils import ZONA_LOCAL

router = APIRouter(
    prefix="/ventas",
    tags=["Ventas"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.post(
    "",
    response_model=VentaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar venta",
    description=(
        "FACTURA calcula el IVA de cada producto; NOTA_VENTA se emite sin IVA. "
        "El descuento (0, 2 o 3 %) se aplica sobre el subtotal, antes del IVA. "
        "Si no hay stock suficiente se rechaza, salvo que se habilite permitir_prestamo."
    ),
)
def registrar_venta(
    payload: VentaCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(obtener_usuario_actual),
) -> Venta:
    venta = crear_venta(
        db,
        tipo=payload.tipo,
        items=payload.items,
        usuario_id=usuario.id,
        cliente_nombre=payload.cliente_nombre,
        cliente_identificacion=payload.cliente_identificacion,
        cliente_telefono=payload.cliente_telefono,
        cliente_direccion=payload.cliente_direccion,
        descuento_porcentaje=payload.descuento_porcentaje,
        permitir_prestamo=payload.permitir_prestamo,
        amigo_nombre=payload.amigo_nombre,
        fecha=payload.fecha,
    )
    db.commit()
    db.refresh(venta)
    return venta


@router.get("", response_model=list[VentaOut], summary="Listar ventas")
def listar_ventas(
    desde: Optional[date] = Query(default=None),
    hasta: Optional[date] = Query(default=None),
    tipo: Optional[str] = Query(default=None, pattern="^(FACTURA|NOTA_VENTA)$"),
    cliente: Optional[str] = Query(default=None),
    limite: int = Query(default=100, ge=1, le=500),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[Venta]:
    consulta = select(Venta)
    if desde is not None:
        consulta = consulta.where(
            Venta.fecha >= datetime.combine(desde, time.min, tzinfo=ZONA_LOCAL)
        )
    if hasta is not None:
        consulta = consulta.where(
            Venta.fecha
            < datetime.combine(hasta + timedelta(days=1), time.min, tzinfo=ZONA_LOCAL)
        )
    if tipo is not None:
        consulta = consulta.where(Venta.tipo == tipo)
    if cliente:
        consulta = consulta.where(Venta.cliente_nombre.ilike(f"%{cliente.strip()}%"))
    consulta = consulta.order_by(Venta.fecha.desc(), Venta.id.desc()).limit(limite).offset(
        desplazamiento
    )
    return list(db.scalars(consulta))


@router.get("/{venta_id}", response_model=VentaOut, summary="Obtener venta")
def obtener_venta(venta_id: int, db: Session = Depends(get_db)) -> Venta:
    venta = db.get(Venta, venta_id)
    if venta is None:
        raise HTTPException(status_code=404, detail=f"No existe la venta con id {venta_id}")
    return venta


@router.post(
    "/{venta_id}/factura-electronica",
    response_model=VentaOut,
    summary="Emitir factura electrónica",
    description=(
        "Genera la clave de acceso y el número de autorización de la factura desde el mismo "
        "sistema. La emisión es simulada e idempotente. Solo aplica a ventas tipo FACTURA."
    ),
)
def factura_electronica(
    venta_id: int,
    payload: Optional[FacturaElectronicaRequest] = None,
    db: Session = Depends(get_db),
) -> Venta:
    venta = db.get(Venta, venta_id)
    if venta is None:
        raise HTTPException(status_code=404, detail=f"No existe la venta con id {venta_id}")
    venta = emitir_factura_electronica(db, venta, reenviar=bool(payload and payload.reenviar))
    db.commit()
    db.refresh(venta)
    return venta


@router.get(
    "/{venta_id}/factura-electronica",
    response_model=VentaOut,
    summary="Consultar estado de la factura electrónica",
)
def consultar_factura_electronica(venta_id: int, db: Session = Depends(get_db)) -> Venta:
    venta = db.get(Venta, venta_id)
    if venta is None:
        raise HTTPException(status_code=404, detail=f"No existe la venta con id {venta_id}")
    if venta.tipo != "FACTURA":
        raise HTTPException(
            status_code=400, detail="La nota de venta no tiene factura electrónica"
        )
    return venta
