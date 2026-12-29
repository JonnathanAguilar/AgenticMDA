"""Prueba integral de la API usando solo la biblioteca estándar.

Uso:
    python scripts/smoke_test.py
    API_URL=http://127.0.0.1:8010 python scripts/smoke_test.py

Requiere una base vacía. Crea cuentas, proveedores, productos, compras,
ventas, devoluciones y descuentos, y verifica los cálculos del reporte mensual.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE_URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")


def call(
    method: str,
    path: str,
    body: dict | None = None,
    token: str | None = None,
    *,
    form: bool = False,
    expected: int | tuple[int, ...] | None = None,
) -> tuple[int, object]:
    url = BASE_URL + path
    headers = {"Accept": "application/json"}
    data: bytes | None = None
    if body is not None:
        if form:
            data = urllib.parse.urlencode(body).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"

    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            status = response.status
            raw = response.read()
    except urllib.error.HTTPError as exc:
        status = exc.code
        raw = exc.read()

    payload: object = None
    if raw:
        try:
            payload = json.loads(raw.decode())
        except json.JSONDecodeError:
            payload = raw.decode()

    if expected is not None:
        valid = expected if isinstance(expected, tuple) else (expected,)
        if status not in valid:
            raise AssertionError(
                f"{method} {path}: se esperaba {valid}, llegó {status}: {payload}"
            )
    return status, payload


def ok(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)
    print(f"  ok - {message}")


def close(actual: float, expected: float, places: int = 2) -> bool:
    return round(float(actual), places) == round(float(expected), places)


def main() -> None:
    print(f"Probando {BASE_URL}")

    status, health = call("GET", "/health", expected=200)
    ok(isinstance(health, dict) and health.get("database") == "ok", "health responde")

    status, auth = call("GET", "/auth/status", expected=200)
    ok(bool(auth.get("needs_setup")) is True, "la base está vacía y pide configuración")

    status, _ = call(
        "GET", "/products", expected=401
    )
    ok(status == 401, "sin token no se puede consultar productos")

    status, token_data = call(
        "POST",
        "/auth/setup",
        {
            "username": "duena",
            "full_name": "Reina del Cisne",
            "password": "clave123",
        },
        expected=201,
    )
    token = token_data["access_token"]
    ok(bool(token), "la primera cuenta se crea desde la API")

    status, _ = call(
        "POST",
        "/auth/setup",
        {"username": "otra", "password": "clave123"},
        expected=409,
    )
    ok(status == 409, "no se puede repetir la creación inicial")

    status, user2 = call(
        "POST",
        "/users",
        {"username": "hijo", "full_name": "Hijo Mayor", "password": "clave123"},
        token=token,
        expected=201,
    )
    ok(user2["username"] == "hijo", "un usuario autenticado crea otra cuenta")

    status, login2 = call(
        "POST", "/auth/login", {"username": "hijo", "password": "clave123"}, expected=200
    )
    token2 = login2["access_token"]
    ok(bool(token2), "la segunda cuenta inicia sesión")

    status, form_login = call(
        "POST",
        "/auth/token",
        {"username": "duena", "password": "clave123"},
        form=True,
        expected=200,
    )
    ok(bool(form_login["access_token"]), "el formulario OAuth2 también inicia sesión")

    status, me = call("GET", "/auth/me", token=token, expected=200)
    ok(me["username"] == "duena", "auth/me devuelve la cuenta autenticada")

    status, _ = call("POST", "/auth/login", {"username": "duena", "password": "mala"}, expected=401)
    ok(status == 401, "contraseña incorrecta devuelve 401")

    # ------------------------------------------------------------------ proveedores
    status, supplier1 = call(
        "POST",
        "/suppliers",
        {
            "name": "Distribuidora Andina",
            "tax_id": "1101234567001",
            "phone": "0991234567",
        },
        token=token,
        expected=201,
    )
    ok(supplier1["document_type"] == "ruc", "se acepta RUC de 13 dígitos")

    status, supplier2 = call(
        "POST",
        "/suppliers",
        {
            "name": "Papelería Local",
            "tax_id": "1101234567",
            "phone": "0987654321",
        },
        token=token,
        expected=201,
    )
    ok(supplier2["document_type"] == "cedula", "se acepta cédula de 10 dígitos")

    status, _ = call(
        "POST",
        "/suppliers",
        {"name": "Malo", "tax_id": "123", "phone": "0991234567"},
        token=token,
        expected=422,
    )
    ok(status == 422, "un RUC/cédula inválido se rechaza sin llegar a 500")

    status, _ = call(
        "POST",
        "/suppliers",
        {
            "name": "Duplicado",
            "tax_id": "1101234567001",
            "phone": "0991234567",
        },
        token=token,
        expected=409,
    )
    ok(status == 409, "un RUC/cédula duplicado devuelve 409")

    # ------------------------------------------------------------------- productos
    status, rice = call(
        "POST",
        "/products",
        {
            "name": "Arroz flor",
            "sale_price": 0.75,
            "purchase_price": 0.50,
            "unit": "libra",
            "initial_stock": 10,
            "category": "abarrotes",
            "supplier_ids": [supplier1["id"]],
        },
        token=token,
        expected=201,
    )
    ok(close(rice["stock"], 10), "producto con existencia inicial")
    ok(len(rice["suppliers"]) == 1, "el producto queda ligado a su proveedor")

    status, notebook = call(
        "POST",
        "/products",
        {
            "name": "Cuaderno universitario",
            "sale_price": 1.50,
            "purchase_price": 1.00,
            "unit": "unidad",
            "initial_stock": 2,
            "category": "papeleria",
        },
        token=token,
        expected=201,
    )
    ok(notebook["low_stock"] is True, "existencia 2 marca producto por agotarse")

    status, shirt = call(
        "POST",
        "/products",
        {
            "name": "Camisa",
            "sale_price": 12.00,
            "purchase_price": 8.00,
            "unit": "unidad",
            "initial_stock": 5,
            "size": "M",
            "color": "azul",
            "category": "ropa",
        },
        token=token,
        expected=201,
    )
    ok(shirt["size"] == "M" and shirt["color"] == "azul", "ropa distingue talla y color")

    status, oil = call(
        "POST",
        "/products",
        {
            "name": "Aceite de cocina",
            "sale_price": 9.50,
            "purchase_price": 7.00,
            "unit": "galon",
            "initial_stock": 2,
            "category": "abarrotes",
        },
        token=token,
        expected=201,
    )

    status, milk = call(
        "POST",
        "/products",
        {
            "name": "Leche entera",
            "sale_price": 1.10,
            "purchase_price": 0.80,
            "unit": "litro",
            "initial_stock": 1,
            "expiration_date": "2026-12-31",
            "category": "abarrotes",
        },
        token=token,
        expected=201,
    )

    status, _ = call(
        "POST",
        "/products",
        {
            "name": "Producto malo",
            "sale_price": 1,
            "purchase_price": 1,
            "unit": "caja",
            "initial_stock": 1,
        },
        token=token,
        expected=422,
    )
    ok(status == 422, "una unidad de medida inválida se rechaza")

    status, products = call("GET", "/products", token=token, expected=200)
    ok(len(products) == 5, "se listan los cinco productos")

    status, low = call("GET", "/reports/low-stock", token=token, expected=200)
    low_names = {product["name"] for product in low}
    ok(
        low_names == {"Cuaderno universitario", "Aceite de cocina", "Leche entera"},
        "el reporte de agotamiento usa la regla de 3 o menos",
    )

    # -------------------------------------------------------------------- compras
    status, purchase = call(
        "POST",
        "/purchases",
        {
            "supplier_id": supplier1["id"],
            "notes": "Compra al por mayor",
            "items": [
                {"product_id": rice["id"], "quantity": 5, "unit_cost": 0.60},
                {"product_id": notebook["id"], "quantity": 3, "unit_cost": 1.10},
            ],
        },
        token=token,
        expected=201,
    )
    ok(close(purchase["total"], 6.30), "la compra calcula el total")
    ok(close(purchase["items"][0]["product"]["stock"], 15), "la compra sube la existencia")

    status, rice_after = call(
        "GET", f"/products/{rice['id']}", token=token, expected=200
    )
    ok(close(rice_after["purchase_price"], 0.60), "el costo pasa al precio de la compra")

    # --------------------------------------------------------------------- ventas
    status, sale1 = call(
        "POST",
        "/sales",
        {
            "customer_name": "María Pérez",
            "items": [
                {"product_id": rice["id"], "quantity": 1.5},
                {"product_id": notebook["id"], "quantity": 2},
                {"product_id": shirt["id"], "quantity": 1},
            ],
        },
        token=token,
        expected=201,
    )
    ok(sale1["number"] == 1, "la primera venta es la número 1")
    ok(close(sale1["total"], 16.13), "la venta suma los precios con decimales")
    ok(close(sale1["profit"], 5.03), "la venta guarda la ganancia con el costo del momento")

    status, rice_now = call(
        "GET", f"/products/{rice['id']}", token=token, expected=200
    )
    ok(close(rice_now["stock"], 13.5), "la venta descuenta 1,5 libras")

    status, sale2 = call(
        "POST",
        "/sales",
        {"items": [{"product_id": oil["id"], "quantity": 1}]},
        token=token,
        expected=201,
    )
    ok(sale2["number"] == 2, "el número de venta es consecutivo")

    status, sale3 = call(
        "POST",
        "/sales",
        {"items": [{"product_id": milk["id"], "quantity": 0.5}]},
        token=token,
        expected=201,
    )
    ok(close(sale3["total"], 0.55), "se vende media unidad de litro")

    status, _ = call(
        "POST",
        "/sales",
        {"items": [{"product_id": milk["id"], "quantity": 1}]},
        token=token,
        expected=400,
    )
    ok(status == 400, "no se vende más de la existencia disponible")

    status, _ = call(
        "POST",
        "/sales",
        {"items": [{"product_id": 999999, "quantity": 1}]},
        token=token,
        expected=404,
    )
    ok(status == 404, "producto inexistente devuelve 404")

    status, _ = call(
        "POST",
        "/sales",
        {
            "items": [
                {"product_id": notebook["id"], "quantity": 1},
                {"product_id": notebook["id"], "quantity": 1},
            ]
        },
        token=token,
        expected=422,
    )
    ok(status == 422, "no se repite el producto en una venta")

    status, sale4 = call(
        "POST",
        "/sales",
        {"items": [{"product_id": notebook["id"], "quantity": 1}]},
        token=token,
        expected=201,
    )
    ok(sale4["number"] == 4, "una venta rechazada no consume el consecutivo")

    # ---------------------------------------------------------------- devoluciones
    status, ret1 = call(
        "POST",
        f"/sales/{sale1['id']}/returns",
        {
            "reason": "Cliente devolvió parte",
            "items": [{"product_id": rice["id"], "quantity": 0.5}],
        },
        token=token,
        expected=201,
    )
    ok(close(ret1["total_refund"], 0.38), "la devolución calcula lo que pagó el cliente")

    status, _ = call(
        "POST",
        f"/sales/{sale1['id']}/returns",
        {"items": [{"sale_item_id": sale1["items"][0]["id"], "quantity": 1.1}]},
        token=token,
        expected=400,
    )
    ok(status == 400, "no se devuelve más de lo vendido")

    status, ret2 = call(
        "POST",
        "/returns",
        {
            "sale_id": sale1["id"],
            "items": [
                {"sale_item_id": sale1["items"][1]["id"], "quantity": 1}
            ],
        },
        token=token,
        expected=201,
    )
    ok(close(ret2["items"][0]["refund"], 1.50), "devolución parcial de una línea")

    status, ret3 = call(
        "POST",
        f"/sales/{sale1['id']}/returns",
        {"items": [{"sale_item_id": sale1["items"][2]["id"], "quantity": 1}]},
        token=token,
        expected=201,
    )
    ok(close(ret3["total_refund"], 12.00), "devolución total de una línea de ropa")

    status, sale1_after = call(
        "GET", f"/sales/{sale1['id']}", token=token, expected=200
    )
    rice_line = next(
        item for item in sale1_after["items"] if item["product_id"] == rice["id"]
    )
    ok(close(rice_line["returned_quantity"], 0.5), "la venta acumula lo devuelto")
    ok(close(rice_line["available_to_return"], 1.0), "queda saldo por devolver")

    # ------------------------------------------------------------ daños/vencimiento
    status, loss = call(
        "POST",
        "/inventory/losses",
        {
            "product_id": oil["id"],
            "quantity": 1,
            "reason": "Producto vencido",
            "notes": "Se revisó la fecha",
        },
        token=token,
        expected=201,
    )
    ok(close(loss["product"]["stock"], 0), "el producto dañado sale del inventario")

    status, _ = call(
        "POST",
        "/inventory/losses",
        {"product_id": oil["id"], "quantity": 1, "reason": "Otra vez"},
        token=token,
        expected=400,
    )
    ok(status == 400, "no se descuenta más de lo que hay")

    status, movements = call(
        "GET",
        f"/inventory/movements?product_id={rice['id']}",
        token=token,
        expected=200,
    )
    ok(len(movements) >= 4, "se registran los movimientos de inventario")

    # ------------------------------------------------------------------- reportes
    status, report = call(
        "GET",
        "/reports/monthly",
        token=token,
        expected=200,
    )
    ok(report["sales_count"] == 4, "el reporte cuenta cuatro ventas")
    ok(close(report["gross_revenue"], 27.68), "el reporte suma las ventas del mes")
    ok(close(report["returns_refunded"], 13.88), "el reporte resta las devoluciones")
    ok(close(report["total_revenue"], 13.80), "el ingreso neto del mes es correcto")
    ok(close(report["gross_profit"], 8.08), "la ganancia bruta del mes es correcta")
    ok(close(report["returns_profit_reduction"], 4.48), "la ganancia devuelta es correcta")
    ok(close(report["total_profit"], 3.60), "la ganancia neta del mes es correcta")
    ok(close(report["total_items_sold"], 4.5, 3), "los productos vendidos netos son 4,5")

    by_product = {line["product_id"]: line for line in report["products"]}
    ok(close(by_product[rice["id"]]["quantity_sold"], 1.0, 3), "arroz: 1 libra neta")
    ok(close(by_product[rice["id"]]["profit"], 0.15), "arroz: ganancia neta 0,15")
    ok(close(by_product[notebook["id"]]["quantity_sold"], 2.0, 3), "cuadernos: 2 netos")
    ok(close(by_product[notebook["id"]]["profit"], 0.80), "cuadernos: ganancia neta 0,80")
    ok(close(by_product[shirt["id"]]["quantity_sold"], 0.0, 3), "camisa: devuelta por completo")
    ok(close(by_product[oil["id"]]["profit"], 2.50), "aceite: ganancia 2,50")
    ok(close(by_product[milk["id"]]["quantity_sold"], 0.5, 3), "leche: media unidad neta")

    status, low = call("GET", "/reports/low-stock", token=token, expected=200)
    low_names = {product["name"] for product in low}
    ok(
        low_names == {"Cuaderno universitario", "Aceite de cocina", "Leche entera"},
        "el reporte final de agotamiento es correcto",
    )

    status, _ = call("GET", "/reports/monthly?year=2026", token=token, expected=400)
    ok(status == 400, "año sin mes devuelve un 4xx claro")

    # --------------------------------------------------------------------- OpenAPI
    status, spec = call("GET", "/openapi.json", expected=200)
    ok("paths" in spec and "/sales" in spec["paths"], "OpenAPI publicado")
    ok(
        "requestBody" in spec["paths"]["/products"]["post"],
        "OpenAPI documenta el cuerpo de crear producto",
    )
    ok(
        "requestBody" in spec["paths"]["/sales/{sale_id}/returns"]["post"],
        "OpenAPI documenta el cuerpo de devoluciones",
    )

    status, _ = call("GET", "/reports/monthly", expected=401)
    ok(status == 401, "los reportes exigen autenticación")

    print("\nTodas las pruebas pasaron.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nFALLÓ: {exc}", file=sys.stderr)
        raise
