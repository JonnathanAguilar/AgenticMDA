"""Endpoints de ventas, notas de venta y comprobantes."""

from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import usuario_actual
from ..errors import ErrorNegocio
from ..models import Usuario, Venta
from ..schemas import (
    ComprobanteOut,
    TipoDocumento,
    VentaCreate,
    VentaOut,
)
from ..services.calculos import ItemSolicitado
from ..services.comprobantes import generar_xml
from ..services.ventas import cargar_venta, registrar_venta

router = APIRouter(
    prefix="/ventas",
    tags=["Ventas"],
    dependencies=[Depends(usuario_actual)],
)


@router.post(
    "",
    response_model=VentaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra una venta (factura o nota de venta)",
    description=(
        "La factura suma el IVA de cada producto según su porcentaje (0 %, 5 % "
        "o 15 %) y genera el comprobante electrónico. La nota de venta no suma "
        "IVA. El descuento solo puede ser 0 %, 2 % o 3 % y se calcula antes del "
        "IVA. Si no hay existencias, la venta se rechaza con 409; se puede "
        "completar con mercadería prestada usando permitir_prestamo=true."
    ),
    responses={
        404: {"description": "No existe un producto."},
        409: {"description": "Stock insuficiente o producto inactivo."},
        422: {"description": "Datos inválidos (IVA, descuento, cantidades, etc.)."},
    },
)
def crear_venta(
    datos: VentaCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
) -> Venta:
    items = [
        ItemSolicitado(
            producto_id=item.producto_id,
            cantidad=item.cantidad,
            precio_unitario=item.precio_unitario,
        )
        for item in datos.items
    ]

    return registrar_venta(
        db,
        tipo_documento=datos.tipo_documento,
        cliente_nombre=datos.cliente_nombre,
        cliente_identificacion=datos.cliente_identificacion,
        cliente_telefono=datos.cliente_telefono,
        cliente_direccion=datos.cliente_direccion,
        descuento_porcentaje=datos.descuento_porcentaje,
        items=items,
        fecha=datos.fecha,
        permitir_prestamo=datos.permitir_prestamo,
        amigo_prestamo=datos.amigo_prestamo,
        usuario_id=usuario.id,
    )


@router.get(
    "",
    response_model=list[VentaOut],
    summary="Lista las ventas",
)
def listar_ventas(
    desde: Optional[date] = Query(
        default=None, description="Fecha inicial (inclusive)."
    ),
    hasta: Optional[date] = Query(
        default=None, description="Fecha final (inclusive)."
    ),
    tipo_documento: Optional[TipoDocumento] = Query(default=None),
    cliente: Optional[str] = Query(
        default=None, description="Busca por nombre del cliente."
    ),
    limite: int = Query(default=50, ge=1, le=500),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[Venta]:
    from ..utils import fin_dia, inicio_dia

    if desde and hasta and desde > hasta:
        raise ErrorNegocio("La fecha inicial no puede ser mayor que la final.", 422)

    consulta = select(Venta)
    if desde:
        consulta = consulta.where(Venta.fecha >= inicio_dia(desde))
    if hasta:
        consulta = consulta.where(Venta.fecha < fin_dia(hasta))
    if tipo_documento is not None:
        consulta = consulta.where(Venta.tipo_documento == tipo_documento)
    if cliente and cliente.strip():
        consulta = consulta.where(
            Venta.cliente_nombre.ilike(f"%{cliente.strip()}%")
        )

    consulta = (
        consulta.order_by(Venta.fecha.desc(), Venta.id.desc())
        .offset(desplazamiento)
        .limit(limite)
    )
    return list(db.scalars(consulta).all())


@router.get(
    "/{venta_id}",
    response_model=VentaOut,
    summary="Consulta una venta con su desglose",
)
def obtener_venta(
    venta_id: int, db: Session = Depends(get_db)
) -> Venta:
    return cargar_venta(db, venta_id)


@router.get(
    "/{venta_id}/comprobante",
    response_model=ComprobanteOut,
    summary="Obtiene el comprobante electrónico de una factura",
    description=(
        "Devuelve el XML del comprobante electrónico simulado, con su número y "
        "clave de acceso. Solo aplica a facturas; las notas de venta no se "
        "envían al SRI."
    ),
    responses={409: {"description": "La venta no es una factura."}},
)
def obtener_comprobante(
    venta_id: int, db: Session = Depends(get_db)
) -> ComprobanteOut:
    venta = cargar_venta(db, venta_id)
    if venta.tipo_documento != "factura":
        raise ErrorNegocio(
            "Solo las facturas generan comprobante electrónico. "
            "Las notas de venta no se envían al SRI.",
            409,
        )
    return ComprobanteOut(
        venta_id=venta.id,
        numero_comprobante=venta.numero_comprobante,
        clave_acceso=venta.clave_acceso,
        estado_comprobante=venta.estado_comprobante,
        xml=generar_xml(venta),
    )


@router.get(
    "/{venta_id}/comprobante.xml",
    summary="Descarga el XML del comprobante electrónico",
    responses={
        200: {"content": {"application/xml": {}}},
        409: {"description": "La venta no es una factura."},
    },
)
def descargar_comprobante_xml(
    venta_id: int, db: Session = Depends(get_db)
) -> Response:
    venta = cargar_venta(db, venta_id)
    if venta.tipo_documento != "factura":
        raise ErrorNegocio(
            "Solo las facturas generan comprobante electrónico.", 409
        )
    xml = generar_xml(venta)
    nombre = f"{venta.numero_comprobante or venta.id}.xml"
    return Response(
        content=xml,
        media_type="application/xml; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )
