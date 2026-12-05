# Ferretería — Backend de gestión

API REST en **FastAPI + SQLAlchemy sobre PostgreSQL 16** para el control diario de
una ferretería de barrio: inventario, compras, ventas con factura o nota de venta,
proformas, préstamos de mercadería, gastos e informes.

El sistema no trae datos de ejemplo: la base arranca vacía y la primera cuenta se
crea desde la propia API.

## Arranque

```bash
docker compose up --build
```

La API queda disponible en `http://127.0.0.1:8000` (se puede cambiar el puerto con
la variable `PUERTO_API`). La documentación interactiva está en `/docs` y el
contrato OpenAPI en `/openapi.json`.

Si el puerto 8000 está ocupado:

```bash
PUERTO_API=8123 docker compose up --build
```

Servicios del `docker-compose.yml`:

| Servicio | Descripción |
| --- | --- |
| `db` | `postgres:16`, usuario `postgres`, clave `postgres`, base `app`, con healthcheck. |
| `app` | Se construye con el `Dockerfile` raíz, espera a que `db` esté sana y escucha en el puerto 8000. |

Al arrancar, la aplicación crea todas las tablas y reintenta la conexión mientras
PostgreSQL termina de iniciar.

## Primer uso

1. Consultar si hace falta crear la primera cuenta:

   ```bash
   curl http://127.0.0.1:8000/auth/estado
   ```

2. Crear la cuenta del dueño (solo funciona con la base vacía):

   ```bash
   curl -X POST http://127.0.0.1:8000/auth/registro-inicial \
     -H "Content-Type: application/json" \
     -d '{
       "nombre": "Dueño del local",
       "email": "dueno@ferreteria.com",
       "password": "clave-segura"
     }'
   ```

3. Usar el `access_token` devuelto en el encabezado
   `Authorization: Bearer <token>`. El dueño puede crear cuentas para sus hijos con
   `POST /auth/usuarios`; todos tienen las mismas actividades.

4. Iniciar sesión en cualquier momento con `POST /auth/login`.

## Reglas del negocio implementadas

- **IVA por producto:** solo se aceptan los porcentajes `0`, `5` y `15`. Cada
  producto guarda el suyo.
- **Unidades de medida:** `unidad`, `litro`, `galon`, `metro`, `rollo`,
  `volquetada` u `otro`.
- **Stock mínimo individual:** el aviso de agotamiento se activa cuando
  `cantidad_disponible <= cantidad_minima`.
- **Factura vs. nota de venta:** la factura suma el IVA de cada producto; la nota
  de venta no suma IVA. Ambas guardan nombre, identificación, teléfono y dirección
  del cliente.
- **Descuento:** únicamente `0 %`, `2 %` o `3 %`, aplicado antes del IVA. Se
  distribuye proporcionalmente en cada línea para respetar los distintos IVA.
- **Comprobante electrónico:** las facturas reciben numeración
  `001-001-000000001`, una clave de acceso de 49 dígitos con la estructura del SRI
  y un XML descargable. La emisión es **simulada** desde el propio sistema; para
  enviarla realmente al SRI hay que conectar un proveedor autorizado en
  `app/services/comprobantes.py` (ambiente, RUC y datos del emisor se configuran
  por variables de entorno).
- **Préstamos entre ferreterías:** si no alcanza la mercadería, la venta puede
  completarse con `permitir_prestamo: true` y `amigo_prestamo`. El faltante se
  registra como préstamo pendiente. Al reponerlo se descuenta del inventario.
  También se pueden registrar préstamos manualmente.
- **Proformas:** guardan precios y fecha de validez, no apartan ni descuentan
  inventario. Al convertir una proforma en venta se usan los **precios vigentes
  del día**, se valida el stock y se marca la proforma como convertida.
- **Compras:** registran proveedor (o nombre de la persona para compras
  personales), fecha de llegada, productos, cantidades y costo unitario. La
  compra suma stock y actualiza el precio de compra. Si el costo cambia, el
  precio de venta se recalcula conservando el margen anterior; también se puede
  enviar `precio_venta_nuevo` de forma explícita.
- **Gastos:** son los egresos del local distintos de la mercadería (arriendo,
  servicios, transporte, etc.).
- **Informes:** ventas y compras del día con desglose, ingresos/egresos/utilidad
  del mes (las compras de mercadería se informan aparte y no se restan de la
  utilidad), última compra por producto y reporte de productos por agotarse.

Los importes se calculan con `Decimal` y se redondean a dos decimales con
redondeo comercial. Las fechas y horas se manejan en la hora local del negocio,
configurable con `TZ_OFFSET_HORAS` (por defecto `-5`, Ecuador continental).

## Variables de entorno

| Variable | Por defecto | Uso |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+psycopg://postgres:postgres@db:5432/app` | Conexión a PostgreSQL. |
| `SECRET_KEY` | valor de desarrollo | Firma de los tokens JWT. **Cámbiela en producción.** |
| `TOKEN_MINUTOS` | `720` | Vigencia de la sesión. |
| `TZ_OFFSET_HORAS` | `-5` | Desfase horario local. |
| `EMPRESA_NOMBRE` | `Ferretería` | Razón social del comprobante. |
| `EMPRESA_RUC` | `9999999999999` | RUC del comprobante (13 dígitos). |
| `EMPRESA_DIRECCION` | `Dirección del local` | Dirección matriz del comprobante. |
| `EMPRESA_OBLIGADO_CONTABILIDAD` | `NO` | Campo del comprobante. |
| `PUERTO_API` | `8000` | Puerto local publicado por Docker. |

## Endpoints principales

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/health` | Estado de la API y la base. |
| GET | `/auth/estado` | Indica si falta crear la primera cuenta. |
| POST | `/auth/registro-inicial` | Crea la primera cuenta (solo con la base vacía). |
| POST | `/auth/login` | Devuelve el token Bearer. |
| GET | `/auth/me` | Cuenta de la sesión. |
| POST/GET | `/auth/usuarios` | Crea / lista las cuentas del local. |
| POST/GET | `/productos` | Crea / lista y busca productos. |
| GET/PATCH/DELETE | `/productos/{id}` | Consulta, actualiza o desactiva un producto. |
| POST/GET | `/proveedores` | Crea / lista proveedores. |
| GET/PATCH/DELETE | `/proveedores/{id}` | Consulta, renombra o elimina (si no tiene compras). |
| POST/GET | `/compras` | Registra / lista compras con su desglose. |
| GET | `/compras/{id}` | Detalle de una compra. |
| POST/GET | `/ventas` | Registra / lista facturas y notas de venta. |
| GET | `/ventas/{id}` | Detalle de una venta. |
| GET | `/ventas/{id}/comprobante` | XML del comprobante electrónico (facturas). |
| GET | `/ventas/{id}/comprobante.xml` | Descarga del XML. |
| POST/GET | `/proformas` | Crea / lista proformas. |
| GET | `/proformas/{id}` | Detalle de una proforma. |
| POST | `/proformas/{id}/convertir` | Convierte una proforma en venta. |
| POST/GET | `/prestamos` | Registra / lista mercadería prestada. |
| POST | `/prestamos/{id}/devolucion` | Repone total o parcialmente al amigo. |
| POST/GET | `/gastos` | Registra / lista gastos del local. |
| DELETE | `/gastos/{id}` | Elimina un gasto mal registrado. |
| GET | `/reportes/dia?fecha=YYYY-MM-DD` | Ventas y compras del día con detalle. |
| GET | `/reportes/mes?anio=2026&mes=11` | Ingresos, egresos, utilidad y compras del mes. |
| GET | `/reportes/agotados` | Productos que llegaron al mínimo. |
| GET | `/reportes/ultima-compra/{producto_id}` | Última compra de un producto. |
| GET | `/reportes/ultimas-compras` | Última compra de todos los productos comprados. |

El contrato completo, con cuerpos de solicitud, ejemplos y códigos de error, se
publica en `/openapi.json`.

## Ejemplos rápidos

```bash
TOKEN="<access_token>"

# Producto con IVA 15 %, vendido por galón
curl -X POST http://127.0.0.1:8000/productos \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{
    "nombre": "Pintura blanca 1 galón",
    "unidad_medida": "galon",
    "precio_venta": 28.50,
    "precio_compra": 21.00,
    "cantidad_disponible": 10,
    "cantidad_minima": 3,
    "iva_porcentaje": 15
  }'

# Compra que actualiza costo y precio de venta
curl -X POST http://127.0.0.1:8000/compras \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{
    "proveedor_nombre": "Distribuidora El Constructor",
    "tipo_compra": "proveedor",
    "fecha": "2026-11-29",
    "items": [
      {"producto_id": 1, "cantidad": 10, "precio_compra_unitario": 22.00}
    ]
  }'

# Factura con descuento del 2 %
curl -X POST http://127.0.0.1:8000/ventas \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{
    "tipo_documento": "factura",
    "cliente_nombre": "María Pérez",
    "cliente_identificacion": "1712345678",
    "cliente_telefono": "0991234567",
    "cliente_direccion": "Av. Principal 123",
    "descuento_porcentaje": 2,
    "items": [{"producto_id": 1, "cantidad": 2}]
  }'

# Nota de venta (no cobra IVA) completando el faltante con un préstamo
curl -X POST http://127.0.0.1:8000/ventas \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{
    "tipo_documento": "nota_venta",
    "cliente_nombre": "Cliente del barrio",
    "descuento_porcentaje": 3,
    "permitir_prestamo": true,
    "amigo_prestamo": "Ferretería del barrio",
    "items": [{"producto_id": 2, "cantidad": 50}]
  }'

# Proforma guardada, sin mover inventario
curl -X POST http://127.0.0.1:8000/proformas \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{
    "cliente_nombre": "Constructora Los Álamos",
    "fecha_validez": "2026-12-15",
    "descuento_porcentaje": 2,
    "items": [{"producto_id": 1, "cantidad": 20}]
  }'

# Informe del día y utilidad del mes
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/reportes/dia
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/reportes/mes
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/reportes/agotados
```

## Cálculo de una venta

Para cada línea:

```
importe_bruto     = cantidad × precio_unitario
descuento_línea   = importe_bruto × (2 % o 3 %)
base_línea        = importe_bruto − descuento_línea
IVA_línea         = base_línea × IVA_del_producto   (solo factura)
total_línea       = base_línea + IVA_línea
```

El total de la venta es la suma de las líneas. En las notas de venta el IVA es
cero. Los importes se redondean a dos decimales por línea.

## Pruebas

Con la API levantada y la base vacía:

```bash
python tests/smoke_test.py
```

El script crea la primera cuenta, productos, proveedores, compras, una factura,
una nota de venta, un préstamo, una devolución, una proforma y valida los
informes y el OpenAPI. Después de esa prueba se pueden ejecutar las validaciones
de errores:

```bash
python tests/edge_test.py
```

La URL se puede cambiar con `BASE_URL`:

```bash
BASE_URL=http://127.0.0.1:8123 python tests/smoke_test.py
```

Si se quiere repetir la prueba desde cero:

```bash
docker compose down -v
docker compose up --build
```

## Estructura

```
app/
  main.py                 aplicación, arranque y manejo de errores
  config.py               variables de entorno
  database.py             engine y sesión de SQLAlchemy
  models.py               tablas y relaciones
  schemas.py              validación y contrato OpenAPI
  security.py             hash de contraseñas y JWT
  deps.py                 autenticación Bearer
  errors.py               errores de reglas de negocio (4xx)
  utils.py                decimales, fechas y redondeos
  routers/                endpoints por área
  services/
    calculos.py           descuentos, IVA y totales
    ventas.py             venta + inventario + préstamo automático
    compras.py            compra + actualización de precios
    comprobantes.py       numeración, clave de acceso y XML
tests/
  smoke_test.py           flujo completo
  edge_test.py            validaciones y errores controlados
```
