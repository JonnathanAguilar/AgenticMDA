# CODE por causa (oe3-v3)

Fallos (criterios y sondas de rutas LLM) por causa:

| Modelo | modelo_arranque | modelo | indeterminado | plan | compartido | entrada | infraestructura | Atribuible | Pesimista | Peor caso |
|---|---|---|---|---|---|---|---|---|---|---|
| gpt-6-luna | 0 | 5 | 0 | 0 | 3 | 51 | 0 | 0.9893 | 0.9893 | tienda_mascotas |
| deepseek-flash | 0 | 0 | 0 | 0 | 3 | 51 | 0 | 1.0 | 1.0 | simple_tienda_barrio |
| deepseek-v4-pro | 0 | 17 | 11 | 0 | 3 | 52 | 0 | 0.9679 | 0.9209 | tienda_mascotas |
| gpt-6.1-sol | 0 | 0 | 0 | 0 | 3 | 51 | 0 | 1.0 | 1.0 | simple_tienda_barrio |

Aceptacion atribuible al modelo por caso:

| Modelo | simple_tienda_barrio | tienda_mascotas | facturacion_tienda | kardex_llantas | inventario_proveedores | farmacia |
|---|---|---|---|---|---|---|
| gpt-6-luna | 1.0 | 0.9359 | 1.0 | 1.0 | 1.0 | 1.0 |
| deepseek-flash | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| deepseek-v4-pro | 1.0 | 0.8077 | 1.0 | 1.0 | 1.0 | 1.0 |
| gpt-6.1-sol | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |

Fallos atribuidos al modelo o indeterminados (para revisar a mano):

- deepseek-v4-pro · kardex_llantas r2 · criterio CA-03#1 · indeterminado · se esperaba 201 y respondio 422: {'detail': "Los datos incumplen la restriccion 'ck_inventory_movements_reason_longitud'.", 'tipo': 'regla_negocio', 'restriccio
- deepseek-v4-pro · kardex_llantas r2 · criterio CA-04#1 · indeterminado · se esperaba 201 y respondio 422: {'detail': "Los datos incumplen la restriccion 'ck_inventory_movements_reason_longitud'.", 'tipo': 'regla_negocio', 'restriccio
- deepseek-v4-pro · kardex_llantas r2 · criterio CA-05#1 · indeterminado · se esperaba 201 y respondio 422: {'detail': "Los datos incumplen la restriccion 'ck_inventory_movements_reason_longitud'.", 'tipo': 'regla_negocio', 'restriccio
- deepseek-v4-pro · kardex_llantas r2 · criterio CA-06#1 · indeterminado · se esperaba 201 y respondio 422: {'detail': "Los datos incumplen la restriccion 'ck_inventory_movements_reason_longitud'.", 'tipo': 'regla_negocio', 'restriccio
- deepseek-v4-pro · kardex_llantas r2 · criterio CA-07#1 · indeterminado · se esperaba 201 y respondio 422: {'detail': "Los datos incumplen la restriccion 'ck_inventory_movements_reason_longitud'.", 'tipo': 'regla_negocio', 'restriccio
- deepseek-v4-pro · kardex_llantas r2 · criterio CA-08#1 · indeterminado · se esperaba 201 y respondio 422: {'detail': "Los datos incumplen la restriccion 'ck_inventory_movements_reason_longitud'.", 'tipo': 'regla_negocio', 'restriccio
- deepseek-v4-pro · kardex_llantas r2 · criterio CA-09#1 · indeterminado · se esperaba 201 y respondio 422: {'detail': "Los datos incumplen la restriccion 'ck_inventory_movements_reason_longitud'.", 'tipo': 'regla_negocio', 'restriccio
- deepseek-v4-pro · kardex_llantas r2 · criterio CA-10#1 · indeterminado · se esperaba 201 y respondio 422: {'detail': "Los datos incumplen la restriccion 'ck_inventory_movements_reason_longitud'.", 'tipo': 'regla_negocio', 'restriccio
- deepseek-v4-pro · kardex_llantas r2 · criterio CA-11#1 · indeterminado · se esperaba 201 y respondio 422: {'detail': "Los datos incumplen la restriccion 'ck_inventory_movements_reason_longitud'.", 'tipo': 'regla_negocio', 'restriccio
- deepseek-v4-pro · kardex_llantas r2 · criterio CA-12#1 · indeterminado · se esperaba 201 y respondio 422: {'detail': "Los datos incumplen la restriccion 'ck_inventory_movements_reason_longitud'.", 'tipo': 'regla_negocio', 'restriccio
- deepseek-v4-pro · kardex_llantas r2 · criterio CA-13#1 · indeterminado · se esperaba 201 y respondio 422: {'detail': "Los datos incumplen la restriccion 'ck_inventory_movements_reason_longitud'.", 'tipo': 'regla_negocio', 'restriccio
- deepseek-v4-pro · kardex_llantas r2 · sonda OP-20 · modelo · regla_negocio
- deepseek-v4-pro · kardex_llantas r2 · sonda OP-28 · modelo · regla_negocio
- deepseek-v4-pro · tienda_mascotas r1 · criterio CA-10#1 · modelo · se esperaban 1 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r1 · criterio CA-16#1 · modelo · se esperaban 1 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r1 · criterio CA-17#1 · modelo · se esperaban 1 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r1 · criterio CA-24#1 · modelo · se esperaban 1 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r1 · criterio CA-25#1 · modelo · se esperaban 2 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r2 · criterio CA-10#1 · modelo · se esperaban 1 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r2 · criterio CA-16#1 · modelo · se esperaban 1 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r2 · criterio CA-17#1 · modelo · se esperaban 1 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r2 · criterio CA-24#1 · modelo · se esperaban 1 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r2 · criterio CA-25#1 · modelo · se esperaban 2 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r3 · criterio CA-10#1 · modelo · se esperaban 1 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r3 · criterio CA-16#1 · modelo · se esperaban 1 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r3 · criterio CA-17#1 · modelo · se esperaban 1 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r3 · criterio CA-24#1 · modelo · se esperaban 1 elementos y llegaron 0
- deepseek-v4-pro · tienda_mascotas r3 · criterio CA-25#1 · modelo · se esperaban 2 elementos y llegaron 0
- gpt-6-luna · tienda_mascotas r1 · criterio CA-10#1 · modelo · se esperaba 200 y respondio 500: {'detail': 'Internal Server Error'}
- gpt-6-luna · tienda_mascotas r1 · criterio CA-16#1 · modelo · se esperaba 200 y respondio 500: {'detail': 'Internal Server Error'}
- gpt-6-luna · tienda_mascotas r1 · criterio CA-17#1 · modelo · se esperaba 200 y respondio 500: {'detail': 'Internal Server Error'}
- gpt-6-luna · tienda_mascotas r1 · criterio CA-24#1 · modelo · se esperaba 200 y respondio 500: {'detail': 'Internal Server Error'}
- gpt-6-luna · tienda_mascotas r1 · criterio CA-25#1 · modelo · se esperaba 200 y respondio 500: {'detail': 'Internal Server Error'}
