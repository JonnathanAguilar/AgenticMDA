"""Generación del comprobante electrónico de factura (simulado localmente)."""

import secrets
from decimal import Decimal
from xml.etree import ElementTree as ET

from ..config import ahora_utc, settings
from ..models import Comprobante, Venta
from ..utils import a_decimal

_CODIGO_IVA = {0: "0", 5: "5", 15: "4"}


def _fecha_xml(fecha) -> str:
    return fecha.strftime("%d/%m/%Y")


def _monto(valor) -> str:
    return f"{a_decimal(valor):.2f}"


def _cant(valor) -> str:
    return f"{a_decimal(valor):.3f}"


def _solo_digitos(texto: str, largo: int) -> str:
    digitos = "".join(c for c in (texto or "") if c.isdigit())[:largo]
    return digitos.ljust(largo, "0")


def _modulo11(cadena: str) -> int:
    suma = 0
    factor = 2
    for digito in reversed(cadena):
        suma += int(digito) * factor
        factor = 2 if factor == 7 else factor + 1
    resultado = 11 - (suma % 11)
    if resultado == 11:
        return 0
    if resultado == 10:
        return 1
    return resultado


def _tipo_identificacion(identificacion: str) -> str:
    if identificacion.isdigit() and len(identificacion) == 13:
        return "04"  # RUC
    if identificacion.isdigit() and len(identificacion) == 10:
        return "05"  # Cédula
    return "07"  # Consumidor final / pasaporte


def _clave_acceso(venta: Venta) -> str:
    ruc = _solo_digitos(settings.emisor_ruc, 13)
    ambiente = (settings.emisor_ambiente or "1")[:1]
    secuencial = f"{venta.id:09d}"
    codigo_numerico = f"{secrets.randbelow(100_000_000):08d}"
    base = (
        venta.fecha.strftime("%d%m%Y")
        + "01"
        + ruc
        + ambiente
        + "001001"
        + secuencial
        + codigo_numerico
        + "1"
    )
    return base + str(_modulo11(base))


def _xml(venta: Venta, clave_acceso: str) -> str:
    factura = ET.Element("factura", {"id": "comprobante", "version": "1.1.0"})

    info_tributaria = ET.SubElement(factura, "infoTributaria")
    ET.SubElement(info_tributaria, "ambiente").text = (
        settings.emisor_ambiente or "1"
    )[:1]
    ET.SubElement(info_tributaria, "tipoEmision").text = "1"
    ET.SubElement(info_tributaria, "razonSocial").text = settings.emisor_razon_social
    ET.SubElement(info_tributaria, "ruc").text = _solo_digitos(settings.emisor_ruc, 13)
    ET.SubElement(info_tributaria, "claveAcceso").text = clave_acceso
    ET.SubElement(info_tributaria, "codDoc").text = "01"
    ET.SubElement(info_tributaria, "estab").text = "001"
    ET.SubElement(info_tributaria, "ptoEmi").text = "001"
    ET.SubElement(info_tributaria, "secuencial").text = f"{venta.id:09d}"
    ET.SubElement(info_tributaria, "dirMatriz").text = settings.emisor_direccion

    info_factura = ET.SubElement(factura, "infoFactura")
    ET.SubElement(info_factura, "fechaEmision").text = _fecha_xml(venta.fecha)
    ET.SubElement(info_factura, "dirEstablecimiento").text = settings.emisor_direccion
    ET.SubElement(info_factura, "obligadoContabilidad").text = "NO"
    ET.SubElement(info_factura, "tipoIdentificacionComprador").text = (
        _tipo_identificacion(venta.cliente_identificacion)
    )
    ET.SubElement(info_factura, "razonSocialComprador").text = venta.cliente_nombre
    ET.SubElement(info_factura, "identificacionComprador").text = (
        venta.cliente_identificacion
    )
    ET.SubElement(info_factura, "totalSinImpuestos").text = _monto(venta.base_imponible)
    ET.SubElement(info_factura, "totalDescuento").text = _monto(venta.descuento_monto)

    totales = ET.SubElement(info_factura, "totalConImpuestos")
    grupos: dict[int, list[Decimal]] = {}
    for item in venta.items:
        base, valor = grupos.setdefault(item.iva_porcentaje, [Decimal("0"), Decimal("0")])
        grupos[item.iva_porcentaje][0] = base + a_decimal(item.base_imponible)
        grupos[item.iva_porcentaje][1] = valor + a_decimal(item.iva)
    for porcentaje in sorted(grupos):
        base, valor = grupos[porcentaje]
        total_impuesto = ET.SubElement(totales, "totalImpuesto")
        ET.SubElement(total_impuesto, "codigo").text = "2"
        ET.SubElement(total_impuesto, "codigoPorcentaje").text = _CODIGO_IVA.get(
            porcentaje, "0"
        )
        ET.SubElement(total_impuesto, "baseImponible").text = _monto(base)
        ET.SubElement(total_impuesto, "valor").text = _monto(valor)

    ET.SubElement(info_factura, "propina").text = "0.00"
    ET.SubElement(info_factura, "importeTotal").text = _monto(venta.total)
    ET.SubElement(info_factura, "moneda").text = "DOLAR"

    pagos = ET.SubElement(info_factura, "pagos")
    pago = ET.SubElement(pagos, "pago")
    ET.SubElement(pago, "formaPago").text = "01"
    ET.SubElement(pago, "total").text = _monto(venta.total)

    detalles = ET.SubElement(factura, "detalles")
    for item in venta.items:
        detalle = ET.SubElement(detalles, "detalle")
        ET.SubElement(detalle, "codigoPrincipal").text = str(item.producto_id)
        ET.SubElement(detalle, "codigoAuxiliar").text = str(item.producto_id)
        ET.SubElement(detalle, "descripcion").text = item.nombre_producto
        ET.SubElement(detalle, "cantidad").text = _cant(item.cantidad)
        ET.SubElement(detalle, "precioUnitario").text = _monto(item.precio_unitario)
        ET.SubElement(detalle, "descuento").text = _monto(item.descuento)
        ET.SubElement(detalle, "precioTotalSinImpuesto").text = _monto(
            item.base_imponible
        )
        impuestos = ET.SubElement(detalle, "impuestos")
        impuesto = ET.SubElement(impuestos, "impuesto")
        ET.SubElement(impuesto, "codigo").text = "2"
        ET.SubElement(impuesto, "codigoPorcentaje").text = _CODIGO_IVA.get(
            item.iva_porcentaje, "0"
        )
        ET.SubElement(impuesto, "tarifa").text = f"{item.iva_porcentaje:.2f}"
        ET.SubElement(impuesto, "baseImponible").text = _monto(item.base_imponible)
        ET.SubElement(impuesto, "valor").text = _monto(item.iva)

    info_adicional = ET.SubElement(factura, "infoAdicional")
    if venta.cliente_direccion:
        campo = ET.SubElement(info_adicional, "campoAdicional", {"nombre": "Direccion"})
        campo.text = venta.cliente_direccion
    if venta.cliente_telefono:
        campo = ET.SubElement(info_adicional, "campoAdicional", {"nombre": "Telefono"})
        campo.text = venta.cliente_telefono

    ET.indent(factura, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(
        factura, encoding="unicode"
    )


def generar_comprobante(venta: Venta) -> Comprobante:
    clave = _clave_acceso(venta)
    return Comprobante(
        venta_id=venta.id,
        numero=venta.numero or "",
        clave_acceso=clave,
        tipo="FACTURA_ELECTRONICA",
        estado="AUTORIZADO",
        fecha_emision=venta.fecha,
        xml=_xml(venta, clave),
        creado_en=ahora_utc(),
    )
