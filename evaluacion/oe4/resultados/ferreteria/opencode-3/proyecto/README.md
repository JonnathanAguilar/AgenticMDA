# API Ferretería

Backend REST de una ferretería de barrio, construido con **FastAPI**, **SQLAlchemy** y
**PostgreSQL 16**. Cubre productos e inventario, ventas al menor (factura con IVA y nota de
venta sin IVA), facturación electrónica, proformas, compras a proveedores o personales,
préstamos entre ferreterías, gastos del local e informes diarios y mensuales.

## Arranque

```bash
docker compose up --build
```

- API: <http://127.0.0.1:8000>
- Documentación interactiva: <http://127.0.0.1:8000/docs>
- OpenAPI: <http://127.0.0.1:8000/openapi.json>

Para usar otro puerto local:

```bash
PUERTO_API=8080 docker compose up --build
```

La aplicación espera a que PostgreSQL esté sano, crea las tablas al arrancar y comienza con
la base **vacía** (sin datos de ejemplo ni cuentas precargadas).

## Primer uso

1. Cree la primera cuenta (solo funciona si no existe ninguna):

```bash
curl -X POST http://127.0.0.1:8000/auth/registro \
  -H "Content-Type: application/json" \
  -d '{"nombre":"Dueño","usuario":"dueno","password":"clave123"}'
```

2. Inicie sesión y guarde el token:

```bash
curl -X POST http://127.0.0.1:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"usuario":"dueno","password":"clave123"}'
```

3. Envíe el token en todas las demás peticiones:

```bash
curl http://127.0.0.1:8000/productos \
  -H "Authorization: Bearer <access_token>"
```

Las cuentas adicionales (los hijos) se crean con `POST /usuarios` usando el token. Todas las
cuentas tienen los mismos permisos, tal como pidió el dueño.

## Endpoints principales

| Módulo | Rutas |
| --- | --- |
| Autenticación | `POST /auth/registro`, `POST /auth/login`, `POST /auth/token`, `GET /auth/me` |
| Usuarios | `GET /usuarios`, `POST /usuarios` |
| Proveedores | `GET/POST /proveedores`, `GET/PATCH/DELETE /proveedores/{id}` |
| Productos | `GET/POST /productos`, `GET/PATCH/DELETE /productos/{id}`, `GET /productos/{id}/ultima-compra` |
| Ventas | `GET/POST /ventas`, `GET /ventas/{id}`, `POST /ventas/{id}/factura-electronica` |
| Proformas | `GET/POST /proformas`, `GET /proformas/{id}`, `POST /proformas/{id}/convertir` |
| Compras | `GET/POST /compras`, `GET /compras/{id}` |
| Préstamos | `GET/POST /prestamos`, `GET /prestamos/{id}`, `POST /prestamos/{id}/devoluciones` |
| Gastos | `GET/POST /gastos`, `GET/DELETE /gastos/{id}` |
| Informes | `GET /reportes/diario`, `GET /reportes/mensual`, `GET /reportes/stock-bajo`, `GET /reportes/ultimas-compras` |

## Reglas del negocio implementadas

- **IVA por producto:** únicamente `0`, `5` o `15` por ciento. Cualquier otro valor devuelve 422.
- **Ventas:** `FACTURA` calcula el IVA de cada línea; `NOTA_VENTA` se emite sin IVA.
- **Descuento:** solo `0`, `2` o `3` por ciento. Se calcula sobre el subtotal, **antes del IVA**.
- **Stock:** si no alcanza, la venta devuelve 409 con el detalle. Con `permitir_prestamo: true`
  se completa la venta, el inventario propio queda en cero y se registra automáticamente un
  préstamo pendiente con el nombre del amigo ferretero.
- **Proformas:** guardan precios del día y fecha de validez, no descuentan inventario. Al
  convertir una proforma en venta se usan los **precios vigentes** y se valida el stock. Una
  proforma vencida o ya convertida devuelve 4xx.
- **Compras:** suman stock y actualizan el precio de compra. Si se envía `precio_venta`, también
  actualiza el precio de venta. Las compras personales (`tipo: PERSONAL`) registran a quién se
  le compró en `proveedor_nombre`.
- **Informes:** el informe diario compara ventas y compras del día con el desglose de cada
  operación. El mensual calcula `utilidad = ingresos - egresos`, donde los egresos son solo los
  gastos del local, **sin** incluir compras de mercadería. El reporte de stock bajo muestra los
  productos cuya cantidad disponible llegó a su mínimo o está por debajo (`cantidad_disponible
  <= cantidad_minima`).
- **Facturación electrónica:** `POST /ventas/{id}/factura-electronica` genera la clave de acceso
  de 49 dígitos y el número de autorización. La emisión está simulada dentro del sistema
  (estructura lista para conectarse al SRI); es idempotente y solo aplica a facturas.

## Pruebas

Con los contenedores recién arrancados y la base vacía:

```bash
BASE_URL=http://127.0.0.1:8000 python tests/smoke_test.py
```

El script recorre autenticación, proveedores, productos, compras, ventas con IVA y sin IVA,
descuentos, préstamos, facturación electrónica, proformas, gastos e informes (49 comprobaciones).

## Estructura

```text
app/
  main.py          # FastAPI, startup y rutas base
  models.py        # Tablas SQLAlchemy
  schemas.py       # Cuerpos y respuestas documentados en OpenAPI
  services.py      # Reglas de negocio (totales, stock, préstamos, compras)
  routers/         # Un módulo por área funcional
  security.py      # bcrypt + JWT
tests/
  smoke_test.py    # Prueba integral contra la API en ejecución
```
