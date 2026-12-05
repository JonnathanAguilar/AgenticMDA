# Reina del Cisne — Backend

API REST para la tienda rural **Reina del Cisne** (abarrotes, papelería y ropa).
Construida con **FastAPI + SQLAlchemy + PostgreSQL 16**, lista para correr con Docker Compose.

## Arranque

```bash
docker compose up --build
```

- API: <http://127.0.0.1:8000>
- Documentación interactiva: <http://127.0.0.1:8000/docs>
- OpenAPI: <http://127.0.0.1:8000/openapi.json>
- Salud: <http://127.0.0.1:8000/salud>

Si el puerto 8000 está ocupado, se puede cambiar sin tocar el compose:

```bash
PUERTO_API=8010 docker compose up --build
```

La base arranca **vacía**: no hay datos de ejemplo ni cuentas precargadas. Las tablas se crean
automáticamente al iniciar la aplicación.

## Primer uso

1. Crear la primera cuenta (es público mientras no exista ninguna):

```bash
curl -X POST http://127.0.0.1:8000/auth/registro \
  -H "Content-Type: application/json" \
  -d '{"nombre":"María Reina","usuario":"maria","password":"secreto123"}'
```

2. Iniciar sesión:

```bash
curl -X POST http://127.0.0.1:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"usuario":"maria","password":"secreto123"}'
```

3. Enviar el token en las demás peticiones:

```
Authorization: Bearer <access_token>
```

Los cinco trabajadores usan el mismo sistema y tienen los mismos permisos. Un usuario
autenticado puede crear las demás cuentas con `POST /usuarios` (o `POST /auth/registro`).

## Endpoints principales

| Método | Ruta | Uso |
|---|---|---|
| POST | `/auth/registro` | Crear la primera cuenta o una adicional |
| POST | `/auth/login` | Obtener el token Bearer |
| GET | `/auth/me` | Datos de la cuenta autenticada |
| GET/POST | `/usuarios` | Listar / crear cuentas |
| GET/POST | `/proveedores` | Proveedores (RUC de 13 o cédula de 10 dígitos, celular de 10) |
| GET/PATCH/DELETE | `/proveedores/{id}` | Consultar, corregir o eliminar un proveedor sin compras |
| GET/POST | `/productos` | Catálogo e inventario (filtro `agotandose=true`) |
| GET/PATCH | `/productos/{id}` | Consultar o corregir un producto |
| POST | `/productos/{id}/ajuste` | Ajustar existencia con motivo |
| POST | `/productos/{id}/proveedores/{proveedor_id}` | Asociar proveedor |
| GET/POST | `/compras` | Compras al por mayor |
| GET/POST | `/ventas` | Ventas de contado |
| GET | `/ventas/{id}` | Detalle de una venta |
| POST | `/ventas/{id}/devoluciones` | Devolución total o parcial |
| GET | `/ventas/{id}/devoluciones` | Devoluciones de una venta |
| GET/POST | `/mermas` | Productos dañados o vencidos |
| POST | `/inventario/inicial` | Cargar el inventario con el que ya se cuenta |
| GET | `/inventario/movimientos` | Bitácora de entradas y salidas |
| GET | `/reportes/mensual?anio=2026&mes=11` | Ganancia y productos vendidos por producto |
| GET | `/reportes/agotandose` | Productos con 3 o menos unidades |

Todos los cuerpos y respuestas están documentados en OpenAPI.

## Reglas del negocio implementadas

- **Existencias:** una venta o una merma se rechaza con `400` y un mensaje claro si no hay
  existencia suficiente. Las cantidades admiten hasta 3 decimales (media libra = `0.5`).
- **Ventas:** el sistema asigna número consecutivo y fecha, calcula el total sumando los precios
  de venta. No se manejan descuentos, crédito ni métodos de pago: solo efectivo.
- **IVA:** no se discrimina. Cuando aplica, ya está incluido en el precio de venta.
- **Ropa:** cada combinación de prenda, talla y color es un producto independiente con su
  existencia. `talla`, `color` y `fecha_vencimiento` son campos del producto.
- **Compras:** suben la existencia, actualizan el `precio_compra` del producto al de esa compra
  y asocian el proveedor al producto. Un producto puede tener varios proveedores.
- **Inventario inicial:** `POST /inventario/inicial` suma existencias al precio de compra
  indicado, o se puede registrar directamente al crear el producto con `cantidad`.
- **Devoluciones:** se puede devolver todo o parte de una línea. El producto vuelve al
  inventario y se reembolsa el precio de venta original. No se puede devolver más de lo vendido.
- **Ganancia:** cada línea de venta guarda el costo unitario del momento de la venta, de modo
  que cambios posteriores en el precio de compra no alteran la ganancia histórica.
- **Informe mensual:** suma las ventas del mes y resta las devoluciones registradas en ese mes,
  tanto en ganancia como en cantidades vendidas. El mes se calcula con la zona horaria del
  negocio (`America/Guayaquil` por defecto, configurable con `ZONA_HORARIA`).
- **Productos por agotarse:** existencia menor o igual a 3, incluyendo los que están en cero.

## Prueba de humo

Con la API corriendo y la base vacía:

```bash
python tests/smoke_test.py http://127.0.0.1:8000
```

La prueba recorre autenticación, proveedores, productos, inventario inicial, compras, ventas,
devoluciones parciales y totales, mermas, reportes y la bitácora; verifica los totales y la
ganancia al centavo. Requiere una base sin datos (use `docker compose down -v` para reiniciar).

## Variables de entorno

| Variable | Predeterminado | Descripción |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://postgres:postgres@localhost:5432/app` | Conexión a PostgreSQL |
| `SECRET_KEY` | clave local de desarrollo | Firma de los tokens JWT |
| `TOKEN_MINUTOS` | `720` | Vigencia del token |
| `ZONA_HORARIA` | `America/Guayaquil` | Zona del negocio para informes |
| `PUERTO_API` | `8000` | Puerto publicado por Docker Compose |
