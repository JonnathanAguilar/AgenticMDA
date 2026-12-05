"""Numeración y comprobantes electrónicos (simulados) de las facturas."""

from __future__ import annotations

from datetime import datetime
from xml.sax.saxutils import escape

from ..config import ajustes
from ..models import Venta
from ..utils import a_decimal, dinero

TIPO_COMPROBANTE_FACTURA = "01"


def _ruc_limpio() -> str:
    digitos = "".join(c for c in ajustes.empresa_ruc if c.isdigit())
    return digitos.ljust(13, "0")[:13]


def _digito_verificador(base48: str) -> str:
    """Dígito verificador módulo 11 usado en la clave de acceso del SRI."""
    pesos = [2, 3, 4, 5, 6, 7]
    suma = 0
    for indice, caracter in enumerate(reversed(base48)):
        suma += int(caracter) * pesos[indice % 6]
    resultado = 11 - (suma % 11)
    if resultado == 11:
        return "0"
    if resultado == 10:
        return "1"
    return str(resultado)


def generar_clave_acceso(venta_id: int, fecha: datetime) -> str:
    """Genera una clave de acceso de 49 dígitos con la estructura del SRI.

    El ambiente "1" corresponde a pruebas, porque la emisión electrónica se
    simula dentro del sistema. La integración real se hace con un proveedor
    autorizado.
    """
    secuencial = f"{venta_id:09d}"
    codigo_numerico = f"{venta_id % 100_000_000:08d}"
    base = (
        fecha.strftime("%d%m%Y")
        + TIPO_COMPROBANTE_FACTURA
        + _ruc_limpio()
        + "1"
        + "001001"
        + secuencial
        + codigo_numerico
        + "1"
    )
    return base + _digito_verificador(base)


def asignar_numeracion(venta: Venta) -> None:
    if venta.tipo_documento == "factura":
        venta.numero_comprobante = f"001-001-{venta.id:09d}"
        venta.clave_acceso = generar_clave_acceso(venta.id, venta.fecha)
        venta.estado_comprobante = "emitido"
    else:
        venta.numero_comprobante = f"NV-{venta.id:08d}"
        venta.estado_comprobante = "no_aplica"


def _tipo_identificacion(identificacion: str | None) -> str:
    if not identificacion:
        return "07"
    limpia = identificacion.strip()
    if len(limpia) == 13:
        return "04"
    if len(limpia) == 10:
        return "05"
    return "07"


def _codigo_porcentaje(iva: int) -> str:
    return {15: "4", 5: "5", 0: "0"}.get(iva, "0")


def generar_xml(venta: Venta) -> str:
    """Genera el XML del comprobante electrónico simulado."""
    cliente = escape(venta.cliente_nombre or "")
    identificacion = escape(venta.cliente_identificacion or "9999999999999")
    direccion = escape(ajustes.empresa_direccion)
    razon_social = escape(ajustes.empresa_nombre)
    ruc = _ruc_limpio()
    numero = venta.numero_comprobante or ""
    clave = venta.clave_acceso or ""
    fecha = venta.fecha.strftime("%d/%m/%Y")

    partes: list[str] = []
    partes.append('<?xml version="1.0" encoding="UTF-8"?>')
    partes.append('<factura id="comprobante" version="1.1.0">')
    partes.append("  <infoTributaria>")
    partes.append("    <ambiente>1</ambiente>")
    partes.append("    <tipoEmision>1</tipoEmision>")
    partes.append(f"    <razonSocial>{razon_social}</razonSocial>")
    partes.append(f"    <ruc>{ruc}</ruc>")
    partes.append(f"    <claveAcceso>{clave}</claveAcceso>")
    partes.append("    <codDoc>01</codDoc>")
    partes.append("    <estab>001</estab>")
    partes.append("    <ptoEmi>001</ptoEmi>")
    partes.append(f"    <secuencial>{venta.id:09d}</secuencial>")
    partes.append(f"    <dirMatriz>{direccion}</dirMatriz>")
    partes.append("  </infoTributaria>")
    partes.append("  <infoFactura>")
    partes.append(f"    <fechaEmision>{fecha}</fechaEmision>")
    partes.append(
        f"    <obligadoContabilidad>{escape(ajustes.empresa_obligado_contabilidad)}</obligadoContabilidad>"
    )
    partes.append(
        f"    <tipoIdentificacionComprador>{_tipo_identificacion(venta.cliente_identificacion)}</tipoIdentificacionComprador>"
    )
    partes.append(f"    <razonSocialComprador>{cliente}</razonSocialComprador>")
    partes.append(
        f"    <identificacionComprador>{identificacion}</identificacionComprador>"
    )
    partes.append(
        f"    <totalSinImpuestos>{dinero(venta.base_imponible):.2f}</totalSinImpuestos>"
    )
    partes.append(
        f"    <totalDescuento>{dinero(venta.descuento_monto):.2f}</totalDescuento>"
    )
    partes.append("    <totalConImpuestos>")

    # Agrupa las bases y el IVA por porcentaje.
    grupos: dict[int, list] = {}
    for item in venta.items:
        tasa = int(dinero(item.iva_porcentaje))
        base, iva = grupos.setdefault(
            tasa, [dinero(0), dinero(0)]
        )
        grupos[tasa] = [
            dinero(base + dinero(item.base_imponible)),
            dinero(iva + dinero(item.iva_monto)),
        ]
    if not grupos:
        grupos[0] = [dinero(0), dinero(0)]

    for tasa in sorted(grupos.keys(), reverse=True):
        base, iva = grupos[tasa]
        partes.append("      <totalImpuesto>")
        partes.append("        <codigo>2</codigo>")
        partes.append(
            f"        <codigoPorcentaje>{_codigo_porcentaje(tasa)}</codigoPorcentaje>"
        )
        partes.append(f"        <baseImponible>{base:.2f}</baseImponible>")
        partes.append(f"        <tarifa>{tasa}</tarifa>")
        partes.append(f"        <valor>{iva:.2f}</valor>")
        partes.append("      </totalImpuesto>")

    partes.append("    </totalConImpuestos>")
    partes.append("    <propina>0.00</propina>")
    partes.append(f"    <importeTotal>{dinero(venta.total):.2f}</importeTotal>")
    partes.append("    <moneda>DOLAR</moneda>")
    partes.append("  </infoFactura>")
    partes.append("  <detalles>")

    for item in venta.items:
        partes.append("    <detalle>")
        partes.append(f"      <codigoPrincipal>{item.producto_id:05d}</codigoPrincipal>")
        partes.append(
            f"      <descripcion>{escape(item.producto_nombre)}</descripcion>"
        )
        partes.append(f"      <cantidad>{a_decimal(item.cantidad):.3f}</cantidad>")
        partes.append(
            f"      <precioUnitario>{dinero(item.precio_unitario):.2f}</precioUnitario>"
        )
        partes.append(f"      <descuento>{dinero(item.descuento_monto):.2f}</descuento>")
        partes.append(
            f"      <precioTotalSinImpuesto>{dinero(item.base_imponible):.2f}</precioTotalSinImpuesto>"
        )
        partes.append("      <impuestos>")
        partes.append("        <impuesto>")
        partes.append("          <codigo>2</codigo>")
        partes.append(
            f"          <codigoPorcentaje>{_codigo_porcentaje(int(dinero(item.iva_porcentaje)))}</codigoPorcentaje>"
        )
        partes.append(
            f"          <tarifa>{int(dinero(item.iva_porcentaje))}</tarifa>"
        )
        partes.append(
            f"          <baseImponible>{dinero(item.base_imponible):.2f}</baseImponible>"
        )
        partes.append(f"          <valor>{dinero(item.iva_monto):.2f}</valor>")
        partes.append("        </impuesto>")
        partes.append("      </impuestos>")
        partes.append("    </detalle>")

    partes.append("  </detalles>")
    partes.append("  <infoAdicional>")
    partes.append(
        '    <campoAdicional nombre="Nota">'
        "Comprobante generado por el sistema interno del negocio. "
        "La emisión electrónica ante el SRI se realiza mediante un proveedor autorizado."
        "</campoAdicional>"
    )
    partes.append("  </infoAdicional>")
    partes.append("</factura>")
    return "\n".join(partes)
