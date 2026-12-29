"""Prueba de humo de punta a punta contra una instancia recién arrancada.

Uso:
    python tests/smoke_test.py [http://127.0.0.1:8000]

No usa dependencias externas (solo la biblioteca estándar). Recorre los flujos
principales del negocio y comprueba cálculos de ganancia, devoluciones y existencias.
"""

import json
import sys
import urllib.error
import urllib.request
from datetime import datetime

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
TOKEN = None
_SIN_TOKEN = object()


def llamar(metodo: str, ruta: str, cuerpo=None, token=_SIN_TOKEN, esperado=200):
    if token is _SIN_TOKEN:
        token = TOKEN
    datos = None
    headers = {}
    if cuerpo is not None:
        datos = json.dumps(cuerpo).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    peticion = urllib.request.Request(BASE + ruta, data=datos, headers=headers, method=metodo)
    try:
        with urllib.request.urlopen(peticion, timeout=30) as respuesta:
            estado = respuesta.status
            texto = respuesta.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        estado = error.code
        texto = error.read().decode("utf-8")
    except urllib.error.URLError as error:
        raise AssertionError(f"No se pudo conectar con la API: {error}") from error

    contenido = json.loads(texto) if texto else None
    if estado != esperado:
        raise AssertionError(
            f"{metodo} {ruta}: esperaba {esperado}, obtuve {estado}: {contenido}"
        )
    return contenido


def comprobar(condicion, mensaje):
    if not condicion:
        raise AssertionError(mensaje)


def main():
    global TOKEN

    print("1. Salud y OpenAPI")
    salud = llamar("GET", "/salud")
    comprobar(salud["estado"] == "ok", "La base de datos debe estar conectada")
    openapi = llamar("GET", "/openapi.json")
    comprobar("/ventas" in openapi["paths"], "OpenAPI debe incluir /ventas")
    comprobar(
        openapi["paths"]["/ventas"]["post"].get("requestBody") is not None,
        "POST /ventas debe documentar su cuerpo",
    )
    comprobar(
        openapi["paths"]["/auth/registro"]["post"].get("requestBody") is not None,
        "POST /auth/registro debe documentar su cuerpo",
    )
    comprobar(
        openapi["paths"]["/auth/registro"]["post"].get("security") is None,
        "POST /auth/registro debe ser público para crear la primera cuenta",
    )

    print("2. Primera cuenta y autenticación")
    registro = llamar(
        "POST",
        "/auth/registro",
        {"nombre": "María Reina", "usuario": "maria", "password": "secreto123"},
        token=None,
        esperado=201,
    )
    TOKEN = registro["access_token"]
    llamar(
        "POST",
        "/auth/registro",
        {"nombre": "Intruso", "usuario": "intruso", "password": "secreto123"},
        token=None,
        esperado=401,
    )
    llamar("GET", "/productos", token=None, esperado=401)
    llamar(
        "POST",
        "/auth/registro",
        {"nombre": "Esposo", "usuario": "esposo", "password": "secreto123"},
        esperado=201,
    )
    llamar(
        "POST",
        "/auth/login",
        {"usuario": "maria", "password": "incorrecta"},
        token=None,
        esperado=401,
    )
    sesion = llamar(
        "POST",
        "/auth/login",
        {"usuario": "MARIA", "password": "secreto123"},
        token=None,
    )
    TOKEN = sesion["access_token"]
    yo = llamar("GET", "/auth/me")
    comprobar(yo["usuario"] == "maria", "El usuario autenticado debe ser maria")

    print("3. Proveedores")
    proveedor_ruc = llamar(
        "POST",
        "/proveedores",
        {
            "nombre": "Distribuidora El Cisne",
            "ruc": "0912345678001",
            "celular": "0991234567",
        },
        esperado=201,
    )
    comprobar(proveedor_ruc["tipo_documento"] == "ruc", "Debe reconocer un RUC")
    comprobar(
        proveedor_ruc["ruc"] == "0912345678001", "Debe devolver el RUC registrado"
    )
    proveedor_cedula = llamar(
        "POST",
        "/proveedores",
        {
            "nombre": "Rosa Paredes",
            "documento": "0912345678",
            "celular": "0987654321",
        },
        esperado=201,
    )
    comprobar(
        proveedor_cedula["tipo_documento"] == "cedula", "Debe reconocer una cédula"
    )
    llamar(
        "POST",
        "/proveedores",
        {
            "nombre": "Duplicado",
            "documento": "0912345678001",
            "celular": "0991234567",
        },
        esperado=409,
    )
    llamar(
        "POST",
        "/proveedores",
        {"nombre": "Malo", "documento": "123", "celular": "0991234567"},
        esperado=422,
    )
    llamar(
        "POST",
        "/proveedores",
        {"nombre": "Malo", "documento": "0912345678", "celular": "099123456"},
        esperado=422,
    )

    print("4. Productos")
    arroz = llamar(
        "POST",
        "/productos",
        {
            "nombre": "Arroz flor",
            "categoria": "abarrotes",
            "precio_venta": 1.25,
            "precio_compra": 0.90,
            "cantidad": 10,
            "unidad_medida": "libra",
            "proveedor_id": proveedor_ruc["id"],
        },
        esperado=201,
    )
    comprobar(abs(arroz["cantidad"] - 10) < 1e-9, "Existencia inicial de arroz")
    cuaderno = llamar(
        "POST",
        "/productos",
        {
            "nombre": "Cuaderno universitario",
            "categoria": "papeleria",
            "precio_venta": 2.00,
            "precio_compra": 1.20,
            "cantidad": 5,
            "unidad_medida": "unidad",
            "proveedor_id": proveedor_cedula["id"],
        },
        esperado=201,
    )
    camiseta_m = llamar(
        "POST",
        "/productos",
        {
            "nombre": "Camiseta básica",
            "categoria": "ropa",
            "talla": "M",
            "color": "Rojo",
            "precio_venta": 12.00,
            "precio_compra": 7.00,
            "cantidad": 3,
            "unidad_medida": "unidad",
        },
        esperado=201,
    )
    camiseta_l = llamar(
        "POST",
        "/productos",
        {
            "nombre": "Camiseta básica",
            "categoria": "ropa",
            "talla": "L",
            "color": "Rojo",
            "precio_venta": 12.00,
            "precio_compra": 7.00,
            "cantidad": 2,
            "unidad_medida": "unidad",
        },
        esperado=201,
    )
    comprobar(
        camiseta_m["id"] != camiseta_l["id"],
        "Cada talla/color de ropa debe ser un producto distinto",
    )
    aceite = llamar(
        "POST",
        "/productos",
        {
            "nombre": "Aceite girasol",
            "categoria": "abarrotes",
            "precio_venta": 3.50,
            "precio_compra": 2.50,
            "cantidad": 4,
            "unidad_medida": "litro",
        },
        esperado=201,
    )
    sal = llamar(
        "POST",
        "/productos",
        {
            "nombre": "Sal de mesa",
            "categoria": "abarrotes",
            "precio_venta": 0.80,
            "precio_compra": 0.50,
            "cantidad": 0,
            "unidad_medida": "libra",
        },
        esperado=201,
    )
    jugo = llamar(
        "POST",
        "/productos",
        {
            "nombre": "Jugo de naranja",
            "categoria": "Abarrotes",
            "precio_venta": 5.50,
            "precio_compra": 4.00,
            "cantidad": 2,
            "unidad_medida": "galón",
        },
        esperado=201,
    )
    comprobar(jugo["unidad_medida"] == "galon", "Debe normalizar la unidad galón")

    print("5. Inventario inicial y compra")
    inicial = llamar(
        "POST",
        "/inventario/inicial",
        {"items": [{"producto_id": sal["id"], "cantidad": 2, "precio_compra": 0.55}]},
        esperado=200,
    )
    comprobar(
        len(inicial["movimientos"]) == 1, "Debe registrar el movimiento inicial"
    )
    sal = llamar("GET", f"/productos/{sal['id']}")
    comprobar(abs(sal["cantidad"] - 2) < 1e-9, "La sal debe tener 2 libras")
    comprobar(
        abs(sal["precio_compra"] - 0.55) < 1e-9,
        "El inventario inicial actualiza el precio de compra",
    )
    compra = llamar(
        "POST",
        "/compras",
        {
            "proveedor_id": proveedor_ruc["id"],
            "nota": "Pedido de arroz",
            "items": [
                {"producto_id": arroz["id"], "cantidad": 20, "precio_unitario": 1.10}
            ],
        },
        esperado=201,
    )
    comprobar(abs(compra["total"] - 22.00) < 1e-9, "Total de compra incorrecto")
    arroz = llamar("GET", f"/productos/{arroz['id']}")
    comprobar(abs(arroz["cantidad"] - 30) < 1e-9, "La compra debe subir la existencia")
    comprobar(
        abs(arroz["precio_compra"] - 1.10) < 1e-9,
        "La compra actualiza el precio de compra",
    )
    comprobar(
        any(p["id"] == proveedor_ruc["id"] for p in arroz["proveedores"]),
        "La compra debe asociar el proveedor al producto",
    )

    print("6. Ventas y validación de existencia")
    llamar(
        "POST",
        "/ventas",
        {"cliente": "Prueba", "items": [{"producto_id": arroz["id"], "cantidad": 999}]},
        esperado=400,
    )
    venta = llamar(
        "POST",
        "/ventas",
        {
            "cliente": "Cliente de la comunidad",
            "items": [
                {"producto_id": arroz["id"], "cantidad": 2.5},
                {"producto_id": cuaderno["id"], "cantidad": 1},
                {"producto_id": camiseta_m["id"], "cantidad": 1},
                {"producto_id": aceite["id"], "cantidad": 0.5},
            ],
        },
        esperado=201,
    )
    comprobar(venta["numero"] == 1, f"La venta debe numerarse 1, fue {venta['numero']}")
    comprobar(
        abs(venta["total"] - 18.88) < 1e-9,
        f"Total de la venta incorrecto: {venta['total']}",
    )
    comprobar(venta["cliente"] == "Cliente de la comunidad", "Debe guardar el cliente")
    arroz = llamar("GET", f"/productos/{arroz['id']}")
    comprobar(abs(arroz["cantidad"] - 27.5) < 1e-9, "La venta descuenta existencia")

    print("7. Devolución parcial")
    devolucion = llamar(
        "POST",
        f"/ventas/{venta['id']}/devoluciones",
        {
            "motivo": "El cliente devolvió parte del arroz",
            "items": [{"producto_id": arroz["id"], "cantidad": 1}],
        },
        esperado=201,
    )
    comprobar(
        abs(devolucion["total"] - 1.25) < 1e-9,
        "Debe devolver exactamente lo pagado por la libra de arroz",
    )
    comprobar(
        devolucion["venta_numero"] == 1,
        "La devolución debe indicar el número de venta",
    )
    arroz = llamar("GET", f"/productos/{arroz['id']}")
    comprobar(
        abs(arroz["cantidad"] - 28.5) < 1e-9,
        "El producto devuelto vuelve al inventario",
    )
    llamar(
        "POST",
        f"/ventas/{venta['id']}/devoluciones",
        {"items": [{"producto_id": arroz["id"], "cantidad": 2}]},
        esperado=400,
    )
    venta = llamar("GET", f"/ventas/{venta['id']}")
    linea_arroz = next(i for i in venta["items"] if i["producto_id"] == arroz["id"])
    comprobar(
        abs(linea_arroz["cantidad_devuelta"] - 1) < 1e-9,
        "La venta debe reflejar la cantidad devuelta",
    )
    comprobar(
        abs(linea_arroz["costo_unitario"] - 1.10) < 1e-9,
        "La venta debe guardar el costo al momento de vender",
    )

    print("8. Merma y segunda venta")
    llamar(
        "POST",
        "/mermas",
        {
            "producto_id": cuaderno["id"],
            "cantidad": 1,
            "motivo": "Cuaderno dañado por humedad",
        },
        esperado=201,
    )
    llamar(
        "POST",
        "/mermas",
        {
            "producto_id": cuaderno["id"],
            "cantidad": 99,
            "motivo": "Imposible",
        },
        esperado=400,
    )
    venta2 = llamar(
        "POST",
        "/ventas",
        {"items": [{"producto_id": sal["id"], "cantidad": 1}]},
        esperado=201,
    )
    comprobar(venta2["numero"] == 2, "La segunda venta debe ser consecutiva")
    comprobar(abs(venta2["total"] - 0.80) < 1e-9, "Total de la segunda venta")
    sal = llamar("GET", f"/productos/{sal['id']}")
    comprobar(abs(sal["cantidad"] - 1) < 1e-9, "Existencia de sal tras la venta")

    print("9. Reporte mensual")
    fecha = datetime.fromisoformat(venta["fecha"].replace("Z", "+00:00"))
    reporte = llamar(
        "GET", f"/reportes/mensual?anio={fecha.year}&mes={fecha.month}"
    )
    comprobar(reporte["numero_ventas"] == 2, "El mes debe tener 2 ventas")
    comprobar(reporte["numero_devoluciones"] == 1, "El mes debe tener 1 devolución")
    comprobar(
        abs(reporte["total_ventas"] - 19.68) < 1e-9,
        f"Ventas del mes: {reporte['total_ventas']}",
    )
    comprobar(
        abs(reporte["total_devoluciones"] - 1.25) < 1e-9,
        "Devoluciones del mes incorrectas",
    )
    comprobar(
        abs(reporte["ventas_netas"] - 18.43) < 1e-9,
        f"Ventas netas: {reporte['ventas_netas']}",
    )
    comprobar(
        abs(reporte["ganancia_total"] - 6.78) < 1e-9,
        f"Ganancia total: {reporte['ganancia_total']}",
    )
    comprobar(
        abs(reporte["productos_vendidos_total"] - 5.0) < 1e-9,
        f"Productos vendidos: {reporte['productos_vendidos_total']}",
    )
    por_producto = {p["producto_id"]: p for p in reporte["productos"]}
    comprobar(
        abs(por_producto[arroz["id"]]["cantidad_vendida"] - 1.5) < 1e-9,
        "Arroz neto vendido: 1.5 libras",
    )
    comprobar(
        abs(por_producto[arroz["id"]]["ganancia"] - 0.23) < 1e-9,
        f"Ganancia del arroz: {por_producto[arroz['id']]['ganancia']}",
    )
    comprobar(
        abs(por_producto[cuaderno["id"]]["cantidad_vendida"] - 1) < 1e-9,
        "Cuaderno vendido: 1",
    )
    comprobar(
        abs(por_producto[cuaderno["id"]]["ganancia"] - 0.80) < 1e-9,
        "Ganancia del cuaderno: 0.80",
    )
    comprobar(
        abs(por_producto[camiseta_m["id"]]["ganancia"] - 5.00) < 1e-9,
        "Ganancia de la camiseta: 5.00",
    )
    comprobar(
        abs(por_producto[aceite["id"]]["ganancia"] - 0.50) < 1e-9,
        "Ganancia del aceite: 0.50",
    )
    comprobar(
        abs(por_producto[sal["id"]]["ganancia"] - 0.25) < 1e-9,
        "Ganancia de la sal: 0.25 (costo del inventario inicial)",
    )

    vacio = llamar("GET", "/reportes/mensual?anio=2020&mes=1")
    comprobar(vacio["ganancia_total"] == 0, "Un mes sin ventas debe dar ganancia 0")
    comprobar(vacio["productos"] == [], "Un mes sin ventas no debe listar productos")
    actual = llamar("GET", "/reportes/mensual")
    comprobar(
        abs(actual["ganancia_total"] - reporte["ganancia_total"]) < 1e-9,
        "Sin parámetros debe usar el mes actual",
    )

    print("10. Productos por agotarse")
    agotandose = llamar("GET", "/reportes/agotandose")
    ids = {p["id"] for p in agotandose}
    comprobar(cuaderno["id"] in ids, "El cuaderno (3) debe estar por agotarse")
    comprobar(camiseta_l["id"] in ids, "La camiseta L (2) debe estar por agotarse")
    comprobar(jugo["id"] in ids, "El jugo (2) debe estar por agotarse")
    comprobar(sal["id"] in ids, "La sal (1) debe estar por agotarse")
    comprobar(arroz["id"] not in ids, "El arroz (28.5) no debe estar por agotarse")
    comprobar(all(p["cantidad"] <= 3 for p in agotandose), "Umbral de 3 unidades")
    comprobar(
        all(p["en_agotamiento"] for p in agotandose),
        "La marca en_agotamiento debe ser verdadera",
    )

    print("11. Devolución total de la segunda venta")
    devolucion2 = llamar(
        "POST",
        f"/ventas/{venta2['id']}/devoluciones",
        {"items": [{"venta_item_id": venta2["items"][0]["id"], "cantidad": 1}]},
        esperado=201,
    )
    comprobar(
        abs(devolucion2["total"] - 0.80) < 1e-9,
        "La devolución total reembolsa el precio pagado",
    )
    reporte2 = llamar(
        "GET", f"/reportes/mensual?anio={fecha.year}&mes={fecha.month}"
    )
    sal_fila = next(
        p for p in reporte2["productos"] if p["producto_id"] == sal["id"]
    )
    comprobar(sal_fila["cantidad_vendida"] == 0, "La sal quedó totalmente devuelta")
    comprobar(sal_fila["ganancia"] == 0, "La ganancia de la sal quedó en cero")
    comprobar(
        abs(reporte2["ganancia_total"] - 6.53) < 1e-9,
        f"Ganancia tras devolución total: {reporte2['ganancia_total']}",
    )

    print("12. Bitácora de inventario")
    movimientos = llamar("GET", f"/inventario/movimientos?producto_id={arroz['id']}")
    tipos = [m["tipo"] for m in movimientos]
    for tipo in ("inventario_inicial", "compra", "venta", "devolucion"):
        comprobar(tipo in tipos, f"Debe haber movimiento de tipo {tipo}")
    comprobar(
        abs(sum(float(m["cantidad"]) for m in movimientos) - arroz["cantidad"]) < 1e-9,
        "La suma de la bitácora debe coincidir con la existencia actual",
    )

    print("\nTodas las pruebas de humo pasaron correctamente.")


if __name__ == "__main__":
    main()
