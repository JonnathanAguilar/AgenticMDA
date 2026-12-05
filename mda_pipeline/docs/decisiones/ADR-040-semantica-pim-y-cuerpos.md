# ADR-040 — Más semántica en el PIM y menos cuerpos al LLM

**Estado:** Aceptado (implementado el 15 de octubre de 2026, fase M2)
**Fecha:** 15 de octubre de 2026
**Origen:** plan de mejora M0–M6 del 14‑oct, defectos D9–D11. Amplía [ADR-022](ADR-022-subconjunto-ocl.md) (OCL en
el PIM) y [ADR-029](ADR-029-psm-determinista.md) (cuerpos derivados).

---

## Contexto

Las fallas que quedaban en C5–C7, M0 y M1 se concentraban en los cuerpos que escribe el LLM, y cada cuerpo iba al LLM
porque el traductor OCL→Python no sabía hacerlo. El campo `motivo` de los cuerpos del LLM en 9 corridas (C7, M0 y M1,
tres casos cada una) da la lista exacta de esos huecos. En total eran 44 cuerpos:

| Forma que el traductor no derivaba | Cuerpos | Ejemplo |
|---|---|---|
| `@pre` sobre una instancia cargada por su clave | 15 | Un movimiento que actualiza el stock de su material |
| Campos de informes de una entidad propia o relacionada | 9 | `supplier_name`, `units_sold` |
| Dos valores a una columna en ramas excluyentes | 4 | Entrada y salida de un movimiento |
| Precondición «no hay condiciones previas» sin OCL | 4 | |
| `fecha_hora` comparada con `fecha` | 2 | El resumen del día |
| Otras | 10 | `->any()`, alta de una entidad relacionada, `<> null` |

Había además dos defectos del modelo:

- **D9. El PIM no tenía un tipo para un mes.** `report_month` se declaraba `texto`, la sonda enviaba `sonda-N` y el
  cuerpo del LLM que lo leía como AAAA-MM respondía 422 (C5–C7).
- **D10. El comprobador OCL no tipaba los operandos.** `s.sale_date = 'hoy'` o `stock + name` pasaban el Micro‑QA.

## Decisión

1. **`@pre` sobre una instancia cargada por su clave** (`material.allInstances()->any(m | m = material_id).stock@pre`),
   no solo sobre la instancia de la operación (`ocl_a_python.Traductor._previo`). Esas instancias se cargan antes de
   las guardas, así que su valor previo se lee antes de modificar nada.
2. **Ramas excluyentes.** Dos asignaciones a la misma columna son válidas si cada una tiene su condición y las
   condiciones son distintas (`cuerpos._asignar`). Sin condición en alguna de las dos, sigue siendo una
   contradicción.
3. **Fechas.**
   - Una `fecha_hora` comparada con una `fecha` compara el día calendario (`x.date()`).
   - Una fecha comparada con un `mes` es «cae en ese mes» (`x.strftime('%Y-%m')`).

   Son las únicas lecturas posibles. Fecha contra texto sigue sin traducirse.
4. **Precondición vacía.** Una precondición sin OCL (o con `true`) cuyo texto dice que no hay condiciones se ignora
   (`cuerpos._sin_condicion`).
5. **Tipo `mes` (AAAA-MM):**
   - en el PIM, con valor inicial validado;
   - en el PSM, `DATE` (el primer día del mes);
   - en la API generada, `Mes` (`app/core/tipos.py`): se recibe y se devuelve como `AAAA-MM`, y en el código es la
     fecha del primer día del mes;
   - en las sondas, el mes actual;
   - en el frontend, `<input type="month">`.

   La primera versión lo dejaba como texto con patrón. En la primera corrida de M2, el agente de código vio
   `report_month: Mes`, lo trató como una fecha (`report_month.year`) y tres informes respondieron 500. Como fecha,
   `Mes` se comporta como cualquier programador o LLM lo espera.
6. **OCL tipado en el Micro‑QA (`services/ocl/comprobador.py`).**
   - Cada operador exige operandos de su categoría: número, texto, temporal, booleano o instancia.
   - Una instancia se compara con otra o con una referencia.
   - Una invariante o condición tiene que ser booleana.
   - `result` sigue sin juzgarse.
7. **Una derivación no es un estado permanente.** El Micro‑QA del PIM rechaza una invariante que formaliza una regla
   de derivación del CIM comparando dos atributos propios con `<`, `<=`, `>` o `>=`.
   - Ejemplo: «un material está en alerta cuando su existencia baja del mínimo», escrita como
     `self.stock_quantity < self.minimum_quantity`.
   - Como CHECK, prohíbe toda entrada que suba la existencia sobre el mínimo. Así fallaron las tres altas de
     movimientos en la primera corrida de M2, aunque su código derivado era correcto.
   - Las igualdades de una derivación (`total = subtotal + iva`) y las cotas (`stock >= 0`) siguen valiendo.
   - Medido sobre los 13 PIM reales de M0, M1, C7 y M2, solo rechaza ese caso.
8. **PIM v11** (publicada en Atlas): la lista de tipos incluye `mes`, e INFORMES explica cómo filtrar por mes y por
   día.
9. **Arreglo aparte:** `pnpm build` del frontend genérico fallaba desde C6, porque una prueba usaba `process` sin los
   tipos de Node. Se corrigió y se recompiló `templates/frontend/dist`.

## Consecuencias

- **Sobre las 9 corridas grabadas, los cuerpos que van al LLM bajan de 44 a 25.** El caso simple queda con 0 en sus
  tres corridas: todo su código sale de plantillas y de OCL.
- **`tests/test_cuerpos_m2.py` prueba que el código derivado funciona.** Ejecuta la API generada en SQLite:
  - las entradas suman al stock y las salidas restan;
  - una salida mayor que el stock se rechaza con 422;
  - el resumen del día cuenta y suma los movimientos de hoy.
- **El OCL tipado no rechaza ninguno de los PIM reales de M0, M1 y C7**, así que no añade intentos al PIM en los
  casos de desarrollo.
- **Regresión de cierre (c2):**

  | Caso | Tasa real | M1 | Cuerpos del LLM |
  |---|---|---|---|
  | Simple | 1,00 | 1,00 | 0 |
  | Medio | 0,90 | 0,86 | 2 (eran 6–7) |
  | Complejo | 0,86 | 0,92 | 6 |

  La diferencia del complejo son dos rutas:
  - una baja que la sonda intenta sin existencia y que se rechaza por la regla de stock, una regla verificada;
  - un informe con cuerpo del LLM, `material_name`.
- **Quedan para el LLM:**
  - los informes agrupados (los más vendidos, las compras por proveedor);
  - recorrer filas existentes para modificar otra por cada una (anular una factura y devolver el stock de cada
    línea);
  - el alta de una entidad relacionada.

  El recorrido de filas existentes necesita que la carga de la fila de cada elemento ocurra dentro del bucle y no
  antes de las guardas. Se deja para después del congelamiento si hay tiempo.
