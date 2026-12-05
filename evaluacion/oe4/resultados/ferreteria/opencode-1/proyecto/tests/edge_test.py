"""Pruebas adicionales de reglas de negocio y códigos 4xx.

Se ejecutan contra una API con datos (por ejemplo, después de smoke_test.py).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import date

BASE = os.getenv("BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def request(method, path, data=None, token=None, expected=None):
    body = None if data is None else json.dumps(data).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=body, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req) as response:
            status = response.status
            content = response.read()
    except urllib.error.HTTPError as error:
        status = error.code
        content = error.read()
    if expected is not None and status != expected:
        raise AssertionError(
            f"{method} {path}: esperaba {expected}, obtuve {status}: "
            f"{content.decode('utf-8', 'replace')[:600]}"
        )
    return status, (json.loads(content) if content else None)


def check(condicion, mensaje):
    if not condicion:
        raise AssertionError(mensaje)
    print(f"  OK  {mensaje}")


token = request(
    "POST",
    "/auth/login",
    {"email": "dueno@ferreteria.com", "password": "clave-segura"},
)[1]["access_token"]

print("Pruebas de errores controlados")

# Identificación y teléfono numéricos se aceptan y se guardan como texto.
status, venta_numerica = request(
    "POST",
    "/ventas",
    {
        "tipo_documento": "nota_venta",
        "cliente_nombre": "Cliente numérico",
        "cliente_identificacion": 1712345678,
        "cliente_telefono": 991234567,
        "items": [{"producto_id": 4, "cantidad": 0.5}],
    },
    token=token,
    expected=201,
)
check(
    venta_numerica["cliente_identificacion"] == "1712345678"
    and venta_numerica["cliente_telefono"] == "991234567",
    "identificación y teléfono numéricos se guardan como texto",
)

status, _ = request("GET", "/productos", token="token-invalido", expected=401)
check(status == 401, "token inválido responde 401")

status, _ = request("GET", "/productos/999999", token=token, expected=404)
check(status == 404, "producto inexistente responde 404")

status, _ = request(
    "POST",
    "/ventas",
    {
        "tipo_documento": "factura",
        "cliente_nombre": "Cliente",
        "items": [{"producto_id": 999999, "cantidad": 1}],
    },
    token=token,
    expected=404,
)
check(status == 404, "venta con producto inexistente responde 404")

status, _ = request(
    "POST",
    "/ventas",
    {
        "tipo_documento": "factura",
        "cliente_nombre": "Cliente",
        "items": [
            {"producto_id": 1, "cantidad": 1},
            {"producto_id": 1, "cantidad": 2},
        ],
    },
    token=token,
    expected=422,
)
check(status == 422, "producto repetido en venta responde 422")

status, _ = request(
    "POST",
    "/ventas",
    {
        "tipo_documento": "factura",
        "cliente_nombre": "Cliente",
        "items": [{"producto_id": 1, "cantidad": 1, "precio_unitario": 0}],
    },
    token=token,
    expected=422,
)
check(status == 422, "precio cero responde 422")

status, _ = request(
    "POST",
    "/ventas",
    {
        "tipo_documento": "factura",
        "cliente_nombre": "   ",
        "items": [{"producto_id": 1, "cantidad": 1}],
    },
    token=token,
    expected=422,
)
check(status == 422, "cliente vacío responde 422")

status, detalle = request(
    "POST",
    "/ventas",
    {
        "tipo_documento": "factura",
        "cliente_nombre": "Cliente",
        "permitir_prestamo": True,
        "items": [{"producto_id": 1, "cantidad": 100}],
    },
    token=token,
    expected=422,
)
check(status == 422, "préstamo sin nombre del amigo responde 422")

status, _ = request(
    "POST",
    "/productos",
    {
        "nombre": "Negativo",
        "precio_venta": -1,
        "precio_compra": 1,
        "iva_porcentaje": 15,
    },
    token=token,
    expected=422,
)
check(status == 422, "precio negativo responde 422")

status, _ = request(
    "PATCH", "/productos/1", {"iva_porcentaje": 10}, token=token, expected=422
)
check(status == 422, "cambio a IVA inválido responde 422")

status, _ = request(
    "POST",
    "/compras",
    {"tipo_compra": "proveedor", "items": [{"producto_id": 1, "cantidad": 1, "precio_compra_unitario": 1}]},
    token=token,
    expected=422,
)
check(status == 422, "compra sin proveedor responde 422")

status, _ = request(
    "POST",
    "/compras",
    {
        "proveedor_id": 999999,
        "items": [{"producto_id": 1, "cantidad": 1, "precio_compra_unitario": 1}],
    },
    token=token,
    expected=404,
)
check(status == 404, "compra con proveedor inexistente responde 404")

status, _ = request(
    "POST",
    "/proformas",
    {
        "cliente_nombre": "Cliente",
        "fecha_validez": "2020-01-01",
        "items": [{"producto_id": 1, "cantidad": 1}],
    },
    token=token,
    expected=422,
)
check(status == 422, "validez anterior a la fecha responde 422")

status, _ = request(
    "POST",
    "/gastos",
    {"concepto": "Prueba", "monto": 0},
    token=token,
    expected=422,
)
check(status == 422, "gasto en cero responde 422")

status, _ = request("DELETE", "/proveedores/1", token=token, expected=409)
check(status == 409, "proveedor con compras no se elimina")

status, _ = request(
    "GET", "/reportes/ultima-compra/3", token=token, expected=404
)
check(status == 404, "producto sin compras en último informe responde 404")

status, _ = request("GET", "/ventas/999999", token=token, expected=404)
check(status == 404, "venta inexistente responde 404")

status, _ = request(
    "POST",
    "/auth/registro-inicial",
    {"nombre": "X", "email": "x@x.com", "password": "clave-segura"},
    token=token,
    expected=409,
)
check(status == 409, "registro inicial repetido responde 409")

# Préstamo manual y devolución inválida
status, producto = request(
    "POST",
    "/productos",
    {
        "nombre": "Producto para préstamo",
        "precio_venta": 10,
        "precio_compra": 5,
        "cantidad_disponible": 0,
        "cantidad_minima": 0,
        "iva_porcentaje": 15,
    },
    token=token,
    expected=201,
)
prestamo = request(
    "POST",
    "/prestamos",
    {"producto_id": producto["id"], "cantidad": 5, "amigo": "Amigo"},
    token=token,
    expected=201,
)[1]
check(prestamo["cantidad_pendiente"] == 5.0, "préstamo manual suma stock")

# Se vende toda la mercadería prestada: al reponer ya no habrá existencias.
request(
    "POST",
    "/ventas",
    {
        "tipo_documento": "nota_venta",
        "cliente_nombre": "Cliente",
        "items": [{"producto_id": producto["id"], "cantidad": 5}],
    },
    token=token,
    expected=201,
)

status, _ = request(
    "POST",
    f"/prestamos/{prestamo['id']}/devolucion",
    {"cantidad": 10},
    token=token,
    expected=422,
)
check(status == 422, "devolver más de lo pendiente responde 422")

status, _ = request(
    "POST",
    f"/prestamos/{prestamo['id']}/devolucion",
    {},
    token=token,
    expected=409,
)
check(status == 409, "devolver sin stock suficiente responde 409")

# Producto inactivo no se vende ni se compra
status, producto_inactivo = request(
    "POST",
    "/productos",
    {
        "nombre": "Temporal inactivo",
        "precio_venta": 10,
        "precio_compra": 5,
        "cantidad_disponible": 1,
        "iva_porcentaje": 15,
    },
    token=token,
    expected=201,
)
request("DELETE", f"/productos/{producto_inactivo['id']}", token=token, expected=204)
status, _ = request(
    "POST",
    "/ventas",
    {
        "tipo_documento": "nota_venta",
        "cliente_nombre": "Cliente",
        "items": [{"producto_id": producto_inactivo["id"], "cantidad": 1}],
    },
    token=token,
    expected=409,
)
check(status == 409, "venta de producto inactivo responde 409")
status, _ = request(
    "POST",
    "/compras",
    {
        "proveedor_nombre": "Proveedor",
        "items": [
            {
                "producto_id": producto_inactivo["id"],
                "cantidad": 1,
                "precio_compra_unitario": 5,
            }
        ],
    },
    token=token,
    expected=409,
)
check(status == 409, "compra de producto inactivo responde 409")

# Descuento no permitido en conversión de proforma
status, proforma = request(
    "POST",
    "/proformas",
    {
        "cliente_nombre": "Cliente",
        "fecha_validez": date.today().isoformat(),
        "descuento_porcentaje": 2,
        "items": [{"producto_id": 1, "cantidad": 1}],
    },
    token=token,
    expected=201,
)
status, _ = request(
    "POST",
    f"/proformas/{proforma['id']}/convertir",
    {"descuento_porcentaje": 5},
    token=token,
    expected=422,
)
check(status == 422, "descuento inválido al convertir proforma responde 422")

print("\nTODAS LAS PRUEBAS DE ERRORES PASARON")
