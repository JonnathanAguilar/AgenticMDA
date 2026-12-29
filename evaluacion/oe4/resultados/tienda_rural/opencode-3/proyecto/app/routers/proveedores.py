"""Gestión de proveedores."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import usuario_actual
from ..models import Compra, Proveedor
from ..schemas import ProveedorIn, ProveedorOut, ProveedorUpdate

router = APIRouter(
    prefix="/proveedores",
    tags=["Proveedores"],
    dependencies=[Depends(usuario_actual)],
)


def _obtener(db: Session, proveedor_id: int) -> Proveedor:
    proveedor = db.get(Proveedor, proveedor_id)
    if proveedor is None:
        raise HTTPException(status_code=404, detail="El proveedor no existe.")
    return proveedor


@router.get("", response_model=list[ProveedorOut], summary="Listar proveedores")
def listar_proveedores(
    buscar: str | None = Query(default=None, description="Busca por nombre, documento o celular."),
    limite: int = Query(default=100, ge=1, le=500),
    desplazamiento: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[ProveedorOut]:
    consulta = select(Proveedor)
    if buscar:
        patron = f"%{buscar.strip()}%"
        consulta = consulta.where(
            or_(
                Proveedor.nombre.ilike(patron),
                Proveedor.documento.ilike(patron),
                Proveedor.celular.ilike(patron),
            )
        )
    consulta = consulta.order_by(Proveedor.nombre).offset(desplazamiento).limit(limite)
    return [ProveedorOut.model_validate(p) for p in db.scalars(consulta).all()]


@router.post(
    "",
    response_model=ProveedorOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un proveedor",
    description=(
        "Registra nombre, RUC de 13 dígitos o cédula de 10 dígitos, y celular de 10 dígitos. "
        "Puede enviar el documento en el campo `documento`, `ruc` o `cedula`."
    ),
)
def crear_proveedor(datos: ProveedorIn, db: Session = Depends(get_db)) -> ProveedorOut:
    assert datos.documento is not None
    existente = db.scalar(
        select(Proveedor).where(Proveedor.documento == datos.documento)
    )
    if existente is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un proveedor registrado con ese documento.",
        )
    proveedor = Proveedor(
        nombre=datos.nombre, documento=datos.documento, celular=datos.celular
    )
    db.add(proveedor)
    db.commit()
    db.refresh(proveedor)
    return ProveedorOut.model_validate(proveedor)


@router.get("/{proveedor_id}", response_model=ProveedorOut, summary="Ver un proveedor")
def ver_proveedor(proveedor_id: int, db: Session = Depends(get_db)) -> ProveedorOut:
    return ProveedorOut.model_validate(_obtener(db, proveedor_id))


@router.patch(
    "/{proveedor_id}", response_model=ProveedorOut, summary="Actualizar un proveedor"
)
def actualizar_proveedor(
    proveedor_id: int, datos: ProveedorUpdate, db: Session = Depends(get_db)
) -> ProveedorOut:
    proveedor = _obtener(db, proveedor_id)
    cambios = datos.model_dump(exclude_unset=True)

    nuevo_documento = datos.documento
    cambios.pop("documento", None)
    cambios.pop("ruc", None)
    cambios.pop("cedula", None)
    if nuevo_documento:
        if len(nuevo_documento) not in (10, 13):
            raise HTTPException(
                status_code=422,
                detail="El documento debe ser una cédula de 10 dígitos o un RUC de 13 dígitos.",
            )
        duplicado = db.scalar(
            select(Proveedor).where(
                Proveedor.documento == nuevo_documento,
                Proveedor.id != proveedor_id,
            )
        )
        if duplicado is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ya existe otro proveedor con ese documento.",
            )
        proveedor.documento = nuevo_documento

    if "nombre" in cambios and cambios["nombre"] is not None:
        proveedor.nombre = cambios["nombre"]
    if "celular" in cambios and cambios["celular"] is not None:
        proveedor.celular = cambios["celular"]
    db.commit()
    db.refresh(proveedor)
    return ProveedorOut.model_validate(proveedor)


@router.delete(
    "/{proveedor_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar un proveedor sin compras",
)
def eliminar_proveedor(proveedor_id: int, db: Session = Depends(get_db)) -> None:
    proveedor = _obtener(db, proveedor_id)
    compras = db.scalar(
        select(func.count(Compra.id)).where(Compra.proveedor_id == proveedor_id)
    ) or 0
    if compras > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "No se puede eliminar el proveedor porque tiene compras registradas. "
                "Mantenga el historial."
            ),
        )
    for producto in list(proveedor.productos):
        proveedor.productos.remove(producto)
    db.delete(proveedor)
    db.commit()
