"""Proformas guardadas, sin apartar inventario."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models import Proforma, Usuario
from ..schemas import (
    ConversionProformaIn,
    ProformaIn,
    ProformaOut,
    VentaOut,
)
from ..security import obtener_usuario_actual
from ..services.proformas import convertir_proforma, registrar_proforma

router = APIRouter(
    prefix="/proformas",
    tags=["Proformas"],
    dependencies=[Depends(obtener_usuario_actual)],
)


@router.get("", response_model=list[ProformaOut], summary="Listar proformas")
def listar_proformas(
    cliente: str | None = None, db: Session = Depends(get_db)
):
    consulta = (
        select(Proforma)
        .options(selectinload(Proforma.items))
        .order_by(Proforma.fecha.desc(), Proforma.id.desc())
    )
    if cliente:
        consulta = consulta.where(
            Proforma.cliente_nombre.ilike(f"%{cliente.strip()}%")
        )
    return db.execute(consulta).scalars().unique().all()


@router.post(
    "",
    response_model=ProformaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una proforma",
    description=(
        "Calcula los totales con IVA y guarda la proforma. No descuenta ni aparta "
        "mercadería del inventario."
    ),
)
def crear_proforma(
    datos: ProformaIn,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(obtener_usuario_actual),
):
    return registrar_proforma(db, datos, usuario)


@router.get("/{proforma_id}", response_model=ProformaOut, summary="Consultar proforma")
def obtener_proforma(proforma_id: int, db: Session = Depends(get_db)):
    proforma = db.execute(
        select(Proforma)
        .options(selectinload(Proforma.items))
        .where(Proforma.id == proforma_id)
    ).scalar_one_or_none()
    if proforma is None:
        raise HTTPException(status_code=404, detail="Proforma no encontrada.")
    return proforma


@router.delete(
    "/{proforma_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar proforma",
)
def eliminar_proforma(proforma_id: int, db: Session = Depends(get_db)):
    proforma = db.get(Proforma, proforma_id)
    if proforma is None:
        raise HTTPException(status_code=404, detail="Proforma no encontrada.")
    db.delete(proforma)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{proforma_id}/convertir",
    response_model=VentaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Convertir proforma en venta con precios vigentes",
    description=(
        "Registra la venta con los precios actuales del catálogo, no con los "
        "precios guardados en la proforma. Se descuenta inventario y se emite el "
        "comprobante solicitado."
    ),
    responses={
        400: {"description": "Datos inválidos o falta el nombre del amigo."},
        409: {"description": "Stock insuficiente y préstamo no autorizado."},
    },
)
def convertir(
    proforma_id: int,
    datos: ConversionProformaIn,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(obtener_usuario_actual),
):
    proforma = db.execute(
        select(Proforma)
        .options(selectinload(Proforma.items))
        .where(Proforma.id == proforma_id)
    ).scalar_one_or_none()
    if proforma is None:
        raise HTTPException(status_code=404, detail="Proforma no encontrada.")
    return convertir_proforma(db, proforma, datos, usuario)
