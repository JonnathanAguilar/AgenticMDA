# Reina del Cisne API

Backend REST para inventario, compras, ventas, devoluciones e informes de la tienda.

## Arranque

Requiere Docker Desktop o Docker Engine activo:

```sh
docker compose up --build
```

La API queda en `http://127.0.0.1:8000`; OpenAPI y Swagger UI están en `/openapi.json` y `/docs`. La base de datos se crea vacía. Para cambiar el puerto local, define `PUERTO_API` antes de iniciar.

## Operaciones

- `POST/GET /suppliers`: proveedores. `identification` acepta cédula de 10 dígitos o RUC de 13; `phone` requiere 10 dígitos.
- `POST/GET /products`, `GET /products/{id}`: catálogo y existencia inicial. Las unidades aceptadas son libra, kilo, unidad, galón y litro.
- `POST/GET /purchases`: registra líneas con `product_id`, `quantity` y `unit_cost`; suma existencia y actualiza el costo vigente.
- `POST/GET /sales`: registra cantidades; toma el precio y costo vigentes del producto y descuenta inventario.
- `POST /sales/{id}/returns`: registra devoluciones contra líneas de una venta, reintegra existencias y devuelve el valor cobrado.
- `POST /products/{id}/adjustments`: descuenta productos dañados o vencidos con motivo.
- `GET /reports/monthly?year=2026&month=11`: ganancia neta y cantidades vendidas netas por producto durante el mes.
- `GET /reports/low-stock` o `GET /products?low_stock=true`: productos con existencia de 3 o menos.

Todos los integrantes de la tienda pueden usar las mismas operaciones; esta API no introduce cuentas ni permisos diferenciados.
