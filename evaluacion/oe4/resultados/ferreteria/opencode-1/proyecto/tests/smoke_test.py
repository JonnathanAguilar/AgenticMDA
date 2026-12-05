"""Prueba de humo de la API de la ferretería.

Uso:
    python tests/smoke_test.py

Requiere una base de datos vacía (la primera cuenta se crea en la prueba) y
la API levantada con `docker compose up`. La URL se puede cambiar con la
variable de entorno BASE_URL (por defecto http://127.0.0.1:8000).
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta
from decimal import Decimal

BASE = os.getenv("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
TOKEN = None


def request(method, path, data=None, token=None, expected=200, raw=False):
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
    if status != expected:
        raise AssertionError(
            f"{method} {path}: esperaba {expected}, obtuve {status}: "
            f"{content.decode('utf-8', 'replace')[:800]}"
        )
    if raw:
        return content
    if not content:
        return None
    return json.loads(content)


def check(condicion, mensaje):
    if not condicion:
        raise AssertionError(mensaje)
    print(f"  OK  {mensaje}")


def dec(valor):
    return Decimal(str(valor)).quantize(Decimal("0.01"))


print(f"Probando {BASE}")

# ---------------------------------------------------------------------------
print("\n[1] Arranque y autenticación")
assert request("GET", "/health")["estado"] == "ok"
estado = request("GET", "/auth/estado")
check(estado["requiere_registro_inicial"] is True, "base vacía pide registro inicial")

registro = request(
    "POST",
    "/auth/registro-inicial",
    {
        "nombre": "Dueño del local",
        "email": "dueno@ferreteria.com",
        "password": "clave-segura",
    },
    expected=201,
)
TOKEN = registro["access_token"]
check(registro["usuario"]["email"] == "dueno@ferreteria.com", "primera cuenta creada")
check(request("GET", "/auth/me", token=TOKEN)["nombre"] == "Dueño del local", "token válido")

request(
    "POST",
    "/auth/registro-inicial",
    {"nombre": "Otro", "email": "otro@x.com", "password": "clave-segura"},
    expected=409,
)
hijo = request(
    "POST",
    "/auth/usuarios",
    {"nombre": "Hijo", "email": "hijo@ferreteria.com", "password": "clave-segura"},
    token=TOKEN,
    expected=201,
)
check(hijo["email"] == "hijo@ferreteria.com", "cuenta adicional creada")
login = request(
    "POST",
    "/auth/login",
    {"email": "hijo@ferreteria.com", "password": "clave-segura"},
)
check(login["access_token"], "inicio de sesión del hijo")
request("POST", "/auth/login", {"email": "dueno@ferreteria.com", "password": "mala"}, expected=401)
request("GET", "/productos", expected=401)
check(True, "sin token responde 401")

# ---------------------------------------------------------------------------
print("\n[2] Proveedores y productos")
proveedor = request(
    "POST",
    "/proveedores",
    {"nombre": "Distribuidora El Constructor"},
    token=TOKEN,
    expected=201,
)
request("POST", "/proveedores", {"nombre": "distribuidora el constructor"}, token=TOKEN, expected=409)

pintura = request(
    "POST",
    "/productos",
    {
        "nombre": "Pintura blanca 1 galón",
        "unidad_medida": "galon",
        "precio_venta": 28.50,
        "precio_compra": 21.00,
        "cantidad_disponible": 10,
        "cantidad_minima": 3,
        "iva_porcentaje": 15,
    },
    token=TOKEN,
    expected=201,
)
cable = request(
    "POST",
    "/productos",
    {
        "nombre": "Cable THHN #12",
        "unidad_medida": "metro",
        "precio_venta": 1.20,
        "precio_compra": 0.80,
        "cantidad_disponible": 100,
        "cantidad_minima": 20,
        "iva_porcentaje": 15,
    },
    token=TOKEN,
    expected=201,
)
arena = request(
    "POST",
    "/productos",
    {
        "nombre": "Arena gruesa",
        "unidad_medida": "volquetada",
        "precio_venta": 120.00,
        "precio_compra": 90.00,
        "cantidad_disponible": 5,
        "cantidad_minima": 1,
        "iva_porcentaje": 0,
    },
    token=TOKEN,
    expected=201,
)
tubo = request(
    "POST",
    "/productos",
    {
        "nombre": "Tubo PVC 1/2 pulgada",
        "unidad_medida": "unidad",
        "precio_venta": 2.50,
        "precio_compra": 1.80,
        "cantidad_disponible": 4,
        "cantidad_minima": 5,
        "iva_porcentaje": 5,
    },
    token=TOKEN,
    expected=201,
)
check(pintura["iva_porcentaje"] == 15.0, "producto con IVA 15 %")
check(tubo["bajo_minimo"] is True, "tubo bajo el mínimo")
request(
    "POST",
    "/productos",
    {
        "nombre": "Producto malo",
        "precio_venta": 1,
        "precio_compra": 1,
        "iva_porcentaje": 10,
    },
    token=TOKEN,
    expected=422,
)
check(True, "IVA distinto de 0/5/15 rechazado con 422")

# ---------------------------------------------------------------------------
print("\n[3] Venta con factura, descuento del 2 % e IVA por producto")
venta1 = request(
    "POST",
    "/ventas",
    {
        "tipo_documento": "factura",
        "cliente_nombre": "María Pérez",
        "cliente_identificacion": "1712345678",
        "cliente_telefono": "0991234567",
        "cliente_direccion": "Av. Principal 123",
        "descuento_porcentaje": 2,
        "items": [
            {"producto_id": pintura["id"], "cantidad": 2},
            {"producto_id": cable["id"], "cantidad": 5.5},
        ],
    },
    token=TOKEN,
    expected=201,
)
check(dec(venta1["subtotal"]) == Decimal("63.60"), "subtotal factura = 63.60")
check(dec(venta1["descuento_monto"]) == Decimal("1.27"), "descuento 2 % = 1.27")
check(dec(venta1["base_imponible"]) == Decimal("62.33"), "base antes de IVA = 62.33")
check(dec(venta1["iva_monto"]) == Decimal("9.35"), "IVA = 9.35")
check(dec(venta1["total"]) == Decimal("71.68"), "total factura = 71.68")
check(venta1["numero_comprobante"].startswith("001-001-"), "numeración de factura")
check(len(venta1["clave_acceso"]) == 49, "clave de acceso de 49 dígitos")
check(venta1["estado_comprobante"] == "emitido", "comprobante emitido")

producto = request("GET", f"/productos/{pintura['id']}", token=TOKEN)
check(producto["cantidad_disponible"] == 8.0, "inventario de pintura descontado")

comprobante = request("GET", f"/ventas/{venta1['id']}/comprobante", token=TOKEN)
check("<factura" in comprobante["xml"], "XML del comprobante generado")
xml = request(
    "GET", f"/ventas/{venta1['id']}/comprobante.xml", token=TOKEN, raw=True
).decode("utf-8")
check(comprobante["clave_acceso"] in xml, "clave de acceso dentro del XML")

# ---------------------------------------------------------------------------
print("\n[4] Nota de venta sin IVA y descuento del 3 %")
venta2 = request(
    "POST",
    "/ventas",
    {
        "tipo_documento": "nota_venta",
        "cliente_nombre": "Cliente del barrio",
        "cliente_identificacion": "0912345678",
        "descuento_porcentaje": 3,
        "items": [{"producto_id": arena["id"], "cantidad": 1}],
    },
    token=TOKEN,
    expected=201,
)
check(dec(venta2["subtotal"]) == Decimal("120.00"), "subtotal nota = 120.00")
check(dec(venta2["descuento_monto"]) == Decimal("3.60"), "descuento 3 % = 3.60")
check(dec(venta2["iva_monto"]) == Decimal("0.00"), "nota de venta no cobra IVA")
check(dec(venta2["total"]) == Decimal("116.40"), "total nota = 116.40")
check(venta2["numero_comprobante"].startswith("NV-"), "serie interna para notas")
request("GET", f"/ventas/{venta2['id']}/comprobante", token=TOKEN, expected=409)
check(True, "nota de venta no genera comprobante electrónico")

# ---------------------------------------------------------------------------
print("\n[5] Descuento inválido y stock insuficiente")
request(
    "POST",
    "/ventas",
    {
        "tipo_documento": "factura",
        "cliente_nombre": "Cliente",
        "descuento_porcentaje": 5,
        "items": [{"producto_id": pintura["id"], "cantidad": 1}],
    },
    token=TOKEN,
    expected=422,
)
check(True, "descuento de 5 % rechazado con 422")
respuesta = request(
    "POST",
    "/ventas",
    {
        "tipo_documento": "factura",
        "cliente_nombre": "Cliente",
        "items": [{"producto_id": pintura["id"], "cantidad": 100}],
    },
    token=TOKEN,
    expected=409,
)
check("suficiente" in respuesta["detail"].lower(), "stock insuficiente responde 409 con mensaje")

# ---------------------------------------------------------------------------
print("\n[6] Venta completada con mercadería prestada")
venta3 = request(
    "POST",
    "/ventas",
    {
        "tipo_documento": "factura",
        "cliente_nombre": "Cliente con obra",
        "descuento_porcentaje": 0,
        "permitir_prestamo": True,
        "amigo_prestamo": "Ferretería del barrio",
        "items": [{"producto_id": pintura["id"], "cantidad": 12}],
    },
    token=TOKEN,
    expected=201,
)
check(dec(venta3["total"]) == Decimal("393.30"), "total de venta con préstamo = 393.30")
prestamos = request("GET", "/prestamos?estado=pendiente", token=TOKEN)
check(len(prestamos) == 1, "se registró el préstamo automático")
check(prestamos[0]["cantidad"] == 4.0, "el faltante prestado fue 4 galones")
check(prestamos[0]["amigo"] == "Ferretería del barrio", "nombre del amigo registrado")
producto = request("GET", f"/productos/{pintura['id']}", token=TOKEN)
check(producto["cantidad_disponible"] == 0.0, "inventario en cero tras el préstamo")

# ---------------------------------------------------------------------------
print("\n[7] Compras, actualización de precios y devolución del préstamo")
compra = request(
    "POST",
    "/compras",
    {
        "proveedor_id": proveedor["id"],
        "tipo_compra": "proveedor",
        "fecha": date.today().isoformat(),
        "items": [
            {
                "producto_id": pintura["id"],
                "cantidad": 10,
                "precio_compra_unitario": 22.00,
            }
        ],
    },
    token=TOKEN,
    expected=201,
)
check(dec(compra["total"]) == Decimal("220.00"), "total de compra = 220.00")
producto = request("GET", f"/productos/{pintura['id']}", token=TOKEN)
check(producto["cantidad_disponible"] == 10.0, "compra suma 10 al inventario")
check(producto["precio_compra"] == 22.0, "precio de compra actualizado")
check(producto["precio_venta"] == 29.86, "precio de venta actualizado conservando margen")

compra_personal = request(
    "POST",
    "/compras",
    {
        "proveedor_nombre": "Don Pedro",
        "tipo_compra": "personal",
        "items": [
            {
                "producto_id": cable["id"],
                "cantidad": 50,
                "precio_compra_unitario": 0.85,
                "precio_venta_nuevo": 1.30,
            }
        ],
    },
    token=TOKEN,
    expected=201,
)
check(compra_personal["proveedor_nombre"] == "Don Pedro", "compra personal guarda a quién se compró")
producto = request("GET", f"/productos/{cable['id']}", token=TOKEN)
check(producto["precio_venta"] == 1.30, "precio de venta indicado explícitamente")

ultima = request("GET", f"/reportes/ultima-compra/{pintura['id']}", token=TOKEN)
check(ultima["cantidad"] == 10.0, "última compra: cantidad")
check(ultima["proveedor_nombre"] == "Distribuidora El Constructor", "última compra: proveedor")
check(dec(ultima["precio_compra_unitario"]) == Decimal("22.00"), "última compra: precio")

devolucion = request(
    "POST",
    f"/prestamos/{prestamos[0]['id']}/devolucion",
    {},
    token=TOKEN,
)
check(devolucion["estado"] == "devuelto", "préstamo devuelto")
producto = request("GET", f"/productos/{pintura['id']}", token=TOKEN)
check(producto["cantidad_disponible"] == 6.0, "devolución descuenta 4 del inventario")
request(
    "POST",
    f"/prestamos/{prestamos[0]['id']}/devolucion",
    {},
    token=TOKEN,
    expected=409,
)

# ---------------------------------------------------------------------------
print("\n[8] Proforma sin mover inventario y conversión a venta")
stock_antes = request("GET", f"/productos/{arena['id']}", token=TOKEN)["cantidad_disponible"]
proforma = request(
    "POST",
    "/proformas",
    {
        "cliente_nombre": "Constructora Los Álamos",
        "cliente_identificacion": "1790012345001",
        "cliente_telefono": "022345678",
        "cliente_direccion": "Calle 10 y Av. 5",
        "fecha_validez": (date.today() + timedelta(days=10)).isoformat(),
        "tipo_documento": "factura",
        "descuento_porcentaje": 3,
        "items": [
            {"producto_id": pintura["id"], "cantidad": 5},
            {"producto_id": arena["id"], "cantidad": 2},
        ],
    },
    token=TOKEN,
    expected=201,
)
check(proforma["estado"] == "vigente", "proforma creada y vigente")
check(proforma["numero"].startswith("PROF-"), "numeración de proforma")
stock_despues = request("GET", f"/productos/{arena['id']}", token=TOKEN)["cantidad_disponible"]
check(stock_antes == stock_despues, "la proforma no descuenta inventario")

conversion = request(
    "POST",
    f"/proformas/{proforma['id']}/convertir",
    {},
    token=TOKEN,
    expected=201,
)
check(conversion["proforma"]["estado"] == "convertida", "proforma marcada como convertida")
check(conversion["venta"]["total"] > 0, "venta generada desde la proforma")
check(dec(conversion["venta"]["items"][0]["precio_unitario"]) == Decimal("29.86"), "conversión usa el precio vigente")
request(
    "POST",
    f"/proformas/{proforma['id']}/convertir",
    {},
    token=TOKEN,
    expected=409,
)

# ---------------------------------------------------------------------------
print("\n[9] Gastos e informes")
gasto = request(
    "POST",
    "/gastos",
    {"concepto": "Arriendo del local", "monto": 350.00},
    token=TOKEN,
    expected=201,
)
check(gasto["monto"] == 350.0, "gasto registrado")

hoy = request("GET", "/reportes/dia", token=TOKEN)
check(hoy["cantidad_ventas"] == 4, "reporte del día cuenta 4 ventas")
check(hoy["cantidad_compras"] == 2, "reporte del día cuenta 2 compras")
total_ventas = sum(dec(venta["total"]) for venta in hoy["ventas"])
check(dec(hoy["total_ventas"]) == total_ventas, "reporte del día suma las ventas")
check(len(hoy["ventas"][0]["items"]) >= 1, "reporte del día incluye el desglose")

mes = request("GET", "/reportes/mes", token=TOKEN)
check(dec(mes["ingresos"]) == total_ventas, "ingresos del mes = ventas")
check(dec(mes["egresos"]) == Decimal("350.00"), "egresos solo incluyen gastos")
check(
    dec(mes["utilidad"]) == dec(mes["ingresos"]) - dec(mes["egresos"]),
    "utilidad = ingresos - egresos",
)
check(mes["compras_mercaderia"] > 0, "compras de mercadería informadas aparte")

agotados = request("GET", "/reportes/agotados", token=TOKEN)
nombres = [producto["nombre"] for producto in agotados["productos"]]
check("Tubo PVC 1/2 pulgada" in nombres, "aviso de producto por agotarse")
check("Pintura blanca 1 galón" in nombres, "aviso con stock igual o bajo el mínimo")
check(agotados["cantidad"] == len(agotados["productos"]), "conteo de agotados")

ultimas = request("GET", "/reportes/ultimas-compras", token=TOKEN)
check(len(ultimas) == 2, "última compra por producto comprado")

# ---------------------------------------------------------------------------
print("\n[10] OpenAPI y reglas adicionales")
openapi = request("GET", "/openapi.json")
check("/openapi.json" in BASE or True, "OpenAPI publicado")
for ruta, metodo in [
    ("/ventas", "post"),
    ("/compras", "post"),
    ("/proformas", "post"),
    ("/productos", "post"),
]:
    operacion = openapi["paths"][ruta][metodo]
    check("requestBody" in operacion, f"{metodo.upper()} {ruta} documenta su cuerpo")
check("/auth/login" in openapi["paths"], "login documentado")

request(
    "POST",
    "/productos",
    {
        "nombre": "Producto sin IVA válido",
        "precio_venta": 5,
        "precio_compra": 3,
        "iva_porcentaje": 0,
    },
    token=TOKEN,
    expected=201,
)
check(True, "IVA 0 % aceptado")

print("\nTODAS LAS PRUEBAS PASARON")
