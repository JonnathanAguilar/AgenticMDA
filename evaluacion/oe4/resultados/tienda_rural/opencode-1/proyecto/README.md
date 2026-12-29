# Reina del Cisne - API

Backend del sistema de inventario, compras, ventas y reportes de la tienda
**Reina del Cisne**. Está construido con FastAPI, SQLAlchemy y PostgreSQL 16,
y se levanta completo con Docker Compose.

La API no incluye interfaz gráfica. La documentación interactiva está en
`/docs`, el esquema OpenAPI en `/openapi.json` y el estado del servicio en
`/health`.

## Arranque

```bash
docker compose up --build
```

La API queda disponible en <http://127.0.0.1:8000>. Si el puerto 8000 está
ocupado, se puede cambiar con la variable `PUERTO_API`:

```bash
PUERTO_API=8010 docker compose up --build
```

En PowerShell el cambio de variable se escribe así:

```powershell
$env:PUERTO_API="8010"; docker compose up --build
```

El servicio `db` usa `postgres:16`, usuario `postgres`, clave `postgres` y base
`app`, con healthcheck. El servicio `app` espera a que la base esté sana, crea
las tablas al arrancar y escucha en el puerto 8000. La base empieza vacía: no
hay datos de ejemplo ni cuentas de prueba.

Variables opcionales del contenedor `app`:

| Variable | Valor por defecto | Uso |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+psycopg://postgres:postgres@db:5432/app` | Conexión a PostgreSQL |
| `TIMEZONE` | `America/Guayaquil` | Fecha comercial de ventas, compras y devoluciones |
| `TOKEN_EXPIRES_DAYS` | `30` | Vigencia de los tokens de sesión |

## Primer uso y autenticación

Al no existir cuentas, `GET /auth/status` responde `{"needs_setup": true}` y la
primera cuenta se crea desde la API. Después todas las peticiones protegidas
llevan `Authorization: Bearer <token>`.

```bash
curl -s http://127.0.0.1:8000/auth/status

curl -s -X POST http://127.0.0.1:8000/auth/setup \
  -H "Content-Type: application/json" \
  -d '{"username":"duena","full_name":"Reina del Cisne","password":"clave123"}'
```

La respuesta incluye `access_token`. Con ese token:

```bash
curl -s http://127.0.0.1:8000/auth/me \
  -H "Authorization: Bearer TOKEN"
```

Todas las personas de la tienda tienen los mismos permisos. Cualquier usuario
autenticado puede crear otra cuenta con `POST /users`. También existen
`POST /auth/login` (JSON), `POST /auth/token` (formulario, compatible con
Swagger), `POST /auth/logout` y `POST /auth/change-password`.

## Reglas de negocio implementadas

- **Cinco usuarios, mismos permisos.** No hay roles ni restricciones por
  persona. La primera cuenta se crea solo si no existe ninguna.
- **Proveedores.** Nombre, RUC de 13 dígitos o cédula de 10 dígitos, y celular
  de 10 dígitos. Se aceptan números con puntos, guiones o espacios y se
  normalizan a solo dígitos.
- **Productos.** Nombre, precio de venta, precio de compra, existencia y unidad
  (`libra`, `kilo`, `unidad`, `galon`, `litro`). Se aceptan cantidades
  decimales con hasta 3 decimales y precios con 2 decimales.
- **Ropa.** Cada combinación se registra como un producto distinto; para eso
  existen `size` (talla), `color` y `category`.
- **Etiquetas.** `expiration_date`, `size` y `color` son opcionales y se
  guardan en el producto.
- **Proveedores del producto.** Un producto puede estar ligado a uno o varios
  proveedores. Una compra agrega automáticamente esa relación.
- **Inventario inicial.** Al crear un producto se puede indicar
  `initial_stock` y `purchase_price`. Para un producto ya creado existe
  `POST /inventory/initial`.
- **Compras.** Cada compra tiene fecha, proveedor y líneas con producto,
  cantidad y costo unitario. La existencia sube y el precio de compra del
  producto pasa a ser el de esa compra.
- **Ventas.** El sistema asigna fecha y número consecutivo. El total es la suma
  de precio de venta por cantidad; el IVA, si aplica, ya está incluido y no se
  desglosa. No existen descuentos ni crédito: solo efectivo.
- **Existencia.** No se puede vender ni descontar más de lo disponible; se
  responde 4xx con un mensaje claro. Las ventas y devoluciones bloquean las
  filas del producto para evitar sobreventa con peticiones simultáneas.
- **Devoluciones.** Se puede devolver una parte o todo lo vendido. El producto
  vuelve al inventario y se devuelve exactamente lo que el cliente pagó por esa
  línea. No se puede devolver más de lo vendido menos lo ya devuelto.
- **Dañados o vencidos.** `POST /inventory/losses` descuenta existencia con un
  motivo obligatorio y deja el movimiento registrado.
- **Ganancia.** Cada línea de venta guarda el costo del producto en ese
  momento. Los cambios posteriores de precio de compra no alteran ventas
  pasadas.
- **Reportes.** El reporte mensual muestra ganancia bruta y neta, ingresos,
  devoluciones y productos vendidos por producto. Las devoluciones se restan
  según su fecha de registro. `GET /reports/low-stock` lista los productos con
  existencia de 3 o menos (también los de existencia 0).

## Endpoints principales

Todos los endpoints salvo los públicos de autenticación, `/`, `/health`,
`/docs`, `/redoc` y `/openapi.json` requieren Bearer token.

| Método | Ruta | Uso |
| --- | --- | --- |
| `GET` | `/auth/status` | Saber si falta crear la primera cuenta |
| `POST` | `/auth/setup` | Crear la primera cuenta |
| `POST` | `/auth/login` | Iniciar sesión con JSON |
| `POST` | `/auth/token` | Iniciar sesión con formulario OAuth2 |
| `GET` | `/auth/me` | Cuenta autenticada |
| `GET/POST` | `/users` | Listar / crear cuentas |
| `GET/POST` | `/suppliers` | Listar, buscar / crear proveedores |
| `GET/PUT/PATCH/DELETE` | `/suppliers/{id}` | Consultar, actualizar, eliminar |
| `GET/POST` | `/products` | Listar, buscar / crear productos |
| `GET/PUT/PATCH/DELETE` | `/products/{id}` | Consultar, actualizar, eliminar |
| `GET/POST` | `/purchases` | Listar / registrar compras |
| `GET` | `/purchases/{id}` | Detalle de compra |
| `POST` | `/inventory/initial` | Cargar existencia inicial |
| `GET/POST` | `/inventory/losses` | Listar / descontar dañados o vencidos |
| `GET` | `/inventory/movements` | Historial de movimientos |
| `GET/POST` | `/sales` | Listar / registrar ventas |
| `GET` | `/sales/{id}` | Detalle de venta |
| `POST` | `/sales/{id}/returns` | Devolución de una venta |
| `GET` | `/sales/{id}/returns` | Devoluciones de una venta |
| `GET/POST` | `/returns` | Listar / registrar devolución con `sale_id` |
| `GET` | `/reports/monthly` | Ganancia y productos vendidos del mes |
| `GET` | `/reports/low-stock` | Productos por agotarse |

En devoluciones, cada línea acepta `sale_item_id` o `product_id`. Usar
`product_id` es cómodo porque cada producto aparece una sola vez por venta.

## Ejemplo de flujo

```bash
# Crear proveedor (RUC de 13 dígitos)
curl -s -X POST http://127.0.0.1:8000/suppliers \
  -H "Authorization: Bearer TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"Distribuidora Andina","tax_id":"1101234567001","phone":"0991234567"}'

# Crear producto con existencia y costo iniciales
curl -s -X POST http://127.0.0.1:8000/products \
  -H "Authorization: Bearer TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"Arroz flor","sale_price":0.75,"purchase_price":0.50,
       "unit":"libra","initial_stock":10,"category":"abarrotes"}'

# Compra al por mayor: sube existencia y actualiza el costo
curl -s -X POST http://127.0.0.1:8000/purchases \
  -H "Authorization: Bearer TOKEN" -H "Content-Type: application/json" \
  -d '{"supplier_id":1,"items":[{"product_id":1,"quantity":5,"unit_cost":0.60}]}'

# Venta de 1,5 libras y 2 cuadernos
curl -s -X POST http://127.0.0.1:8000/sales \
  -H "Authorization: Bearer TOKEN" -H "Content-Type: application/json" \
  -d '{"customer_name":"María Pérez","items":[
        {"product_id":1,"quantity":1.5},
        {"product_id":2,"quantity":2}]}'

# Devolver media libra de la venta 1 (por producto)
curl -s -X POST http://127.0.0.1:8000/sales/1/returns \
  -H "Authorization: Bearer TOKEN" -H "Content-Type: application/json" \
  -d '{"reason":"Devolución parcial","items":[
        {"product_id":1,"quantity":0.5}]}'

# Producto dañado o vencido
curl -s -X POST http://127.0.0.1:8000/inventory/losses \
  -H "Authorization: Bearer TOKEN" -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":1,"reason":"Producto vencido"}'

# Reporte del mes actual y productos por agotarse
curl -s "http://127.0.0.1:8000/reports/monthly" \
  -H "Authorization: Bearer TOKEN"
curl -s "http://127.0.0.1:8000/reports/low-stock" \
  -H "Authorization: Bearer TOKEN"
```

El reporte mensual acepta `?year=2026&month=11`. Sin parámetros usa el mes
actual. `?threshold=N` permite cambiar el límite de agotamiento del reporte
(por defecto 3).

## Decisiones de diseño

- **Dinero y cantidades.** En la base se guardan como `NUMERIC`; la API recibe
  y devuelve números JSON. Los cálculos se redondean a 2 decimales para dinero
  y a 3 para cantidades.
- **Consecutivo de ventas.** Se usa una fila contador bloqueada dentro de la
  misma transacción. Una venta fallida no consume número y dos ventas
  simultáneas no repiten número.
- **Fechas.** La fecha de venta y devolución la pone el sistema con la zona
  horaria de la tienda. La fecha de compra, inventario inicial y descuento se
  puede indicar; si se omite, se usa hoy.
- **Costos históricos.** Las líneas de venta guardan precio y costo. Las
  devoluciones usan esos mismos valores, aunque el producto haya cambiado de
  precio después.
- **Borrados.** Un producto con ventas, compras, devoluciones o descuentos no
  se puede borrar; un proveedor con compras tampoco. Se responde 409 con el
  motivo.
- **Autenticación.** Tokens opacos aleatorios; en la base solo se guarda su
  hash SHA-256. Las contraseñas usan PBKDF2-HMAC-SHA256 con sal e iteraciones.

## Pruebas

Con el stack levantado y la base vacía:

```bash
API_URL=http://127.0.0.1:8000 python scripts/smoke_test.py
```

En PowerShell:

```powershell
$env:API_URL="http://127.0.0.1:8000"; python scripts/smoke_test.py
```

El script usa solo la biblioteca estándar. Crea cuentas, proveedores,
productos, una compra, ventas con decimales, devoluciones parciales y totales,
un descuento por vencimiento, y verifica los totales y la ganancia del reporte
mensual, la regla de agotamiento, los errores 4xx y el OpenAPI.

Como la prueba deja datos, para repetirla desde una base vacía:

```bash
docker compose down -v
docker compose up -d
```

## Estructura

```text
app/
  main.py          Arranque, tablas, manejadores de error y routers
  config.py        Variables de entorno, zona horaria y constantes
  database.py      Motor y sesiones de SQLAlchemy
  models.py        Tablas y relaciones
  schemas.py       Validación y documentación de cuerpos/respuestas
  security.py      Hash de contraseñas y tokens
  deps.py          Sesión, autenticación Bearer y errores de negocio
  services.py      Lógica transaccional de ventas, compras y devoluciones
  routers/         Endpoints por área
scripts/
  smoke_test.py    Prueba integral de la API
Dockerfile
docker-compose.yml
requirements.txt
```
