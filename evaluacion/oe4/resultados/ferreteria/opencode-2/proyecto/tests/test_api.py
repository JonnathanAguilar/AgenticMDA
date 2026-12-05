import os

os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["SECRET_KEY"] = "secreto-de-pruebas"
os.environ["ZONA_HORARIA"] = "America/Guayaquil"

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app


@pytest.fixture(autouse=True)
def base_limpia():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def cliente():
    with TestClient(app) as cliente:
        yield cliente


def crear_cuenta(cliente: TestClient, usuario: str = "dueno") -> dict[str, str]:
    respuesta = cliente.post(
        "/auth/registro",
        json={"usuario": usuario, "nombre": "Dueño", "password": "clave123"},
    )
    assert respuesta.status_code == 201, respuesta.text
    return {"Authorization": f"Bearer {respuesta.json()['access_token']}"}


def crear_producto(cliente, cabeceras, **cambios) -> dict:
    datos = {
        "nombre": "Producto de prueba",
        "unidad": "unidad",
        "precio_venta": 10,
        "precio_compra": 6,
        "stock": 10,
        "stock_minimo": 2,
        "iva_porcentaje": 15,
    }
    datos.update(cambios)
    respuesta = cliente.post("/productos", json=datos, headers=cabeceras)
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def crear_proveedor(cliente, cabeceras, nombre="Proveedor Uno") -> dict:
    respuesta = cliente.post(
        "/proveedores", json={"nombre": nombre}, headers=cabeceras
    )
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def test_autenticacion_primera_cuenta_y_usuarios(cliente):
    assert cliente.get("/productos").status_code == 401

    cabeceras = crear_cuenta(cliente)

    otra = cliente.post(
        "/auth/registro",
        json={"usuario": "hijo", "nombre": "Hijo", "password": "clave123"},
    )
    assert otra.status_code == 403
    assert "Ya existe" in otra.json()["detail"]

    malo = cliente.post(
        "/auth/login", json={"usuario": "dueno", "password": "incorrecta"}
    )
    assert malo.status_code == 401

    bueno = cliente.post(
        "/auth/login", json={"usuario": "DUENO", "password": "clave123"}
    )
    assert bueno.status_code == 200
    assert bueno.json()["token_type"] == "bearer"

    creado = cliente.post(
        "/usuarios",
        json={"usuario": "hijo", "nombre": "Hijo", "password": "clave456"},
        headers=cabeceras,
    )
    assert creado.status_code == 201, creado.text
    assert cliente.get("/usuarios", headers=cabeceras).status_code == 200
    assert len(cliente.get("/usuarios", headers=cabeceras).json()) == 2

    assert cliente.get("/auth/me", headers=cabeceras).json()["usuario"] == "dueno"


def test_productos_validaciones_y_edicion(cliente):
    cabeceras = crear_cuenta(cliente)
    producto = crear_producto(cliente, cabeceras, nombre="Martillo 16 oz")

    assert producto["precio_venta"] == 10.0
    assert producto["iva_porcentaje"] == 15
    assert producto["bajo_stock"] is False

    duplicado = cliente.post(
        "/productos",
        json={
            "nombre": "martillo 16 OZ",
            "unidad": "unidad",
            "precio_venta": 1,
            "precio_compra": 1,
            "iva_porcentaje": 15,
        },
        headers=cabeceras,
    )
    assert duplicado.status_code == 409

    iva_invalido = cliente.post(
        "/productos",
        json={
            "nombre": "Otro",
            "unidad": "unidad",
            "precio_venta": 1,
            "precio_compra": 1,
            "iva_porcentaje": 10,
        },
        headers=cabeceras,
    )
    assert iva_invalido.status_code == 422

    negativo = cliente.post(
        "/productos",
        json={
            "nombre": "Negativo",
            "unidad": "unidad",
            "precio_venta": -1,
            "precio_compra": 1,
            "iva_porcentaje": 0,
        },
        headers=cabeceras,
    )
    assert negativo.status_code == 422

    actualizado = cliente.put(
        f"/productos/{producto['id']}",
        json={"stock_minimo": 20, "precio_compra": 8},
        headers=cabeceras,
    )
    assert actualizado.status_code == 200, actualizado.text
    assert actualizado.json()["stock_minimo"] == 20.0
    # El precio de venta conserva el margen anterior: 10 * 8 / 6
    assert actualizado.json()["precio_venta"] == 13.33
    assert cliente.get("/productos", headers=cabeceras).json()[0]["nombre"] == "Martillo 16 oz"


def test_compra_actualiza_inventario_precios_y_ultima_compra(cliente):
    cabeceras = crear_cuenta(cliente)
    producto = crear_producto(
        cliente,
        cabeceras,
        nombre="Cemento gris",
        precio_compra=6,
        precio_venta=9,
        stock=0,
        iva_porcentaje=15,
    )
    proveedor = crear_proveedor(cliente, cabeceras, "Ferretería Central")

    respuesta = cliente.post(
        "/compras",
        json={
            "proveedor_id": proveedor["id"],
            "items": [
                {
                    "producto_id": producto["id"],
                    "cantidad": 10,
                    "costo_unitario": 7.20,
                }
            ],
        },
        headers=cabeceras,
    )
    assert respuesta.status_code == 201, respuesta.text
    compra = respuesta.json()
    assert compra["total"] == 72.0
    assert compra["proveedor"]["nombre"] == "Ferretería Central"

    actualizado = cliente.get(
        f"/productos/{producto['id']}", headers=cabeceras
    ).json()
    assert actualizado["stock"] == 10.0
    assert actualizado["precio_compra"] == 7.2
    assert actualizado["precio_venta"] == 10.8  # 9 * 7.20 / 6

    ultima = cliente.get(
        f"/productos/{producto['id']}/ultima-compra", headers=cabeceras
    )
    assert ultima.status_code == 200, ultima.text
    assert ultima.json()["proveedor"] == "Ferretería Central"
    assert ultima.json()["cantidad"] == 10.0
    assert ultima.json()["costo_unitario"] == 7.2

    segunda = cliente.post(
        "/compras",
        json={
            "proveedor_id": proveedor["id"],
            "items": [
                {
                    "producto_id": producto["id"],
                    "cantidad": 5,
                    "costo_unitario": 8,
                    "precio_venta_nuevo": 12.5,
                }
            ],
        },
        headers=cabeceras,
    )
    assert segunda.status_code == 201, segunda.text
    assert cliente.get(f"/productos/{producto['id']}", headers=cabeceras).json()[
        "precio_venta"
    ] == 12.5

    proveedor_inexistente = cliente.post(
        "/compras",
        json={
            "proveedor_id": 999,
            "items": [
                {"producto_id": producto["id"], "cantidad": 1, "costo_unitario": 1}
            ],
        },
        headers=cabeceras,
    )
    assert proveedor_inexistente.status_code == 404


def test_factura_calcula_descuento_antes_del_iva_y_descuenta_stock(cliente):
    cabeceras = crear_cuenta(cliente)
    con_iva = crear_producto(
        cliente,
        cabeceras,
        nombre="Taladro",
        precio_venta=10,
        stock=10,
        iva_porcentaje=15,
    )
    sin_iva = crear_producto(
        cliente,
        cabeceras,
        nombre="Arena fina",
        unidad="volquetada",
        precio_venta=5,
        stock=10,
        iva_porcentaje=0,
    )

    venta = cliente.post(
        "/ventas",
        json={
            "tipo_comprobante": "factura",
            "cliente": {
                "nombre": "María López",
                "identificacion": "0912345678",
                "telefono": "0991234567",
                "direccion": "Av. Principal 123",
            },
            "descuento_porcentaje": 2,
            "items": [
                {"producto_id": con_iva["id"], "cantidad": 2},
                {"producto_id": sin_iva["id"], "cantidad": 1},
            ],
        },
        headers=cabeceras,
    )
    assert venta.status_code == 201, venta.text
    datos = venta.json()

    assert datos["subtotal"] == 25.0
    assert datos["descuento_monto"] == 0.5
    assert datos["base_imponible"] == 24.5
    assert datos["iva_monto"] == 2.94
    assert datos["total"] == 27.44
    assert datos["numero"].startswith("001-001-")
    assert datos["comprobante"]["estado"] == "AUTORIZADO"
    assert len(datos["comprobante"]["clave_acceso"]) == 49

    assert cliente.get(f"/productos/{con_iva['id']}", headers=cabeceras).json()[
        "stock"
    ] == 8.0
    assert cliente.get(f"/productos/{sin_iva['id']}", headers=cabeceras).json()[
        "stock"
    ] == 9.0

    xml = cliente.get(
        f"/ventas/{datos['id']}/comprobante/xml", headers=cabeceras
    )
    assert xml.status_code == 200
    assert xml.headers["content-type"].startswith("application/xml")
    assert "<factura" in xml.text
    assert "27.44" in xml.text
    assert datos["cliente_telefono"] == "0991234567"


def test_nota_de_venta_no_cobra_iva(cliente):
    cabeceras = crear_cuenta(cliente)
    producto = crear_producto(
        cliente, cabeceras, nombre="Cable", unidad="metro", precio_venta=2, iva_porcentaje=15
    )

    venta = cliente.post(
        "/ventas",
        json={
            "tipo_comprobante": "nota_venta",
            "cliente": {
                "nombre": "Pedro",
                "identificacion": "1712345678",
                "telefono": "",
                "direccion": "",
            },
            "descuento_porcentaje": 3,
            "items": [{"producto_id": producto["id"], "cantidad": 5}],
        },
        headers=cabeceras,
    )
    assert venta.status_code == 201, venta.text
    datos = venta.json()
    assert datos["numero"].startswith("NV-001-")
    assert datos["subtotal"] == 10.0
    assert datos["descuento_monto"] == 0.3
    assert datos["iva_monto"] == 0.0
    assert datos["total"] == 9.7
    assert datos["comprobante"] is None
    assert cliente.get(
        f"/ventas/{datos['id']}/comprobante", headers=cabeceras
    ).status_code == 404


def test_descuento_solo_2_o_3_por_ciento(cliente):
    cabeceras = crear_cuenta(cliente)
    producto = crear_producto(cliente, cabeceras)
    respuesta = cliente.post(
        "/ventas",
        json={
            "tipo_comprobante": "factura",
            "cliente": {"nombre": "Cliente", "identificacion": "1"},
            "descuento_porcentaje": 5,
            "items": [{"producto_id": producto["id"], "cantidad": 1}],
        },
        headers=cabeceras,
    )
    assert respuesta.status_code == 422


def test_stock_insuficiente_y_prestamo(cliente):
    cabeceras = crear_cuenta(cliente)
    producto = crear_producto(
        cliente, cabeceras, nombre="Foco LED", precio_venta=3, stock=2, stock_minimo=5
    )

    sin_stock = cliente.post(
        "/ventas",
        json={
            "tipo_comprobante": "factura",
            "cliente": {"nombre": "Cliente", "identificacion": "1"},
            "items": [{"producto_id": producto["id"], "cantidad": 3}],
        },
        headers=cabeceras,
    )
    assert sin_stock.status_code == 409
    assert "stock suficiente" in sin_stock.json()["detail"]
    assert cliente.get(f"/productos/{producto['id']}", headers=cabeceras).json()[
        "stock"
    ] == 2.0

    sin_amigo = cliente.post(
        "/ventas",
        json={
            "tipo_comprobante": "factura",
            "cliente": {"nombre": "Cliente", "identificacion": "1"},
            "permitir_prestamo": True,
            "items": [{"producto_id": producto["id"], "cantidad": 3}],
        },
        headers=cabeceras,
    )
    assert sin_amigo.status_code == 400

    con_prestamo = cliente.post(
        "/ventas",
        json={
            "tipo_comprobante": "factura",
            "cliente": {"nombre": "Cliente", "identificacion": "1"},
            "permitir_prestamo": True,
            "amigo_nombre": "Don Luis",
            "items": [{"producto_id": producto["id"], "cantidad": 3}],
        },
        headers=cabeceras,
    )
    assert con_prestamo.status_code == 201, con_prestamo.text
    datos = con_prestamo.json()
    assert datos["total"] == 10.35
    assert cliente.get(f"/productos/{producto['id']}", headers=cabeceras).json()[
        "stock"
    ] == 0.0
    assert len(datos["prestamos"]) == 1
    prestamo = datos["prestamos"][0]
    assert prestamo["cantidad"] == 1.0
    assert prestamo["amigo_nombre"] == "Don Luis"
    assert prestamo["estado"] == "pendiente"

    no_alcanza = cliente.post(
        f"/prestamos/{prestamo['id']}/devolver", headers=cabeceras
    )
    assert no_alcanza.status_code == 400

    compra = cliente.post(
        "/compras",
        json={
            "proveedor_id": crear_proveedor(cliente, cabeceras)["id"],
            "items": [
                {"producto_id": producto["id"], "cantidad": 1, "costo_unitario": 2}
            ],
        },
        headers=cabeceras,
    )
    assert compra.status_code == 201, compra.text

    devuelto = cliente.post(
        f"/prestamos/{prestamo['id']}/devolver", headers=cabeceras
    )
    assert devuelto.status_code == 200, devuelto.text
    assert devuelto.json()["estado"] == "devuelto"
    assert cliente.get(f"/productos/{producto['id']}", headers=cabeceras).json()[
        "stock"
    ] == 0.0

    repetido = cliente.post(
        f"/prestamos/{prestamo['id']}/devolver", headers=cabeceras
    )
    assert repetido.status_code == 400


def test_proforma_no_aparta_stock_y_conversion_usa_precio_vigente(cliente):
    cabeceras = crear_cuenta(cliente)
    producto = crear_producto(
        cliente, cabeceras, nombre="Tubo PVC", unidad="metro", precio_venta=10, stock=10
    )
    validez = "2099-12-31"

    proforma = cliente.post(
        "/proformas",
        json={
            "cliente": {
                "nombre": "Constructora ABC",
                "identificacion": "1790012345001",
                "telefono": "022345678",
                "direccion": "Obra norte",
            },
            "fecha_validez": validez,
            "descuento_porcentaje": 2,
            "items": [{"producto_id": producto["id"], "cantidad": 2}],
        },
        headers=cabeceras,
    )
    assert proforma.status_code == 201, proforma.text
    datos = proforma.json()
    assert datos["total"] == 22.54
    assert datos["vencida"] is False
    assert datos["numero"].startswith("PRO-001-")
    assert cliente.get(f"/productos/{producto['id']}", headers=cabeceras).json()[
        "stock"
    ] == 10.0

    cliente.put(
        f"/productos/{producto['id']}",
        json={"precio_venta": 20},
        headers=cabeceras,
    )

    conversion = cliente.post(
        f"/proformas/{datos['id']}/convertir",
        json={"tipo_comprobante": "nota_venta"},
        headers=cabeceras,
    )
    assert conversion.status_code == 201, conversion.text
    venta = conversion.json()
    assert venta["subtotal"] == 40.0
    assert venta["base_imponible"] == 39.2
    assert venta["iva_monto"] == 0.0
    assert venta["total"] == 39.2
    assert cliente.get(f"/productos/{producto['id']}", headers=cabeceras).json()[
        "stock"
    ] == 8.0

    vencida = cliente.post(
        "/proformas",
        json={
            "cliente": {"nombre": "Cliente", "identificacion": "1"},
            "fecha_validez": "2020-01-01",
            "items": [{"producto_id": producto["id"], "cantidad": 1}],
        },
        headers=cabeceras,
    )
    assert vencida.status_code == 422


def test_reportes_del_dia_mes_y_stock_bajo(cliente):
    cabeceras = crear_cuenta(cliente)
    producto = crear_producto(
        cliente,
        cabeceras,
        nombre="Clavos",
        precio_venta=4,
        precio_compra=2,
        stock=5,
        stock_minimo=5,
        iva_porcentaje=5,
    )
    proveedor = crear_proveedor(cliente, cabeceras)

    compra = cliente.post(
        "/compras",
        json={
            "proveedor_id": proveedor["id"],
            "items": [
                {"producto_id": producto["id"], "cantidad": 10, "costo_unitario": 2}
            ],
        },
        headers=cabeceras,
    )
    assert compra.status_code == 201

    venta = cliente.post(
        "/ventas",
        json={
            "tipo_comprobante": "factura",
            "cliente": {"nombre": "Cliente", "identificacion": "1"},
            "items": [{"producto_id": producto["id"], "cantidad": 2}],
        },
        headers=cabeceras,
    )
    assert venta.status_code == 201, venta.text

    gasto = cliente.post(
        "/gastos",
        json={"concepto": "Arriendo", "monto": 100},
        headers=cabeceras,
    )
    assert gasto.status_code == 201, gasto.text

    bajo = cliente.get("/reportes/stock-bajo", headers=cabeceras)
    assert bajo.status_code == 200
    assert bajo.json() == []

    dia = cliente.get("/reportes/dia", headers=cabeceras)
    assert dia.status_code == 200, dia.text
    reporte = dia.json()
    assert reporte["ventas_cantidad"] == 1
    assert reporte["ventas_total"] == 8.4
    assert reporte["compras_cantidad"] == 1
    assert reporte["compras_total"] == 20.0
    assert reporte["ventas"][0]["cliente_nombre"] == "Cliente"
    assert reporte["compras"][0]["proveedor"] == proveedor["nombre"]

    mes = cliente.get("/reportes/mes", headers=cabeceras)
    assert mes.status_code == 200, mes.text
    resumen = mes.json()
    assert resumen["ingresos"] == 8.4
    assert resumen["egresos"] == 100.0
    assert resumen["utilidad"] == -91.6
    assert resumen["compras_total"] == 20.0
    assert len(resumen["gastos"]) == 1

    # Bajar el stock del producto para que entre en la alerta diaria.
    cliente.post(
        "/ventas",
        json={
            "tipo_comprobante": "nota_venta",
            "cliente": {"nombre": "Cliente", "identificacion": "1"},
            "items": [{"producto_id": producto["id"], "cantidad": 8}],
        },
        headers=cabeceras,
    )
    bajo = cliente.get("/reportes/stock-bajo", headers=cabeceras).json()
    assert len(bajo) == 1
    assert bajo[0]["stock"] == 5.0


def test_openapi_publica_cuerpos_y_seguridad(cliente):
    respuesta = cliente.get("/openapi.json")
    assert respuesta.status_code == 200
    esquema = respuesta.json()
    assert "/ventas" in esquema["paths"]
    assert "post" in esquema["paths"]["/ventas"]
    assert "requestBody" in esquema["paths"]["/ventas"]["post"]
    assert "requestBody" in esquema["paths"]["/productos"]["post"]
    assert "requestBody" in esquema["paths"]["/auth/login"]["post"]
    assert "HTTPBearer" in esquema["components"]["securitySchemes"]

    raiz = cliente.get("/")
    assert raiz.status_code == 200
    assert raiz.json()["estado"] == "ok"
