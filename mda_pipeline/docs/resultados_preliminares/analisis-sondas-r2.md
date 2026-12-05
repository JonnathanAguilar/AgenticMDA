# Análisis de las pruebas de integración del 3-oct (R2-F1)

**Fecha:** 9 de octubre de 2026
**Origen:** reunión 02, próximo paso «Investigar resultados de pruebas: analizar las
causas de los errores en las pruebas de arquitectura».
**Datos:** benchmarks/resultados/sondas-r2.json,
generados con `python -m scripts.reevaluar_sondas <run>...`.

## Qué se mostró en la reunión

En la demostración del 3-oct, la Macro-QA marcó como «no conformes» la mayoría de las
rutas de las tres últimas ejecuciones (deepseek-flash, revisión automática):

| Ejecución | Caso | Conformes | 4xx | 5xx |
|---|---|---|---|---|
| `run-20261003-132237-c47862` | (sin caso, facturación) | 6/25 | 10 | 9 |
| `run-20261003-125350-c7a0f1` | reservas_consultorio | 3/19 | 15 | 1 |
| `run-20261003-051549-bdacc5` | inventario_proveedores | 9/15 | 5 | 1 |

## Diagnóstico

**1. La mayoría de los «fallos» eran reglas de negocio bien aplicadas.** Los 30
rechazos 4xx de las tres ejecuciones eran respuestas 422 del manejador de reglas del
servicio generado, por ejemplo «El producto indicado no existe.» o «El paciente debe
tener tres o más faltas acumuladas.». La sonda enviaba datos sin crear antes las filas
de las que dependían (un `1` inventado como clave foránea) y en un orden que no
respetaba las dependencias. El servicio respondía bien; la medida castigaba a la sonda.

**2. Algunas entidades no se pueden crear desde la API.** En `reservas_consultorio`
ninguna historia pide registrar dentistas ni unidades dentales, así que el PIM no
tiene esas operaciones y la API no las expone. Sin dentistas no se puede agendar una
cita, y sin cita fallan todas las rutas que la usan. No es un fallo del código: es un
**hueco de completitud del PIM**. La demostración ya lo resolvía sembrando datos de
ejemplo; la Macro-QA no.

**3. Errores reales del código generado.** Una vez que la sonda llega al código:

| Defecto | Ejecución | Origen | Qué lo corrige |
|---|---|---|---|
| `cannot cast type smallint to uuid`: PK `UUID` en unas tablas y FK `SMALLINT`/`INTEGER` en otras; el PIM tipa `referencia` como entero | 132237 | **PSM** generado por el LLM | R2-F2: PSM determinista (`id SERIAL`, FK `INTEGER` siempre) |
| Salida incompleta: `register_no_show` devuelve un diccionario sin `nombre` ni `cedula` → `ValidationError` → 500 | 125350 | **Cuerpo** del CODE | Regla 3b del Micro-QA del CODE (R2-F1): se detecta y se repara antes de Docker |
| Políticas Strategy llamadas con argumentos de menos (`rn_04_estandar() missing 1 required positional argument`) | 125350, 051549 | **Cuerpo** del CODE / patrón Strategy | Pendiente: R2-F3 y R2-F9 (contrato de la política en la firma) |
| `ck_products_rn_14` incumplido: el PIM convirtió una **alerta** («stock bajo») en invariante (`self.stock_quantity < self.low_stock_level`) | 132237 | **PIM** generado por el LLM | Defecto de modelado que la revisión humana debe detectar; la sonda ya cumple la invariante |
| Columnas nulables exigidas en la salida | (potencial) | Plantilla | R2-F1: salidas nulables como `| None = None` |

## Lo que cambió en la medición (R2-F1)

- **Clasificación por el cuerpo de la respuesta.** `rechazo_regla` (422 del manejador
  de reglas o de una restricción de la base), `rechazo_contrato` (validación de la
  petición de FastAPI: la sonda y el esquema no coinciden) y `sin_dependencia` (la
  sonda no se envió porque ninguna anterior creó la fila que necesitaba). Nueva
  métrica `tasa_conformidad_ajustada` = conformes / (total − reglas − sin dependencia),
  que se reporta junto a la histórica `tasa_conformidad`.
- **Datos coherentes.** Orden topológico de las altas por claves foráneas y por las
  referencias de sus entradas (también dentro de las listas de líneas); capturas por
  entidad; referencias opcionales en nulo en lugar de un `1` inventado; valores
  ajustados para cumplir las invariantes simples (`services/ocl/satisfacer.py`).
- **Siembra.** Las entidades sin ruta de alta se siembran por SQL tras aplicar el DDL,
  con la misma función que la demostración.
- **El servicio generado explica sus rechazos.** `{"tipo": "regla_negocio"}` en el
  manejador de `ValueError`, y un manejador nuevo de `IntegrityError` que cita la
  restricción y la regla (`ck_<tabla>_rn_NN` → `RN-NN`).

## Resultados: mismas ejecuciones, misma salida del modelo

`scripts/reevaluar_sondas.py` vuelve a renderizar solo los archivos de plantilla y
conserva los cuerpos que escribió el modelo, de modo que la comparación aísla el cambio
de medición de la variabilidad del LLM.

| Ejecución | Medida | Conformes | Reglas | Contrato | Otros 4xx | 5xx | Sin dep. | Tasa | Ajustada |
|---|---|---|---|---|---|---|---|---|---|
| 132237 | original | 6/25 | — | — | 10 | 9 | — | 0,24 | — |
| | original reclasificada | 6/25 | 10 | 0 | 0 | 9 | 0 | 0,24 | 0,40 |
| | **R2-F1** | 7/25 | 7 | 1 | 0 | 0 | 10 | 0,28 | 0,88 |
| 125350 | original | 3/19 | — | — | 15 | 1 | — | 0,16 | — |
| | original reclasificada | 3/19 | 15 | 0 | 0 | 1 | 0 | 0,16 | 0,75 |
| | **R2-F1** | 4/19 | 5 | 0 | 0 | 3 | 7 | 0,21 | 0,57 |
| 051549 | original | 9/15 | — | — | 5 | 1 | — | 0,60 | — |
| | original reclasificada | 9/15 | 5 | 0 | 0 | 1 | 0 | 0,60 | 0,90 |
| | **R2-F1** | 9/15 | 2 | 0 | 0 | 3 | 1 | 0,60 | 0,75 |

**Cómo leerlo.**
- La reclasificación de los informes originales confirma el diagnóstico 1: **todos** los
  4xx eran reglas de negocio.
- Con la medición nueva, las sondas **llegan más lejos** y descubren más errores reales:
  la tasa ajustada baja en 125350 y 051549 porque aparecen 5xx de Strategy que antes
  quedaban ocultos detrás de un rechazo. Es la medida más honesta, no un empeoramiento
  del código.
- En 132237 los 9 errores 5xx desaparecen solo porque la venta **ya no llega a
  insertarse**: el `rechazo_contrato` de `POST /sales` es el mismo defecto de tipos
  (`customer_id` entero frente a un `id` UUID), ahora visible en la entrada. Las 10
  sondas sin dependencia cuelgan de esa venta. **No es un arreglo, es una mejor
  localización del defecto**, que corrige R2-F2.
- La **regla 3b** del Micro-QA del CODE habría rechazado 12 cuerpos incompletos en dos
  de las tres ejecuciones (4 en 132237 y 8 en 125350), entre ellos el
  `register_no_show` que dio 500 en la demostración.

## Consecuencias

- Las tasas de conformidad anteriores a R2-F1 no son comparables con las nuevas: el
  informe conserva la tasa histórica para la comparación y agrega la ajustada.
- En el catálogo de mutaciones del OE1, `CODE-S01` («devuelve un diccionario vacío
  antes de hacer nada») era un límite semántico y ahora la regla 3b lo detecta. Se
  separó en `CODE-C05` (diccionario literal incompleto, detectado) y `CODE-S01` (salida
  temprana no literal, que sigue siendo un límite). Los resultados OE1 v1 se refieren
  al catálogo anterior; la corrida final (R1-F10) usa el nuevo.
- La completitud del PIM (entidades sin alta) es un hallazgo para la revisión humana de
  requisitos (R2-F6): un requisito «registrar dentistas» faltaba en el caso.
