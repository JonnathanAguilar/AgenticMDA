"""Pruebas de concurrencia: no se puede vender ni devolver de más.

Se ejecuta contra una API en marcha:
    python tests/concurrency_test.py
"""

import json
import os
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")
USERNAME = os.getenv("TEST_USER", "duena")
PASSWORD = os.getenv("TEST_PASSWORD", "cisne123")


def call(method, path, body=None, token=None):
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(
        f"{API_URL}{path}", data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, json.loads(response.read().decode() or "null")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode() or "null")


def main():
    status, login = call("POST", "/auth/login", {"username": USERNAME, "password": PASSWORD})
    if status != 200:
        print("No se pudo iniciar sesión; corra primero tests/smoke_test.py")
        return 1
    token = login["access_token"]

    status, product = call(
        "POST",
        "/products",
        {
            "name": "Producto concurrente",
            "sale_price": 1,
            "purchase_price": 0.5,
            "stock": 10,
            "unit": "unidad",
        },
        token,
    )
    assert status == 201, (status, product)

    def sell(_):
        return call(
            "POST", "/sales", {"items": [{"product_id": product["id"], "quantity": 1}]}, token
        )[0]

    with ThreadPoolExecutor(max_workers=10) as pool:
        statuses = list(pool.map(sell, range(20)))

    successes = statuses.count(201)
    status, current = call("GET", f"/products/{product['id']}", token=token)

    print(f"Ventas simultáneas: {successes} exitosas, {statuses.count(400)} rechazadas")
    print(f"Existencia final: {current['stock']}")
    assert successes == 10, statuses
    assert float(current["stock"]) == 0, current
    assert all(code in (201, 400) for code in statuses), statuses

    # Devoluciones simultáneas sobre la misma venta: solo una puede pasar.
    status, sale = call(
        "POST", "/sales", {"items": [{"product_id": product["id"], "quantity": 1}]}, token
    )
    assert status == 400, sale  # ya no hay existencia

    _, product2 = call(
        "POST",
        "/products",
        {"name": "Devolución concurrente", "sale_price": 1, "purchase_price": 0.5,
         "stock": 1, "unit": "unidad"},
        token,
    )
    _, sale2 = call(
        "POST", "/sales", {"items": [{"product_id": product2["id"], "quantity": 1}]}, token
    )

    def give_back(_):
        return call(
            "POST",
            f"/sales/{sale2['id']}/returns",
            {"items": [{"product_id": product2["id"], "quantity": 1}]},
            token,
        )[0]

    with ThreadPoolExecutor(max_workers=5) as pool:
        return_statuses = list(pool.map(give_back, range(5)))

    print(
        f"Devoluciones simultáneas: {return_statuses.count(201)} exitosa(s), "
        f"{return_statuses.count(400)} rechazadas"
    )
    assert return_statuses.count(201) == 1, return_statuses
    assert all(code in (201, 400) for code in return_statuses), return_statuses

    _, after = call("GET", f"/products/{product2['id']}", token=token)
    assert float(after["stock"]) == 1, after

    print("Pruebas de concurrencia correctas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
