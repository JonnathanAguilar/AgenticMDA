# Reina del Cisne API

Backend REST para inventario, compras, ventas y devoluciones de la tienda. Usa FastAPI y PostgreSQL 16.

## Inicio

```sh
docker compose up --build
```

La API queda disponible en `http://127.0.0.1:8000`, con documentación interactiva en `/docs` y OpenAPI en `/openapi.json`. Para cambiar el puerto publicado: `PUERTO_API=8010 docker compose up --build`.

La base comienza vacía. Crea la cuenta administradora inicial mediante `POST /auth/register` con `{"username":"...","password":"mínimo 8 caracteres"}`. Ese endpoint deja de aceptar registros al existir la primera cuenta. Inicia sesión por `POST /auth/login` con el mismo cuerpo y envía el token como `Authorization: Bearer <token>` en las demás operaciones.

## Operaciones

- `/suppliers`: alta y consulta de proveedores.
- `/products`: alta, consulta, edición y desactivación de productos. La creación permite registrar el inventario inicial y su costo de compra. Un producto puede guardar vencimiento, talla y color.
- `/purchases`: compras con proveedor y líneas de producto; suma existencias y actualiza el costo de compra al costo de la última compra.
- `/sales`: registra venta al contado, verifica existencias y guarda precio y costo históricos por línea.
- `/returns`: devolución parcial o total de una línea vendida, reintegro al inventario y cálculo del reembolso original.
- `/inventory/adjustments`: descuenta unidades dañadas/vencidas con motivo. `/inventory/low-stock` lista existencias de hasta 3 (umbral ajustable).
- `/reports/monthly?year=2026&month=11`: ventas netas, utilidad (considera costo histórico y devoluciones) y cantidades netas vendidas por producto.

Todas las cantidades aceptan hasta tres decimales. Moneda: valores decimales en la moneda local (USD). No hay datos de ejemplo ni usuarios precargados.
