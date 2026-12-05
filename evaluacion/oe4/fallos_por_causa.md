# OE4: fallos del sistema por causa, criterio por criterio

Fuente: `resultados/<caso>/pipeline-medir-<corrida>/medicion.json` de las seis corridas
oficiales del sistema, y `pipeline-sens-*` para las causas que un primer fallo ocultaba.
129 criterios evaluados (22 × 3 en la tienda y 21 × 3 en la ferretería): 72 cumplidos y
57 fallidos.

**Causa observada:** el primer paso que falla. **Causa de fondo:** la que queda cuando se
quita la observada (análisis de sensibilidad de 0febf8: con una cédula de 10 dígitos, 8 de
los 12 criterios pasan a fallar por el descuento obligatorio).

| Corrida | Caso | Criterios fallidos | Causa | Tipo |
|---|---|---|---|---|
| 8138b0 | tienda | CA-05, 06, 08–22 (17) | El plan envió la categoría en plural («abarrotes»); la app solo admite «abarrote» y el OpenAPI no publica los valores | Contrato (no semántico) |
| f1f993 | tienda | CA-11 (1) | El plan comparó el número de venta contra un paso equivocado | Medición (no semántico) |
| f23ea1 | tienda | ninguno | | |
| 0febf8 | ferretería | CA-06–16, 21 (12) | La app exige 10 caracteres en la cédula y el OpenAPI no publica el mínimo | Contrato. De fondo: 4 no semánticos y 8 por el descuento obligatorio |
| 0febf8 | ferretería | CA-01 (1) | Envió «galón»; la app guarda y devuelve «galon», el valor admitido, que el OpenAPI no publica | Contrato (no semántico) |
| 0febf8 | ferretería | CA-05 (1) | Envió «rollos»; la app solo admite «rollo» | Contrato (no semántico) |
| b0a7f6 | ferretería | CA-01, CA-05 (2) | «galón» frente a «galon» y «volquetadas» frente a «volquetada» | Contrato (no semántico) |
| b0a7f6 | ferretería | CA-11 (1) | Envió «nota de venta»; la app admite «nota_venta», valor no publicado | Contrato (no semántico) |
| b0a7f6 | ferretería | CA-08, CA-09 (2) | IVA mal calculado respecto del descuento | Semántico (PIM) |
| b0a7f6 | ferretería | CA-13–15 (3) | Error 500 en proformas: el PIM guarda sus líneas como líneas de venta sin venta | Semántico (modelado del PIM) |
| b0a7f6 | ferretería | CA-16 (1) | El número de venta no es consecutivo (todas con 0): el PIM no lo declaró como tal | Semántico (PIM) |
| b0a7f6 | ferretería | CA-19, CA-20 (2) | La lista de productos por agotarse sale vacía | Semántico (PIM) |
| b0a7f6 | ferretería | CA-21 (1) | No existen los gastos del local ni el informe mensual | Semántico (requisito omitido) |
| 8ac078 | ferretería | CA-06, 07, 11, 12, 14–16, 21 (8) | Descuento obligatorio del 2 o del 3 % | Semántico (PIM) |
| 8ac078 | ferretería | CA-08, 09, 13 (3) | IVA calculado antes del descuento | Semántico (PIM) |
| 8ac078 | ferretería | CA-05, CA-10 (2) | La existencia se modeló por modalidad de venta y la consulta sale vacía | Semántico (modelado del PIM) |

## Resumen

| | Causa observada | Causa de fondo |
|---|---|---|
| Contrato que no publica lo que la app exige | 34 | 26 |
| Plan de medición | 1 | 1 |
| **No semántico** | **35 (61 %)** | **27 (47 %)** |
| **Semántico** (decisiones del PIM, requisito omitido) | **22 (39 %)** | **30 (53 %)** |
| Total | 57 | 57 |

En la tienda (caso de desarrollo) ningún fallo es semántico. Los 30 semánticos de fondo
están todos en la ferretería (caso de confirmación).

## Corrección determinista (rama `r4/contrato-publica-restricciones`)

- `services/m2t_service.py::_restricciones_publicadas` y la plantilla
  `templates/python_fastapi/app/schemas/esquema.py.jinja2`: los esquemas de entrada
  publican en el OpenAPI `enum`, `minLength` y `maxLength` desde el PIM. Solo se documentan:
  la regla la sigue haciendo cumplir el CHECK de la base, con su mensaje del negocio.
- `normalizar_opcion` acepta además el plural del valor admitido («rollos» → «rollo»).
- Pruebas: `tests/test_oe4_correcciones.py::test_r4_*` (4). Suite completa: 1725 aprobadas.

**Proyección, no medición:** si los 27 fallos no semánticos de fondo desaparecieran, la
cobertura del sistema pasaría de 72/129 = 0,56 a 99/129 = 0,77. Para afirmarlo hay que
repetir las corridas con la plataforma corregida.
