## R3d

| Caso | Corrida | Estado | Intentos CODE/DOCKER | Cuerpos p/o/L | Nivel Docker | Conformes | **Tasa real** | **Tasa semántica** | Reglas verif. | Defectos 4xx | 5xx (modelo/deriv./plantilla) | Sin dep. | Aceptación | Permisos 403 | Roles en PIM | USD |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| simple | c1 | completed | 1/1 | 10/8/0 | 4 | 18/18 | **1,00** | **1,00** | 0 | 0 | 0 (0/0/0) | 0 | 11/11 CA | – | 1 | 0.01823 |
| tienda_mascotas | c1 | exhausted | None/None | 0/0/0 | – | –/– | **–** | **–** | – | – | – (0/0/0) | – | – | – | 0 | 0.080956 |
| medio | c1 | completed | 2/2 | 7/8/2 | 4 | 17/17 | **1,00** | **1,00** | 0 | 0 | 0 (0/0/0) | 0 | 14/17 CA | 17/17 | 0 | 0.056085 |
| kardex_llantas | c1 | completed | 3/3 | 11/15/6 | 3 | 31/32 | **0,97** | **0,97** | 0 | 1 | 0 (0/0/0) | 0 | 2/13 CA | 6/6 | 3 | 0.13161 |
| complejo | c1 | completed | 3/3 | 12/10/9 | 3 | 30/31 | **0,97** | **0,97** | 0 | 0 | 0 (0/0/0) | 1 | 12/16 CA | 30/30 | 0 | 0.082893 |
| farmacia | c1 | completed | 1/1 | 10/20/3 | 4 | 33/33 | **1,00** | **1,00** | 0 | 0 | 0 (0/0/0) | 0 | 12/14 CA | 3/3 | 3 | 0.075993 |

### Medias por caso frente a la línea base

| Caso | Corridas con Docker | Tasa real media | Línea base | Cambio |
|---|---|---|---|---|
| simple | 1 | **1,00** | 1,00 | +0,00 |
| tienda_mascotas | 0 | **–** | – | – |
| medio | 1 | **1,00** | 0,24 | +0,76 |
| kardex_llantas | 1 | **0,97** | – | – |
| complejo | 1 | **0,97** | 0,73 | +0,24 |
| farmacia | 1 | **1,00** | – | – |

### Consistencia entre corridas (pass^k)

Sobre los criterios congelados del caso (mismo SHA-256 en todas las corridas) y sobre la corrida entera (tasa semántica 1). Una corrida sin informe cuenta como fallo.

| Caso | Corridas | Criterios | pass^1 | pass^2 | pass^3 | Corridas con tasa semántica 1 | pass^1 | pass^2 | pass^3 |
|---|---|---|---|---|---|---|---|---|---|
| simple | 1 | 11 | 1,00 | – | – | 1/1 | 1,00 | – | – |
| tienda_mascotas | 1 | – | – | – | – | 0/1 | 0,00 | – | – |
| medio | 1 | 17 | 0,82 | – | – | 1/1 | 1,00 | – | – |
| kardex_llantas | 1 | 13 | 0,15 | – | – | 0/1 | 0,00 | – | – |
| complejo | 1 | 16 | 0,75 | – | – | 0/1 | 0,00 | – | – |
| farmacia | 1 | 14 | 0,86 | – | – | 1/1 | 1,00 | – | – |

### Cabecera–detalle (origen del cuerpo, clasificación de la sonda)

- medio c1: register_sale: ocl, conforme
- kardex_llantas c1: register_purchase: llm, conforme; register_sale: llm, conforme
- complejo c1: register_purchase: llm, conforme
- farmacia c1: register_sale: llm, conforme
