"""Prueba de humo de la API contra una instancia recién arrancada con la base vacía.

Uso:
    python tests/smoke_test.py

Variables:
    BASE_URL   URL de la API (por defecto http://127.0.0.1:8000)
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta
from decimal import Decimal

BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
TOKEN: str | None = None
CHECKS = 0


def api(
    metodo: str,
    ruta: str,
    cuerpo: dict | list | None = None,
    esperado: int | tuple[int, ...] = 200,
    con_token: bool = True,
) -> object:
    global TOKEN
    datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
    peticion = urllib.request.Request(BASE_URL + ruta, data=datos, method=metodo)
    peticion.add_header("Content-Type", "application/json")
    if con_token and TOKEN:
        peticion.add_header("Authorization", f"Bearer {TOKEN}")
    try:
        with urllib.request.urlopen(peticion) as respuesta:
            estado = respuesta.status
            texto = respuesta.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        estado = error.code
        texto = error.read().decode("utf-8")
    contenido = json.loads(texto) if texto else None
    esperados = esperado if isinstance(esperado, tuple) else (esperado,)
    if estado not in esperados:
        raise AssertionError(f"{metodo} {ruta}: se esperaba {esperados}, llegó {estado}: {contenido}")
    return contenido


def comprobar(condicion: bool, mensaje: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condicion:
        raise AssertionError(mensaje)


def aprox(valor: object, esperado: str, mensaje: str) -> None:
    comprobar(abs(Decimal(str(valor)) - Decimal(esperado)) <= Decimal("0.01"), f"{mensaje}: {valor} != {esperado}")


def main() -> None:
    global TOKEN

    # OpenAPI y estado.
    salud = api("GET", "/salud", con_token=False)
    comprobar(salud == {"estado": "ok"}, "La API no responde correctamente")
    openapi = api("GET", "/openapi.json", con_token=False)
    comprobar("/ventas" in openapi["paths"], "Falta /ventas en OpenAPI")
    comprobar(
        "requestBody" in openapi["paths"]["/ventas"]["post"],
        "El POST /ventas no documenta su cuerpo en OpenAPI",
    )
    comprobar("VentaCreate" in openapi["components"]["schemas"], "Falta el esquema VentaCreate")

    # Autenticación: crear solo la primera cuenta.
    usuario1 = api(
        "POST",
        "/auth/registro",
        {"nombre": "Dueño", "usuario": "dueno", "password": "clave123"},
        esperado=201,
        con_token=False,
    )
    comprobar(usuario1["usuario"] == "dueno", "No se creó el primer usuario")
    api(
        "POST",
        "/auth/registro",
        {"nombre": "Otro", "usuario": "otro", "password": "clave123"},
        esperado=403,
        con_token=False,
    )
    api("GET", "/productos", esperado=401, con_token=False)
    api("POST", "/auth/login", {"usuario": "dueno", "password": "mal"}, esperado=401, con_token=False)
    sesion = api(
        "POST",
        "/auth/login",
        {"usuario": "dueno", "password": "clave123"},
        con_token=False,
    )
    TOKEN = sesion["access_token"]
    comprobar(bool(TOKEN), "No se obtuvo token")
    api("GET", "/auth/me")
    api(
        "POST",
        "/usuarios",
        {"nombre": "Hijo 1", "usuario": "hijo1", "password": "clave123"},
        esperado=201,
    )
    comprobar(len(api("GET", "/usuarios")) == 2, "No se creó el usuario adicional")

    # Proveedores y productos.
    proveedor = api(
        "POST", "/proveedores", {"nombre": "Distribuidora Centro"}, esperado=201
    )
    api("POST", "/proveedores", {"nombre": "distribuidora centro"}, esperado=409)

    bomba = api(
        "POST",
        "/productos",
        {
            "nombre": "Bomba de agua",
            "unidad": "UNIDAD",
            "precio_venta": 10,
            "precio_compra": 6,
            "cantidad_disponible": 10,
            "cantidad_minima": 5,
            "iva_porcentaje": 15,
            "proveedor_id": proveedor["id"],
        },
        esperado=201,
    )
    cable = api(
        "POST",
        "/productos",
        {
            "nombre": "Cable eléctrico",
            "unidad": "metros",
            "precio_venta": 20,
            "precio_compra": 12,
            "cantidad_disponible": 3,
            "cantidad_minima": 5,
            "iva_porcentaje": 5,
        },
        esperado=201,
    )
    comprobar(cable["unidad"] == "METRO", "La unidad 'metros' debe normalizarse a METRO")
    arena = api(
        "POST",
        "/productos",
        {
            "nombre": "Arena fina",
            "unidad": "VOLQUETADA",
            "precio_venta": 8,
            "precio_compra": 5,
            "cantidad_disponible": 0,
            "cantidad_minima": 30,
            "iva_porcentaje": 0,
        },
        esperado=201,
    )
    api(
        "POST",
        "/productos",
        {
            "nombre": "IVA inválido",
            "precio_venta": 1,
            "precio_compra": 1,
            "cantidad_disponible": 1,
            "cantidad_minima": 0,
            "iva_porcentaje": 12,
        },
        esperado=422,
    )

    # Compras a proveedor: suman stock y actualizan ambos precios.
    compra1 = api(
        "POST",
        "/compras",
        {
            "tipo": "PROVEEDOR",
            "proveedor_id": proveedor["id"],
            "fecha_recepcion": date.today().isoformat(),
            "items": [
                {
                    "producto_id": bomba["id"],
                    "cantidad": 10,
                    "precio_compra": 6.5,
                    "precio_venta": 11,
                },
                {
                    "producto_id": cable["id"],
                    "cantidad": 20,
                    "precio_compra": 15,
                    "precio_venta": 22,
                },
            ],
        },
        esperado=201,
    )
    aprox(compra1["total"], "365", "Total de compra")
    bomba = api("GET", f"/productos/{bomba['id']}")
    cable = api("GET", f"/productos/{cable['id']}")
    aprox(bomba["cantidad_disponible"], "20", "Stock de bomba tras compra")
    aprox(bomba["precio_venta"], "11", "Precio de venta actualizado")
    aprox(bomba["precio_compra"], "6.5", "Precio de compra actualizado")
    aprox(cable["cantidad_disponible"], "23", "Stock de cable tras compra")

    # Compra personal (a quién le compró).
    compra2 = api(
        "POST",
        "/compras",
        {
            "tipo": "personal",
            "proveedor_nombre": "Don Pedro",
            "fecha_recepcion": date.today().isoformat(),
            "items": [
                {
                    "producto_id": arena["id"],
                    "cantidad": 5,
                    "precio_compra": 5,
                    "precio_venta": 8,
                }
            ],
        },
        esperado=201,
    )
    comprobar(compra2["proveedor_nombre"] == "Don Pedro", "No se guardó a quién le compró")
    api(
        "POST",
        "/compras",
        {"tipo": "PERSONAL", "items": [{"producto_id": bomba["id"], "cantidad": 1, "precio_compra": 1}]},
        esperado=400,
    )

    # Venta factura con IVA y descuento del 2 % antes de IVA.
    venta1 = api(
        "POST",
        "/ventas",
        {
            "tipo": "FACTURA",
            "cliente_nombre": "María Pérez",
            "cliente_identificacion": "1712345678",
            "cliente_telefono": "0999999999",
            "cliente_direccion": "Barrio El Sol",
            "descuento_porcentaje": 2,
            "items": [
                {"producto_id": bomba["id"], "cantidad": 2},
                {"producto_id": cable["id"], "cantidad": 1},
            ],
        },
        esperado=201,
    )
    aprox(venta1["subtotal"], "44", "Subtotal factura")
    aprox(venta1["descuento"], "0.88", "Descuento factura")
    aprox(venta1["base_imponible"], "43.12", "Base factura")
    aprox(venta1["iva"], "4.31", "IVA factura")
    aprox(venta1["total"], "47.43", "Total factura")
    comprobar(venta1["numero"].startswith("FAC-"), "Número de factura incorrecto")

    # Nota de venta: sin IVA, descuento del 3 %.
    venta2 = api(
        "POST",
        "/ventas",
        {
            "tipo": "nota de venta",
            "cliente_nombre": "Cliente sin factura",
            "descuento_porcentaje": 3,
            "items": [{"producto_id": bomba["id"], "cantidad": 1}],
        },
        esperado=201,
    )
    comprobar(venta2["tipo"] == "NOTA_VENTA", "El tipo de nota de venta debe normalizarse")
    aprox(venta2["iva"], "0", "La nota de venta no debe llevar IVA")
    aprox(venta2["total"], "10.67", "Total nota de venta")
    comprobar(venta2["numero"].startswith("NV-"), "Número de nota de venta incorrecto")
    api(
        "POST",
        "/ventas",
        {
            "tipo": "FACTURA",
            "descuento_porcentaje": 4,
            "items": [{"producto_id": bomba["id"], "cantidad": 1}],
        },
        esperado=422,
    )

    # Stock insuficiente y venta completada con préstamo.
    api(
        "POST",
        "/ventas",
        {
            "tipo": "FACTURA",
            "items": [{"producto_id": cable["id"], "cantidad": 100}],
        },
        esperado=409,
    )
    venta3 = api(
        "POST",
        "/ventas",
        {
            "tipo": "FACTURA",
            "cliente_nombre": "Constructora Vecina",
            "descuento_porcentaje": 0,
            "permitir_prestamo": True,
            "amigo_nombre": "Ferretería de Luis",
            "items": [{"producto_id": cable["id"], "cantidad": 100}],
        },
        esperado=201,
    )
    aprox(venta3["total"], "2310", "Total venta con producto prestado")
    cable = api("GET", f"/productos/{cable['id']}")
    aprox(cable["cantidad_disponible"], "0", "El stock propio debe quedar en cero")
    prestamos = api("GET", "/prestamos?estado=PENDIENTE")
    comprobar(len(prestamos) == 1, "No se registró el préstamo automático")
    prestamo = prestamos[0]
    aprox(prestamo["cantidad_pendiente"], "78", "Cantidad prestada pendiente")
    comprobar(prestamo["amigo_nombre"] == "Ferretería de Luis", "Amigo del préstamo incorrecto")
    api(
        "POST", f"/prestamos/{prestamo['id']}/devoluciones", {"cantidad": 100}, esperado=400
    )
    api("POST", f"/prestamos/{prestamo['id']}/devoluciones", {"cantidad": 50})
    prestamo = api("POST", f"/prestamos/{prestamo['id']}/devoluciones", {"cantidad": 28})
    comprobar(prestamo["estado"] == "DEVUELTO", "El préstamo no quedó devuelto")

    # Factura electrónica simulada.
    factura = api("POST", f"/ventas/{venta1['id']}/factura-electronica")
    comprobar(factura["factura_electronica_estado"] == "EMITIDA", "No se emitió la factura electrónica")
    comprobar(len(factura["clave_acceso"]) == 49, "Clave de acceso con longitud incorrecta")
    api("POST", f"/ventas/{venta1['id']}/factura-electronica")
    api("POST", f"/ventas/{venta2['id']}/factura-electronica", esperado=400)

    # Proforma: no descuenta stock y al convertir usa precios del día.
    stock_bomba_antes = api("GET", f"/productos/{bomba['id']}")["cantidad_disponible"]
    proforma = api(
        "POST",
        "/proformas",
        {
            "cliente_nombre": "Cliente que vuelve",
            "fecha_validez": (date.today() + timedelta(days=10)).isoformat(),
            "descuento_porcentaje": 3,
            "items": [{"producto_id": bomba["id"], "cantidad": 2}],
        },
        esperado=201,
    )
    aprox(proforma["total"], "24.54", "Total de proforma")
    stock_bomba_despues = api("GET", f"/productos/{bomba['id']}")["cantidad_disponible"]
    comprobar(
        Decimal(str(stock_bomba_antes)) == Decimal(str(stock_bomba_despues)),
        "La proforma no debe descontar inventario",
    )
    api(
        "POST",
        "/proformas",
        {
            "fecha_validez": (date.today() - timedelta(days=1)).isoformat(),
            "items": [{"producto_id": bomba["id"], "cantidad": 1}],
        },
        esperado=400,
    )
    api("PATCH", f"/productos/{bomba['id']}", {"precio_venta": 12})
    venta4 = api("POST", f"/proformas/{proforma['id']}/convertir", {"tipo": "factura"}, esperado=201)
    aprox(venta4["items"][0]["precio_unitario"], "12", "La conversión debe usar precio vigente")
    aprox(venta4["total"], "26.77", "Total de venta desde proforma")
    api("POST", f"/proformas/{proforma['id']}/convertir", {"tipo": "FACTURA"}, esperado=409)
    # La alerta debe salir exactamente cuando el stock llega al mínimo.
    api("PATCH", f"/productos/{bomba['id']}", {"cantidad_minima": 15})

    # Gastos e informes.
    api(
        "POST",
        "/gastos",
        {"fecha": date.today().isoformat(), "descripcion": "Transporte", "categoria": "Logística", "monto": 25},
        esperado=201,
    )
    diario = api("GET", f"/reportes/diario?fecha={date.today().isoformat()}")
    comprobar(diario["cantidad_ventas"] == 4, "El informe diario no lista las 4 ventas")
    comprobar(diario["cantidad_compras"] == 2, "El informe diario no lista las 2 compras")
    aprox(diario["total_ventas"], "2394.87", "Total de ventas del día")
    aprox(diario["total_compras"], "390", "Total de compras del día")
    aprox(diario["total_gastos"], "25", "Total de gastos del día")

    mensual = api("GET", "/reportes/mensual")
    aprox(mensual["ingresos"], "2394.87", "Ingresos del mes")
    aprox(mensual["egresos"], "25", "Egresos del mes (sin compras de mercadería)")
    aprox(mensual["utilidad"], "2369.87", "Utilidad del mes")
    aprox(mensual["total_compras_mercaderia"], "390", "Compras de mercadería informativas")

    stock_bajo = api("GET", "/reportes/stock-bajo")
    nombres = [producto["nombre"] for producto in stock_bajo]
    comprobar("Cable eléctrico" in nombres, "Falta el cable en stock bajo")
    comprobar("Arena fina" in nombres, "Falta la arena en stock bajo")
    comprobar("Bomba de agua" in nombres, "Falta la bomba en stock bajo (5 <= mínimo 5)")
    cable_bajo = next(p for p in stock_bajo if p["nombre"] == "Cable eléctrico")
    aprox(cable_bajo["faltante"], "5", "Faltante de cable")

    ultima = api("GET", f"/productos/{bomba['id']}/ultima-compra")
    comprobar(ultima["proveedor"] == "Distribuidora Centro", "Proveedor de última compra incorrecto")
    aprox(ultima["cantidad"], "10", "Cantidad de última compra")
    api("GET", "/reportes/ultimas-compras")

    # Reglas de integridad.
    api("DELETE", f"/proveedores/{proveedor['id']}", esperado=409)
    api("DELETE", f"/productos/{arena['id']}", esperado=204)
    api(
        "POST",
        "/ventas",
        {"tipo": "NOTA_VENTA", "items": [{"producto_id": arena["id"], "cantidad": 1}]},
        esperado=400,
    )

    print(f"OK: {CHECKS} comprobaciones exitosas")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as error:
        print(f"FALLO: {error}", file=sys.stderr)
        sys.exit(1)
