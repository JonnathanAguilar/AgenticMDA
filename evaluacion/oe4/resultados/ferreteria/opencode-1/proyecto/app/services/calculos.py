"""Cálculo de líneas, descuentos e IVA de ventas y proformas."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from ..errors import ErrorNegocio
from ..models import Producto
from ..schemas import TipoDocumento
from ..utils import MAXIMO_MONTO, a_decimal, cantidad as a_cantidad, dinero


@dataclass
class ItemSolicitado:
    producto_id: int
    cantidad: Decimal
    precio_unitario: Optional[Decimal] = None


@dataclass
class LineaCalculada:
    producto: Producto
    cantidad: Decimal
    precio_unitario: Decimal
    iva_porcentaje: Decimal
    subtotal: Decimal
    descuento_monto: Decimal
    base_imponible: Decimal
    iva_monto: Decimal
    total: Decimal


@dataclass
class TotalesCalculados:
    lineas: list[LineaCalculada]
    subtotal: Decimal
    descuento_monto: Decimal
    base_imponible: Decimal
    iva_monto: Decimal
    total: Decimal


def validar_descuento_negocio(porcentaje: Decimal) -> Decimal:
    pct = a_decimal(porcentaje)
    if pct not in (Decimal("0"), Decimal("2"), Decimal("3")):
        raise ErrorNegocio(
            "El descuento solo puede ser 0 %, 2 % o 3 %. No se aplican otros porcentajes.",
            422,
        )
    return pct


def calcular_totales(
    items: list[ItemSolicitado],
    productos: dict[int, Producto],
    tipo_documento: TipoDocumento,
    descuento_porcentaje: Decimal,
) -> TotalesCalculados:
    """Calcula el desglose de una venta o proforma.

    El descuento se aplica sobre el valor de cada línea, antes del IVA. En las
    notas de venta no se suma IVA. En las facturas se aplica el porcentaje de
    IVA propio de cada producto.
    """
    if not items:
        raise ErrorNegocio("Debe incluir al menos un producto.", 422)
    if tipo_documento not in ("factura", "nota_venta"):
        raise ErrorNegocio(
            "El tipo de documento debe ser 'factura' o 'nota_venta'.", 422
        )

    pct = validar_descuento_negocio(descuento_porcentaje)
    lineas: list[LineaCalculada] = []

    for item in items:
        producto = productos.get(item.producto_id)
        if producto is None:
            raise ErrorNegocio(
                f"No existe el producto con id {item.producto_id}.", 404
            )

        cant = a_cantidad(item.cantidad)
        if cant <= 0:
            raise ErrorNegocio(
                f"La cantidad de '{producto.nombre}' debe ser mayor que cero.", 422
            )

        precio = dinero(
            item.precio_unitario
            if item.precio_unitario is not None
            else producto.precio_venta
        )
        if precio <= 0:
            raise ErrorNegocio(
                f"El producto '{producto.nombre}' no tiene un precio de venta válido.",
                422,
            )

        iva_pct = a_decimal(producto.iva_porcentaje)

        bruto = dinero(cant * precio)
        if bruto > MAXIMO_MONTO:
            raise ErrorNegocio(
                f"El importe de la línea '{producto.nombre}' excede el máximo permitido.",
                422,
            )
        descuento = dinero(bruto * pct / Decimal("100"))
        base = dinero(bruto - descuento)
        if tipo_documento == "factura":
            iva = dinero(base * iva_pct / Decimal("100"))
        else:
            iva = Decimal("0.00")
        total_linea = dinero(base + iva)

        lineas.append(
            LineaCalculada(
                producto=producto,
                cantidad=cant,
                precio_unitario=precio,
                iva_porcentaje=iva_pct,
                subtotal=bruto,
                descuento_monto=descuento,
                base_imponible=base,
                iva_monto=iva,
                total=total_linea,
            )
        )

    subtotal = dinero(sum((linea.subtotal for linea in lineas), Decimal("0")))
    descuento_monto = dinero(
        sum((linea.descuento_monto for linea in lineas), Decimal("0"))
    )
    base_imponible = dinero(
        sum((linea.base_imponible for linea in lineas), Decimal("0"))
    )
    iva_monto = dinero(sum((linea.iva_monto for linea in lineas), Decimal("0")))
    total = dinero(sum((linea.total for linea in lineas), Decimal("0")))

    if total > MAXIMO_MONTO:
        raise ErrorNegocio(
            "El importe total de la operación excede el máximo permitido.", 422
        )

    return TotalesCalculados(
        lineas=lineas,
        subtotal=subtotal,
        descuento_monto=descuento_monto,
        base_imponible=base_imponible,
        iva_monto=iva_monto,
        total=total,
    )
