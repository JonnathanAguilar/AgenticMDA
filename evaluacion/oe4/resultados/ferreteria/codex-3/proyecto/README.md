# Ferretería API

Backend REST con FastAPI y PostgreSQL 16. Arranque: `docker compose up --build`. La API escucha en `http://127.0.0.1:8000`; OpenAPI/Swagger en `/docs` y el esquema requerido en `/openapi.json`. Se puede cambiar el puerto del host con `PUERTO_API`.

La base se crea vacía al primer arranque. Crea el primer usuario en `POST /auth/register` con `{"username":"dueño","password":"una-clave-segura"}`; el endpoint devuelve un token. Las operaciones privadas requieren `Authorization: Bearer <token>`. Después de esa primera cuenta, las altas adicionales están cerradas; el dueño y sus tres hijos comparten las mismas capacidades.

## Operaciones

- `/products`: alta y listado; IVA permitido 0, 5 o 15. `/products/low-stock` devuelve existencias iguales o inferiores al mínimo; `/products/{id}/last-purchase` devuelve la última compra.
- `/suppliers`, `/customers`: registrar y consultar proveedores y clientes.
- `POST /purchases`: registra fecha de recepción, proveedor y líneas. El stock sube y el costo de compra se actualiza; ante un cambio de costo se conserva el margen de venta existente.
- `POST /sales`: `kind` es `factura` o `nota_venta`; descuento es 0, 2 o 3. Las facturas calculan IVA según cada producto; las notas no lo cargan. Stock insuficiente responde 409.
- `POST /quotes` y `/quotes/{id}/convert`: guarda proformas sin tocar existencias; la conversión usa precios actuales y descuenta stock como venta.
- `/loans`: registra mercadería recibida en préstamo de un amigo (aumenta stock); `/loans/{id}/return` registra reposiciones y baja el stock.
- `/expenses`: egresos operativos, separados de compras de mercadería.
- `/reports/daily?day=YYYY-MM-DD` y `/reports/monthly?year=YYYY&month=MM`.

Los cuerpos detallados de cada operación están publicados en OpenAPI. Todas las operaciones funcionales, salvo salud y autenticación, requieren token.

## Facturación electrónica

Las ventas tipo factura se guardan con `electronic_status: "pendiente_configuracion"`. La integración/autorización del SRI no puede realizarse solo con la descripción funcional: requiere firma electrónica, datos fiscales del contribuyente y credenciales/configuración de ambiente. Este backend deja registrado el tipo de documento, pero no transmite ni autoriza comprobantes ante el SRI.
