"""Prueba de humo de la API contra un servidor en marcha.

Uso:
    python tests/smoke_test.py            # contra http://127.0.0.1:8000
    API_URL=http://... python tests/smoke_test.py

Solo usa la biblioteca estándar, así que puede correrse dentro del contenedor.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")

USERNAME = "duena"
PASSWORD = "cisne123"

passed = 0
failures = []


def call(method: str, path: str, body=None, token=None, expected=200):
    url = f"{API_URL}{path}"
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"

    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request) as response:
            status = response.status
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        status = exc.code
        raw = exc.read().decode("utf-8")

    payload = None
    if raw:
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = raw

    if status != expected:
        raise AssertionError(
            f"{method} {path}: esperaba {expected}, recibí {status}. Respuesta: {payload}"
        )
    return status, payload


def check(condition, message):
    global passed
    if condition:
        passed += 1
        print(f"  OK  {message}")
    else:
        failures.append(message)
        print(f"  FALLO  {message}")


def approx(value, expected, tolerance=0.001):
    return value is not None and abs(float(value) - float(expected)) <= tolerance


def main():
    print(f"Probando {API_URL}")

    _, health = call("GET", "/health")
    check(health.get("status") == "ok", "GET /health responde ok")

    _, root = call("GET", "/")
    check(root.get("app") == "Reina del Cisne", "GET / responde información de la app")

    _, openapi = call("GET", "/openapi.json")
    paths = openapi.get("paths", {})
    bodies_ok = True
    for route, methods in paths.items():
        if "post" in methods:
            if "requestBody" not in methods["post"]:
                bodies_ok = False
                print(f"       sin requestBody: POST {route}")
    check(bodies_ok, "OpenAPI documenta el cuerpo de todos los POST")

    # --- Autenticación -----------------------------------------------------
    # Si el usuario ya existe (por ejemplo, al repetir la prueba), se inicia sesión.
    url = f"{API_URL}/auth/register"
    body = json.dumps({"username": USERNAME, "password": PASSWORD, "full_name": "Dueña"}).encode()
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(request) as response:
            status = response.status
            token_payload = json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        status = exc.code
        token_payload = json.loads(exc.read().decode())

    if status == 201:
        check(True, "Se puede crear la primera cuenta con POST /auth/register")
        token = token_payload["access_token"]
    elif status == 409:
        _, token_payload = call(
            "POST", "/auth/login", {"username": USERNAME, "password": PASSWORD}
        )
        check(True, "La primera cuenta ya existía; se inició sesión")
        token = token_payload["access_token"]
    else:
        raise AssertionError(f"No se pudo iniciar sesión: {status} {token_payload}")

    _, me = call("GET", "/auth/me", token=token)
    check(me.get("username") == USERNAME, "GET /auth/me devuelve la cuenta actual")

    call("GET", "/products", expected=401)
    check(True, "Sin token, los endpoints de negocio responden 401")

    call(
        "POST",
        "/auth/register",
        {"username": "otro", "password": "otro123"},
        expected=409,
    )
    check(True, "El registro libre se cierra cuando ya hay una cuenta")

    _, second_user = call(
        "POST",
        "/users",
        {"username": "hijo", "password": "hijo123", "full_name": "Hijo"},
        token=token,
        expected=201,
    )
    check(second_user["username"] == "hijo", "Un usuario autenticado puede crear más cuentas")

    # --- Proveedores -------------------------------------------------------
    _, supplier = call(
        "POST",
        "/suppliers",
        {"name": "Distribuidora El Campo", "tax_id": "0912345678", "phone": "0991234567"},
        token=token,
        expected=201,
    )
    check(supplier["tax_id"] == "0912345678", "Se registra un proveedor con cédula de 10 dígitos")

    _, supplier2 = call(
        "POST",
        "/suppliers",
        {"name": "Textiles Loja", "tax_id": "1191712345001", "phone": "0721234567"},
        token=token,
        expected=201,
    )
    check(len(supplier2["tax_id"]) == 13, "Se registra un proveedor con RUC de 13 dígitos")

    call(
        "POST",
        "/suppliers",
        {"name": "Otro", "tax_id": "0912345678", "phone": "0991234567"},
        token=token,
        expected=409,
    )
    check(True, "No se permite repetir RUC/cédula")

    call(
        "POST",
        "/suppliers",
        {"name": "Mal RUC", "tax_id": "12345", "phone": "0991234567"},
        token=token,
        expected=422,
    )
    check(True, "Se rechaza un documento que no es RUC de 13 ni cédula de 10 dígitos")

    call(
        "POST",
        "/suppliers",
        {"name": "Mal celular", "tax_id": "0912345670", "phone": "09912"},
        token=token,
        expected=422,
    )
    check(True, "Se rechaza un celular que no tiene 10 dígitos")

    # --- Productos ---------------------------------------------------------
    _, arroz = call(
        "POST",
        "/products",
        {
            "name": "Arroz",
            "sale_price": 0.80,
            "purchase_price": 0.55,
            "stock": 10,
            "unit": "libra",
            "category": "abarrotes",
            "supplier_ids": [supplier["id"]],
        },
        token=token,
        expected=201,
    )
    check(approx(arroz["stock"], 10), "El producto se registra con existencia inicial")

    _, cuaderno = call(
        "POST",
        "/products",
        {
            "name": "Cuaderno universitario",
            "sale_price": 2.50,
            "purchase_price": 1.80,
            "stock": 0,
            "unit": "unidad",
            "category": "papeleria",
        },
        token=token,
        expected=201,
    )
    check(approx(cuaderno["stock"], 0), "Se puede registrar un producto sin existencia")

    _, camisa = call(
        "POST",
        "/products",
        {
            "name": "Camisa",
            "sale_price": 15,
            "purchase_price": 10,
            "stock": 0,
            "unit": "unidad",
            "category": "ropa",
            "size": "M",
            "color": "azul",
        },
        token=token,
        expected=201,
    )
    check(camisa["size"] == "M" and camisa["color"] == "azul", "La ropa guarda talla y color")

    _, pantalon = call(
        "POST",
        "/products",
        {
            "name": "Pantalón",
            "sale_price": 20,
            "purchase_price": 14,
            "stock": 1,
            "unit": "unidad",
            "category": "ropa",
            "size": "30",
            "color": "negro",
        },
        token=token,
        expected=201,
    )
    check(approx(pantalon["stock"], 1), "Otro producto con existencia baja")

    call(
        "POST",
        "/products",
        {"name": "Malo", "sale_price": -1, "purchase_price": 1, "unit": "unidad"},
        token=token,
        expected=422,
    )
    check(True, "Se rechaza un precio de venta negativo")

    call(
        "POST",
        "/products",
        {"name": "Malo", "sale_price": 1, "purchase_price": 1, "unit": "caja"},
        token=token,
        expected=422,
    )
    check(True, "Se rechaza una unidad de medida no permitida")

    # --- Compra ------------------------------------------------------------
    call(
        "POST",
        "/purchases",
        {
            "supplier_id": supplier["id"],
            "items": [
                {"product_id": cuaderno["id"], "quantity": 20, "unit_cost": 1.75},
                {"product_id": camisa["id"], "quantity": 5, "unit_cost": 9.50},
                {"product_id": pantalon["id"], "quantity": 0, "unit_cost": 14},
            ],
        },
        token=token,
        expected=422,
    )
    check(True, "No se puede comprar una cantidad de cero")

    _, purchase = call(
        "POST",
        "/purchases",
        {
            "supplier_id": supplier["id"],
            "items": [
                {"product_id": cuaderno["id"], "quantity": 20, "unit_cost": 1.75},
                {"product_id": camisa["id"], "quantity": 5, "unit_cost": 9.50},
            ],
        },
        token=token,
        expected=201,
    )
    check(approx(purchase["total"], 20 * 1.75 + 5 * 9.50), "La compra calcula su total")

    _, cuaderno_after = call("GET", f"/products/{cuaderno['id']}", token=token)
    check(approx(cuaderno_after["stock"], 20), "La compra aumenta la existencia")
    check(
        approx(cuaderno_after["purchase_price"], 1.75),
        "La compra actualiza el precio de compra del producto",
    )

    call(
        "POST",
        "/purchases",
        {"supplier_id": supplier["id"], "items": [{"product_id": 999999, "quantity": 1, "unit_cost": 1}]},
        token=token,
        expected=404,
    )
    check(True, "No se puede comprar un producto inexistente")

    # --- Venta -------------------------------------------------------------
    _, sale = call(
        "POST",
        "/sales",
        {
            "customer_name": "Doña Marta",
            "items": [
                {"product_id": arroz["id"], "quantity": 2.5},
                {"product_id": cuaderno["id"], "quantity": 3},
                {"product_id": camisa["id"], "quantity": 1},
            ],
        },
        token=token,
        expected=201,
    )
    check(sale["number"] == 1, "La primera venta recibe el número 1")
    check(approx(sale["total"], 2.5 * 0.80 + 3 * 2.50 + 15), "La venta calcula el total")
    check(sale["customer_name"] == "Doña Marta", "La nota de venta guarda el nombre del cliente")

    _, arroz_after = call("GET", f"/products/{arroz['id']}", token=token)
    check(approx(arroz_after["stock"], 7.5), "La venta descuenta la existencia")

    call(
        "POST",
        "/sales",
        {"items": [{"product_id": pantalon["id"], "quantity": 2}]},
        token=token,
        expected=400,
    )
    check(True, "No se puede vender más de lo que hay (respuesta 4xx)")

    call(
        "POST",
        "/sales",
        {"items": [{"product_id": 999999, "quantity": 1}]},
        token=token,
        expected=404,
    )
    check(True, "No se puede vender un producto inexistente")

    call(
        "POST",
        "/sales",
        {"items": [{"product_id": arroz["id"], "quantity": 0}]},
        token=token,
        expected=422,
    )
    check(True, "No se puede vender una cantidad de cero")

    _, sale2 = call(
        "POST",
        "/sales",
        {"items": [{"product_id": pantalon["id"], "quantity": 1}]},
        token=token,
        expected=201,
    )
    check(sale2["number"] == 2, "El número de venta es consecutivo")

    # --- Devoluciones ------------------------------------------------------
    call(
        "POST",
        f"/sales/{sale['id']}/returns",
        {"items": [{"product_id": cuaderno["id"], "quantity": 4}]},
        token=token,
        expected=400,
    )
    check(True, "No se puede devolver más de lo vendido")

    call(
        "POST",
        f"/sales/{sale['id']}/returns",
        {"items": [{"product_id": pantalon["id"], "quantity": 1}]},
        token=token,
        expected=400,
    )
    check(True, "No se puede devolver un producto que no está en la venta")

    _, partial_return = call(
        "POST",
        f"/sales/{sale['id']}/returns",
        {"reason": "Talla equivocada", "items": [{"product_id": camisa["id"], "quantity": 1}]},
        token=token,
        expected=201,
    )
    check(approx(partial_return["total_refund"], 15), "La devolución reembolsa lo que pagó el cliente")

    _, camisa_after = call("GET", f"/products/{camisa['id']}", token=token)
    check(approx(camisa_after["stock"], 5), "El producto devuelto vuelve al inventario")

    # --- Descuento por daño/vencimiento -----------------------------------
    call(
        "POST",
        "/inventory/adjustments",
        {"product_id": arroz["id"], "quantity": 100, "reason": "Vencido"},
        token=token,
        expected=400,
    )
    check(True, "No se puede descontar más existencia de la disponible")

    _, adjustment = call(
        "POST",
        "/inventory/adjustments",
        {"product_id": arroz["id"], "quantity": 1, "reason": "Producto dañado"},
        token=token,
        expected=201,
    )
    check(adjustment["reason"] == "Producto dañado", "Se registra el motivo del descuento")

    _, arroz_final = call("GET", f"/products/{arroz['id']}", token=token)
    check(approx(arroz_final["stock"], 6.5), "El descuento baja la existencia")

    # --- Informes ----------------------------------------------------------
    now = datetime.now()
    _, report = call(
        "GET", f"/reports/monthly?year={now.year}&month={now.month}", token=token
    )
    check(approx(report["total_sales"], 24.50 + 20.00), "El informe suma las ventas del mes")
    check(approx(report["total_returns"], 15.00), "El informe resta las devoluciones")
    check(approx(report["net_sales"], 29.50), "El informe calcula la venta neta")
    check(approx(report["total_profit"], 2.88 + 6.00), "El informe calcula la ganancia con el costo de venta")

    by_product = {row["product_id"]: row for row in report["products_sold"]}
    check(approx(by_product[camisa["id"]]["net_quantity"], 0), "La devolución resta el producto vendido")
    check(approx(by_product[arroz["id"]]["net_quantity"], 2.5), "El informe cuenta las cantidades vendidas")

    _, low_stock = call("GET", "/reports/low-stock", token=token)
    low_ids = {row["product_id"] for row in low_stock["products"]}
    check(pantalon["id"] in low_ids, "El producto con 1 unidad aparece en productos por agotarse")
    check(cuaderno["id"] not in low_ids, "El producto con existencia suficiente no aparece")
    check(low_stock["threshold"] == 3, "El umbral de agotamiento es 3")

    _, sale_detail = call("GET", f"/sales/{sale['id']}", token=token)
    check(len(sale_detail["returns"]) == 1, "La venta muestra sus devoluciones")

    # --- Inventario inicial ------------------------------------------------
    _, initial = call(
        "POST",
        "/inventory/initial",
        {"items": [{"product_id": camisa["id"], "quantity": 2, "unit_cost": 9.75}]},
        token=token,
        expected=201,
    )
    camisa_initial = [p for p in initial["products"] if p["id"] == camisa["id"]][0]
    check(approx(camisa_initial["stock"], 7), "El inventario inicial aumenta la existencia")
    check(
        approx(camisa_initial["purchase_price"], 9.75),
        "El inventario inicial fija el precio de compra",
    )

    print()
    if failures:
        print(f"FALLARON {len(failures)} verificaciones:")
        for failure in failures:
            print(f"  - {failure}")
        return 1

    print(f"Todas las verificaciones pasaron ({passed}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
