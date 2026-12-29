# Reina del Cisne — Backend

API REST para la tienda rural **Reina del Cisne** (abarrotes, papelería y ropa).
Construida con **Python 3.12 + FastAPI + SQLAlchemy 2** sobre **PostgreSQL 16**.

## Arranque

```bash
docker compose up --build
```

La API queda en <http://127.0.0.1:8000>. Puede cambiar el puerto con la variable
`PUERTO_API`:

```bash
PUERTO_API=8080 docker compose up --build
```

- Documentación interactiva: <http://127.0.0.1:8000/docs>
- OpenAPI: <http://127.0.0.1:8000/openapi.json>
- Estado: <http://127.0.0.1:8000/health>

La base arranca vacía: no hay datos de ejemplo ni cuentas precargadas. Las tablas
se crean automáticamente al iniciar la aplicación.

## Primer uso

1. Crear la primera cuenta (solo funciona mientras no exista ninguna):

```bash
curl -X POST http://127.0.0.1:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"username": "duena", "password": "cisne123", "full_name": "Dueña"}'
```

2. Iniciar sesión:

```bash
curl -X POST http://127.0.0.1:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username": "duena", "password": "cisne123"}'
```

3. Enviar el token en las demás peticiones:

```
Authorization: Bearer <access_token>
```

Las cuentas adicionales se crean con `POST /users` (cualquier persona autenticada
puede hacerlo). No hay roles: todas las personas de la tienda tienen los mismos
permisos.

## Operaciones principales

| Método | Ruta | Descripción |
| --- | --- | --- |
| POST | `/auth/register` | Crea la primera cuenta (solo con la base vacía) |
| POST | `/auth/login` | Inicia sesión y entrega el token |
| GET | `/auth/me` | Cuenta actual |
| GET/POST | `/users` | Lista y crea cuentas |
| GET/POST | `/suppliers` | Proveedores (RUC de 13 o cédula de 10 dígitos, celular de 10) |
| GET/PUT/DELETE | `/suppliers/{id}` | Consulta, edición y baja de proveedores |
| GET/POST | `/products` | Productos (precio de venta, de compra, existencia y unidad) |
| GET/PUT/DELETE | `/products/{id}` | Consulta, edición y baja lógica |
| POST | `/purchases` | Compra: sube existencia y fija el precio de compra |
| GET | `/purchases` | Lista de compras |
| POST | `/sales` | Venta: número consecutivo, fecha y total automáticos |
| GET | `/sales` | Lista de ventas |
| GET | `/sales/{id}` | Detalle de una venta con sus devoluciones |
| POST | `/sales/{id}/returns` | Devolución total o parcial |
| POST | `/inventory/initial` | Inventario inicial con el precio de compra |
| POST | `/inventory/adjustments` | Descuento por dañado o vencido, con motivo |
| GET | `/inventory/adjustments` | Historial de descuentos |
| GET | `/reports/monthly?year=2026&month=11` | Ganancia y productos vendidos del mes |
| GET | `/reports/low-stock` | Productos con existencia de 3 o menos |

## Reglas de negocio implementadas

- Las cantidades admiten decimales (hasta 3 decimales): media libra, 1,5 kilos, etc.
- Unidades permitidas: `libra`, `kilo`, `unidad`, `galon`, `litro`.
- En ropa, cada combinación de prenda, talla y color es un producto independiente
  (campos opcionales `size` y `color`); también se puede guardar `expiry_date`.
- Un producto puede tener varios proveedores; al registrar una compra se vincula
  automáticamente el proveedor.
- La existencia **solo** sube con compras, inventario inicial o devoluciones, y
  baja con ventas o descuentos por daño/vencimiento.
- Una venta no se registra si algún producto no tiene existencia suficiente
  (respuesta `400` con el detalle).
- Los precios de venta se toman del catálogo; no hay descuentos ni crédito.
- La ganancia usa el costo que tenía el producto al momento de la venta
  (`unit_cost` guardado en cada línea). Las devoluciones devuelven el precio
  pagado y restan la ganancia y las cantidades vendidas.
- El IVA no se calcula ni se muestra: los precios ya lo incluyen cuando aplica.
- Productos con existencia `<= 3` aparecen en `/reports/low-stock`.
- Las reglas que impiden una operación responden `4xx` con un mensaje claro
  (por ejemplo `400` por existencia insuficiente, `404` por producto inexistente,
  `409` por datos duplicados).

## Estructura

```
app/
  main.py          # FastAPI, creación de tablas y /health
  config.py        # configuración, zona horaria, redondeos
  database.py      # engine y sesión de SQLAlchemy
  models.py        # tablas
  schemas.py       # cuerpos y respuestas (OpenAPI)
  security.py      # bcrypt + JWT
  deps.py          # usuario autenticado
  routers/         # auth, suppliers, products, purchases, sales, inventory, reports
tests/
  smoke_test.py    # prueba de humo de la API completa
```

## Prueba de humo

Con los contenedores levantados:

```bash
docker compose exec app python tests/smoke_test.py
```

Recorre registro, proveedores, productos, compras, ventas, devoluciones,
inventario e informes, y comprueba las reglas principales.

También hay una prueba de concurrencia (ventas y devoluciones simultáneas):

```bash
docker compose exec app python tests/concurrency_test.py
```
