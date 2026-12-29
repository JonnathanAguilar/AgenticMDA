## R3e

| Caso | Corrida | Estado | Intentos CODE/DOCKER | Cuerpos p/o/L | Nivel Docker | Conformes | **Tasa real** | **Tasa semántica** | Reglas verif. | Defectos 4xx | 5xx (modelo/deriv./plantilla) | Sin dep. | Aceptación | Permisos 403 | Roles en PIM | USD |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| simple | c1 | completed | 1/1 | 12/7/0 | 4 | 19/19 | **1,00** | **0,89** | 0 | 0 | 0 (0/0/0) | 0 | 11/11 CA | – | 1 | 0.019354 |
| tienda_mascotas | c1 | completed | 1/1 | 7/15/0 | 4 | 22/22 | **1,00** | **1,00** | 0 | 0 | 0 (0/0/0) | 0 | 25/26 CA | 2/2 | 2 | 0.06231 |
| medio | c1 | completed | 1/1 | 9/13/8 | 3 | 24/30 | **0,80** | **0,80** | 1 | 0 | 0 (0/0/0) | 5 | 0/17 CA | 25/25 | 0 | 0.095438 |
| kardex_llantas | c1 | completed | 2/1 | 18/18/1 | 4 | 37/37 | **1,00** | **1,00** | 0 | 0 | 0 (0/0/0) | 0 | 8/13 CA | 12/12 | 0 | 0.088143 |
| complejo | c1 | completed | 4/3 | 12/15/5 | 3 | 25/32 | **0,78** | **0,75** | 4 | 1 | 0 (0/0/0) | 2 | 2/16 CA | 19/19 | 0 | 0.078289 |
| farmacia | c1 | completed | 2/2 | 20/15/5 | 3 | 31/40 | **0,78** | **0,78** | 3 | 0 | 0 (0/0/0) | 6 | 1/14 CA | 3/3 | 0 | 0.079904 |

### Medias por caso frente a la línea base

| Caso | Corridas con Docker | Tasa real media | Línea base | Cambio |
|---|---|---|---|---|
| simple | 1 | **1,00** | 1,00 | +0,00 |
| tienda_mascotas | 1 | **1,00** | – | – |
| medio | 1 | **0,80** | 0,24 | +0,56 |
| kardex_llantas | 1 | **1,00** | – | – |
| complejo | 1 | **0,78** | 0,73 | +0,05 |
| farmacia | 1 | **0,78** | – | – |

### Consistencia entre corridas (pass^k)

Sobre los criterios congelados del caso (mismo SHA-256 en todas las corridas) y sobre la corrida entera (tasa semántica 1). Una corrida sin informe cuenta como fallo.

| Caso | Corridas | Criterios | pass^1 | pass^2 | pass^3 | Corridas con tasa semántica 1 | pass^1 | pass^2 | pass^3 |
|---|---|---|---|---|---|---|---|---|---|
| simple | 1 | 11 | 1,00 | – | – | 0/1 | 0,00 | – | – |
| tienda_mascotas | 1 | 26 | 0,96 | – | – | 1/1 | 1,00 | – | – |
| medio | 1 | 17 | 0,00 | – | – | 0/1 | 0,00 | – | – |
| kardex_llantas | 1 | 13 | 0,62 | – | – | 1/1 | 1,00 | – | – |
| complejo | 1 | 16 | 0,12 | – | – | 0/1 | 0,00 | – | – |
| farmacia | 1 | 14 | 0,07 | – | – | 0/1 | 0,00 | – | – |

### Cabecera–detalle (origen del cuerpo, clasificación de la sonda)

- medio c1: register_sale: ocl, rechazo_regla
- kardex_llantas c1: register_purchase: ocl, conforme; register_sale: ocl, conforme
- complejo c1: register_purchase: llm, rechazo_no_trazable; register_sale: llm, rechazo_regla
- farmacia c1: register_purchase: ocl, rechazo_regla; register_sale: llm, conforme
