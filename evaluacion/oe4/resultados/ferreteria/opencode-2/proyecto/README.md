# Ferretería - Backend

API REST en Python (FastAPI + SQLAlchemy) sobre PostgreSQL 16 para la gestión
diaria de una ferretería de barrio.

## Arranque

```bash
docker compose up --build
```

La API queda disponible en `http://127.0.0.1:8000` (o en el puerto indicado en
`PUERTO_API`). La base de datos arranca vacía, sin usuarios ni datos de ejemplo.
Las tablas se crean automáticamente al iniciar la aplicación.

Documentación interactiva:

- Swagger UI: `http://127.0.0.1:8000/docs`
- OpenAPI: `http://127.0.0.1:8000/openapi.json`

Si el puerto 8000 está ocupado en el equipo:

```bash
PUERTO_API=8030 docker compose up --build
```

En PowerShell: `$env:PUERTO_API="8030"; docker compose up --build`.

## Primer uso

1. Crear la primera cuenta con `POST /auth/registro`. Solo se permite mientras no
   exista ninguna cuenta. Devuelve el token Bearer.
2. Crear las cuentas de los hijos con `POST /usuarios` (requiere token). Todos los
   usuarios tienen las mismas actividades.
3. Enviar el token en las demás peticiones:

```
Authorization: Bearer <token>
```

Credenciales iniciales de base de datos del contenedor: usuario `postgres`, clave
`postgres`, base `app`.

## Reglas de negocio implementadas

- **IVA**: cada producto usa 0 %, 5 % o 15 %.
- **Descuento**: solo 0 %, 2 % o 3 %, calculado sobre el subtotal antes del IVA.
- **Factura**: aplica el IVA de cada producto y genera comprobante electrónico con
  XML y clave de acceso de 49 dígitos.
- **Nota de venta**: no cobra IVA y no genera comprobante electrónico.
- **Inventario**: las compras suman stock y las ventas lo descuentan.
- **Precios**: al registrar una compra con costo distinto, se actualiza el precio
  de compra y se recalcula el precio de venta conservando el margen anterior. Si
  se envía `precio_venta_nuevo`, se usa ese valor.
- **Stock mínimo**: cada producto tiene su propio mínimo. El reporte de stock bajo
  incluye los productos con existencia igual o menor al mínimo.
- **Préstamos**: si no alcanza el stock, la venta puede completarse indicando
  `permitir_prestamo: true` y `amigo_nombre`. Se registra el faltante como
  préstamo pendiente; al devolverlo se descuenta del inventario.
- **Proformas**: se guardan con fecha de validez y no apartan ni descuentan
  mercadería. Al convertir una proforma en venta se usan los precios vigentes del
  día.
- **Compras personales**: se registran igual que las demás, indicando el nombre de
  la persona o negocio al que se compró como proveedor.
- **Reportes**:
  - `GET /reportes/dia`: ventas y compras del día con desglose.
  - `GET /reportes/mes`: ingresos (ventas), egresos (solo gastos del local) y
    utilidad = ingresos - egresos. Las compras de mercadería se muestran como
    información y no forman parte de los egresos.
  - `GET /reportes/stock-bajo`: productos por agotarse.
  - `GET /productos/{id}/ultima-compra`: última compra con fecha, proveedor,
    cantidad y costo.

## Comprobante electrónico

La factura genera un XML con la estructura de comprobante electrónico ecuatoriano
y una clave de acceso válida de 49 dígitos. La autorización es simulada localmente
(estado `AUTORIZADO`), porque no se configuró una conexión real con el SRI. Los
datos del emisor se pueden ajustar con las variables `EMISOR_RAZON_SOCIAL`,
`EMISOR_RUC`, `EMISOR_DIRECCION` y `EMISOR_AMBIENTE`.

El XML se descarga desde `GET /ventas/{id}/comprobante/xml`.

## Endpoints principales

| Método | Ruta | Uso |
| --- | --- | --- |
| POST | `/auth/registro` | Crear la primera cuenta |
| POST | `/auth/login` | Iniciar sesión |
| GET | `/auth/me` | Cuenta autenticada |
| GET/POST | `/usuarios` | Listar / crear cuentas |
| GET/POST | `/proveedores` | Listar / registrar proveedores |
| GET/PUT/DELETE | `/proveedores/{id}` | Consultar / corregir / eliminar |
| GET/POST | `/productos` | Catálogo |
| GET/PUT | `/productos/{id}` | Consultar / actualizar |
| GET | `/productos/{id}/ultima-compra` | Última compra del producto |
| GET/POST | `/compras` | Historial / registrar compra |
| GET | `/compras/{id}` | Detalle de compra |
| GET/POST | `/ventas` | Historial / registrar venta |
| GET | `/ventas/{id}` | Detalle de venta |
| GET | `/ventas/{id}/comprobante` | Datos del comprobante |
| GET | `/ventas/{id}/comprobante/xml` | XML del comprobante |
| GET/POST | `/proformas` | Listar / crear proformas |
| GET/DELETE | `/proformas/{id}` | Consultar / eliminar |
| POST | `/proformas/{id}/convertir` | Convertir a venta con precios actuales |
| GET | `/prestamos` | Préstamos pendientes o devueltos |
| POST | `/prestamos/{id}/devolver` | Registrar devolución |
| GET/POST | `/gastos` | Gastos del local |
| DELETE | `/gastos/{id}` | Eliminar gasto |
| GET | `/reportes/dia` | Cierre del día |
| GET | `/reportes/mes` | Ingresos, egresos y utilidad |
| GET | `/reportes/stock-bajo` | Productos por agotarse |

## Pruebas

Con el entorno de desarrollo instalado:

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
```

Las pruebas usan SQLite en memoria y cubren autenticación, productos, compras,
facturas, notas de venta, descuentos, IVA, stock, préstamos, proformas y reportes.
