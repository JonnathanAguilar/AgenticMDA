"""Endpoints de proformas."""

from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import usuario_actual
from ..errors import ErrorNegocio
from ..models import Producto, Proforma, ProformaItem, Usuario
from ..schemas import (
    ConversionProformaOut,
    ProformaConversionIn,
    ProformaCreate,
    ProformaOut,
    VentaOut,
)
from ..services.calculos import ItemSolicitado, calcular_totales
from ..services.ventas import cargar_venta, registrar_venta
from ..utils import a_decimal, normalizar_fecha

router = APIRouter(
    prefix="/proformas",
    tags=["Proformas"],
    dependencies=[Depends(usuario_actual)],
)


def cargar_proforma(db: Session, proforma_id: int) -> Proforma:
    proforma = db.scalars(
        select(Proforma).where(Proforma.id == proforma_id)
    ).one_or_none()
    if proforma is None:
        raise ErrorNegocio("No se encontró la proforma.", 404)
    return proforma


@router.post(
    "",
    response_model=ProformaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crea una proforma",
    description=(
        "Guarda la proforma con los precios del día y su fecha de validez. "
        "No aparta ni descuenta mercadería del inventario. Al convertirla en "
        "venta se usan los precios vigentes en ese momento."
    ),
    responses={404: {"description": "No existe un producto."}},
)
def crear_proforma(
    datos: ProformaCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
) -> Proforma:
    fecha = normalizar_fecha(datos.fecha)
    if datos.fecha_validez < fecha.date():
        raise ErrorNegocio(
            "La fecha de validez no puede ser anterior a la fecha de la proforma.",
            422,
        )

    nombre_cliente = datos.cliente_nombre.strip()
    if not nombre_cliente:
        raise ErrorNegocio("El nombre del cliente es obligatorio.", 422)

    identificadores = [item.producto_id for item in datos.items]
    productos = db.scalars(
        select(Producto).where(Producto.id.in_(identificadores))
    ).all()
    mapa_productos = {producto.id: producto for producto in productos}

    inexistentes = [
        identificador
        for identificador in identificadores
        if identificador not in mapa_productos
    ]
    if inexistentes:
        lista = ", ".join(str(valor) for valor in sorted(inexistentes))
        raise ErrorNegocio(f"No existen los productos con id: {lista}.", 404)

    for producto in productos:
        if not producto.activo:
            raise ErrorNegocio(
                f"El producto '{producto.nombre}' está inactivo.", 409
            )

    items = [
        ItemSolicitado(
            producto_id=item.producto_id,
            cantidad=item.cantidad,
            precio_unitario=item.precio_unitario,
        )
        for item in datos.items
    ]
    totales = calcular_totales(
        items=items,
        productos=mapa_productos,
        tipo_documento=datos.tipo_documento,
        descuento_porcentaje=datos.descuento_porcentaje,
    )

    proforma = Proforma(
        fecha=fecha,
        fecha_validez=datos.fecha_validez,
        cliente_nombre=nombre_cliente,
        cliente_identificacion=(datos.cliente_identificacion or "").strip()
        or None,
        cliente_telefono=(datos.cliente_telefono or "").strip() or None,
        cliente_direccion=(datos.cliente_direccion or "").strip() or None,
        tipo_documento=datos.tipo_documento,
        subtotal=totales.subtotal,
        descuento_porcentaje=a_decimal(datos.descuento_porcentaje),
        descuento_monto=totales.descuento_monto,
        base_imponible=totales.base_imponible,
        iva_monto=totales.iva_monto,
        total=totales.total,
        estado="vigente",
        notas=(datos.notas or "").strip() or None,
        creado_por_id=usuario.id,
    )

    for linea in totales.lineas:
        proforma.items.append(
            ProformaItem(
                producto_id=linea.producto.id,
                cantidad=linea.cantidad,
                precio_unitario=linea.precio_unitario,
                iva_porcentaje=linea.iva_porcentaje,
                subtotal=linea.subtotal,
                descuento_monto=linea.descuento_monto,
                base_imponible=linea.base_imponible,
                iva_monto=linea.iva_monto,
                total=linea.total,
            )
        )

    db.add(proforma)
    try:
        db.flush()
        proforma.numero = f"PROF-{proforma.id:08d}"
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ErrorNegocio(
            "No se pudo registrar la proforma por un conflicto con los datos.",
            409,
        ) from exc

    return cargar_proforma(db, proforma.id)


@router.get(
    "",
    response_model=list[ProformaOut],
    summary="Lista las proformas guardadas",
)
def listar_proformas(
    desde: Optional[date] = Query(default=None),
    hasta: Optional[date] = Query(default=None),
    estado: Optional[str] = Query(
        default=None, description="vigente o convertida."
    ),
    cliente: Optional[str] = Query(default=None),
    limite: int = Query(default=50, ge=1, le=500),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[Proforma]:
    from ..utils import fin_dia, inicio_dia

    if desde and hasta and desde > hasta:
        raise ErrorNegocio("La fecha inicial no puede ser mayor que la final.", 422)
    if estado is not None and estado not in ("vigente", "convertida"):
        raise ErrorNegocio(
            "El estado de la proforma solo puede ser 'vigente' o 'convertida'.",
            422,
        )

    consulta = select(Proforma)
    if desde:
        consulta = consulta.where(Proforma.fecha >= inicio_dia(desde))
    if hasta:
        consulta = consulta.where(Proforma.fecha < fin_dia(hasta))
    if estado:
        consulta = consulta.where(Proforma.estado == estado)
    if cliente and cliente.strip():
        consulta = consulta.where(
            Proforma.cliente_nombre.ilike(f"%{cliente.strip()}%")
        )

    consulta = (
        consulta.order_by(Proforma.fecha.desc(), Proforma.id.desc())
        .offset(desplazamiento)
        .limit(limite)
    )
    return list(db.scalars(consulta).all())


@router.get(
    "/{proforma_id}",
    response_model=ProformaOut,
    summary="Consulta una proforma",
)
def obtener_proforma(
    proforma_id: int, db: Session = Depends(get_db)
) -> Proforma:
    return cargar_proforma(db, proforma_id)


@router.post(
    "/{proforma_id}/convertir",
    response_model=ConversionProformaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Convierte una proforma en venta",
    description=(
        "Registra la venta con los precios vigentes del día, aplica las mismas "
        "cantidades y descuenta el inventario. Valida el stock con las mismas "
        "reglas que una venta normal y marca la proforma como convertida."
    ),
    responses={
        404: {"description": "No existe la proforma o un producto."},
        409: {
            "description": "La proforma ya fue convertida, un producto está inactivo o falta stock."
        },
    },
)
def convertir_proforma(
    proforma_id: int,
    datos: Optional[ProformaConversionIn] = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
) -> ConversionProformaOut:
    datos = datos or ProformaConversionIn()

    proforma = db.scalars(
        select(Proforma)
        .where(Proforma.id == proforma_id)
        .with_for_update()
    ).one_or_none()
    if proforma is None:
        raise ErrorNegocio("No se encontró la proforma.", 404)
    if proforma.estado == "convertida":
        raise ErrorNegocio(
            f"La proforma ya fue convertida en la venta {proforma.venta_id}.",
            409,
        )

    tipo_documento = datos.tipo_documento or proforma.tipo_documento
    descuento = (
        datos.descuento_porcentaje
        if datos.descuento_porcentaje is not None
        else a_decimal(proforma.descuento_porcentaje)
    )

    items = [
        ItemSolicitado(
            producto_id=item.producto_id,
            cantidad=item.cantidad,
            precio_unitario=None,
        )
        for item in proforma.items
    ]

    try:
        venta = registrar_venta(
            db,
            tipo_documento=tipo_documento,
            cliente_nombre=proforma.cliente_nombre,
            cliente_identificacion=proforma.cliente_identificacion,
            cliente_telefono=proforma.cliente_telefono,
            cliente_direccion=proforma.cliente_direccion,
            descuento_porcentaje=descuento,
            items=items,
            fecha=None,
            permitir_prestamo=datos.permitir_prestamo,
            amigo_prestamo=datos.amigo_prestamo,
            usuario_id=usuario.id,
            commit=False,
        )
        proforma.estado = "convertida"
        proforma.venta_id = venta.id
        db.commit()
    except ErrorNegocio:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise ErrorNegocio(
            "No se pudo convertir la proforma por un conflicto con los datos.",
            409,
        ) from exc
    except Exception:
        db.rollback()
        raise

    venta_cargada = cargar_venta(db, venta.id)
    proforma_cargada = cargar_proforma(db, proforma.id)
    return ConversionProformaOut(
        venta=VentaOut.model_validate(venta_cargada),
        proforma=ProformaOut.model_validate(proforma_cargada),
    )
