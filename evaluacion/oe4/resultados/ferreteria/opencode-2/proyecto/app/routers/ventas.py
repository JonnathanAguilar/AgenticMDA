"""Ventas: facturas y notas de venta."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models import Comprobante, Usuario, Venta
from ..schemas import ComprobanteOut, VentaIn, VentaOut
from ..security import obtener_usuario_actual
from ..services.ventas import registrar_venta

router = APIRouter(
    prefix="/ventas",
    tags=["Ventas"],
    dependencies=[Depends(obtener_usuario_actual)],
)


def _consulta_ventas():
    return select(Venta).options(
        selectinload(Venta.items),
        selectinload(Venta.comprobante),
        selectinload(Venta.prestamos),
    )


@router.get("", response_model=list[VentaOut], summary="Listar ventas")
def listar_ventas(
    desde: date | None = None,
    hasta: date | None = None,
    tipo_comprobante: str | None = None,
    db: Session = Depends(get_db),
):
    consulta = _consulta_ventas().order_by(Venta.fecha.desc(), Venta.id.desc())
    if desde is not None:
        consulta = consulta.where(Venta.fecha >= desde)
    if hasta is not None:
        consulta = consulta.where(Venta.fecha <= hasta)
    if tipo_comprobante is not None:
        consulta = consulta.where(Venta.tipo_comprobante == tipo_comprobante)
    return db.execute(consulta).scalars().unique().all()


@router.post(
    "",
    response_model=VentaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar una venta",
    description=(
        "Usa los precios vigentes del catálogo. La factura aplica el IVA de cada "
        "producto; la nota de venta no cobra IVA. El descuento (0, 2 o 3 %) se "
        "calcula sobre el valor de la venta antes del IVA. Si no alcanza el stock, "
        "puede autorizarse el préstamo de productos."
    ),
    responses={
        400: {"description": "Datos inválidos o falta el nombre del amigo."},
        409: {"description": "Stock insuficiente y préstamo no autorizado."},
    },
)
def crear_venta(
    datos: VentaIn,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(obtener_usuario_actual),
):
    return registrar_venta(db, datos, usuario)


@router.get("/{venta_id}", response_model=VentaOut, summary="Consultar venta")
def obtener_venta(venta_id: int, db: Session = Depends(get_db)):
    venta = db.execute(
        _consulta_ventas().where(Venta.id == venta_id)
    ).scalar_one_or_none()
    if venta is None:
        raise HTTPException(status_code=404, detail="Venta no encontrada.")
    return venta


@router.get(
    "/{venta_id}/comprobante",
    response_model=ComprobanteOut,
    summary="Consultar comprobante electrónico",
    responses={404: {"description": "Venta o comprobante no encontrado."}},
)
def obtener_comprobante(venta_id: int, db: Session = Depends(get_db)):
    venta = db.get(Venta, venta_id)
    if venta is None:
        raise HTTPException(status_code=404, detail="Venta no encontrada.")
    comprobante = db.scalar(
        select(Comprobante).where(Comprobante.venta_id == venta_id)
    )
    if comprobante is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "La nota de venta no genera comprobante electrónico; solo las "
                "facturas lo hacen."
            ),
        )
    return comprobante


@router.get(
    "/{venta_id}/comprobante/xml",
    summary="Descargar XML del comprobante electrónico",
    response_class=Response,
    responses={
        200: {"content": {"application/xml": {}}},
        404: {"description": "Venta o comprobante no encontrado."},
    },
)
def obtener_xml_comprobante(venta_id: int, db: Session = Depends(get_db)):
    comprobante = db.scalar(
        select(Comprobante).where(Comprobante.venta_id == venta_id)
    )
    if comprobante is None:
        raise HTTPException(
            status_code=404,
            detail="No existe comprobante electrónico para esta venta.",
        )
    return Response(
        content=comprobante.xml,
        media_type="application/xml",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{comprobante.numero}.xml"'
            )
        },
    )
