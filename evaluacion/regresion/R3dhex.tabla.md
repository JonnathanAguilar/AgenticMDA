## R3dhex

| Caso | Corrida | Estado | Intentos CODE/DOCKER | Cuerpos p/o/L | Nivel Docker | Conformes | **Tasa real** | **Tasa semántica** | Reglas verif. | Defectos 4xx | 5xx (modelo/deriv./plantilla) | Sin dep. | Aceptación | Permisos 403 | Roles en PIM | USD |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| simple | c1 | completed | 1/1 | 10/8/0 | 4 | 18/18 | **1,00** | **1,00** | 0 | 0 | 0 (0/0/0) | 0 | 11/11 CA | – | 1 | 0.002592 |
| medio | c1 | completed | 1/2 | 7/7/3 | 4 | 17/17 | **1,00** | **1,00** | 0 | 0 | 0 (0/0/0) | 0 | 16/17 CA | 17/17 | 0 | 0.010864 |
| kardex_llantas | c1 | completed | 3/4 | 11/15/6 | 4 | 32/32 | **1,00** | **1,00** | 0 | 0 | 0 (0/0/0) | 0 | 12/13 CA | 6/6 | 3 | 0.009707 |
| complejo | c1 | completed | 2/2 | 12/10/9 | 3 | 29/31 | **0,94** | **0,94** | 1 | 0 | 0 (0/0/0) | 1 | 13/16 CA | 30/30 | 0 | 0.008573 |
| farmacia | c1 | completed | 1/1 | 10/20/3 | 4 | 33/33 | **1,00** | **1,00** | 0 | 0 | 0 (0/0/0) | 0 | 12/14 CA | 3/3 | 3 | 0.006037 |

### Medias por caso frente a la línea base

| Caso | Corridas con Docker | Tasa real media | Línea base | Cambio |
|---|---|---|---|---|
| simple | 1 | **1,00** | 1,00 | +0,00 |
| medio | 1 | **1,00** | 0,24 | +0,76 |
| kardex_llantas | 1 | **1,00** | – | – |
| complejo | 1 | **0,94** | 0,73 | +0,21 |
| farmacia | 1 | **1,00** | – | – |

### Consistencia entre corridas (pass^k)

Sobre los criterios congelados del caso (mismo SHA-256 en todas las corridas) y sobre la corrida entera (tasa semántica 1). Una corrida sin informe cuenta como fallo.

| Caso | Corridas | Criterios | pass^1 | pass^2 | pass^3 | Corridas con tasa semántica 1 | pass^1 | pass^2 | pass^3 |
|---|---|---|---|---|---|---|---|---|---|
| simple | 1 | 11 | 1,00 | – | – | 1/1 | 1,00 | – | – |
| medio | 1 | 17 | 0,94 | – | – | 1/1 | 1,00 | – | – |
| kardex_llantas | 1 | 13 | 0,92 | – | – | 1/1 | 1,00 | – | – |
| complejo | 1 | 16 | 0,81 | – | – | 0/1 | 0,00 | – | – |
| farmacia | 1 | 14 | 0,86 | – | – | 1/1 | 1,00 | – | – |

### Cabecera–detalle (origen del cuerpo, clasificación de la sonda)

- medio c1: register_sale: llm, conforme
- kardex_llantas c1: register_purchase: llm, conforme; register_sale: llm, conforme
- complejo c1: register_purchase: llm, conforme
- farmacia c1: register_sale: llm, conforme
