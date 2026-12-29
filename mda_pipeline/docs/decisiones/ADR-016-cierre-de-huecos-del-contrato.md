# ADR-016 — Cierre de los huecos del contrato que la Macro-QA reveló

**Estado:** Aceptado, parcialmente superseded
**Fecha:** 22 de septiembre de 2026
**Fase:** 8a

> **Nota de reemplazo (R2-F2).** El [ADR-029](ADR-029-psm-determinista.md) retira el
> agente de la capa PSM: el PSM ya no lo escribe un modelo, se deriva del PIM de forma
> determinista. Lo que este documento decide sobre los huecos del contrato del PSM sigue vigente como contrato del
> artefacto; lo que supone un modelo que lo genera queda reemplazado.

---

## Contexto

La Macro-QA de las Fases 6 y 7 encontró artefactos que atravesaban los Micro-QA del PIM
y del PSM como válidos y fallaban con el sistema en marcha:

| Hueco | Síntoma observado |
|---|---|
| `valor_por_defecto` era texto SQL libre | `DEFAULT owner`: un literal sin comillas que PostgreSQL interpretó como columna (Fase 7, hallazgo 3) |
| Clave primaria entera sin autoincremento | `NotNullViolation` al insertar en `products.id BIGINT` (Fase 6, hallazgo 4) |
| Campo de salida sin procedencia | `resolver_tipo_campo` lo tipaba como `str`; el cuerpo devolvía un `int` y la respuesta daba 500 (Fase 6, hallazgo 3) |
| El PIM sin tipo colección | Las líneas de venta se declararon `referencia` (un `int`); el cuerpo las iteraba (Fase 6, hallazgo 4) |

Además, un campo de `esquema_entrada` que no era entrada de la operación se aceptaba y
el router lo descartaba en silencio, sin llevarlo al servicio.

El OE1 promete contratos que *garanticen* la validez de cada transformación. Mientras
existan estos huecos, esa garantía es falsa para una clase de defectos conocida, y la
comparativa de motores (OE3) penalizaría a los modelos por defectos del contrato.

## Decisión

**Primero: el valor por defecto es un dato, no SQL.** `valor_por_defecto` pasa a ser
`{clase: literal | funcion, valor}`.
- Un literal se valida contra el tipo de la columna (entero, decimal, booleano, fecha,
  marca de tiempo, UUID, JSON) y contra la longitud de un `VARCHAR`.
- La sintaxis la decide la plantilla con el filtro `defecto_sql`: cita el literal y
  duplica las comillas internas.
- Una función pertenece a una lista cerrada (`CURRENT_TIMESTAMP`, `CURRENT_DATE`,
  `gen_random_uuid()`) y debe producir el tipo de su columna.
- Una columna `SERIAL` no admite valor por defecto.

**Segundo: una clave primaria que nadie aporta la genera la base.** En una tabla con
clave de una sola columna que no es clave foránea:
- si la clave es entera, debe ser `SERIAL`;
- si es UUID, debe llevar `gen_random_uuid()`.

Las claves de texto (identificadores naturales que aporta el cliente), las compuestas y
las que son a la vez clave foránea se admiten.

**Tercero: todo campo de una ruta tiene procedencia.** Es una regla cruzada con el PIM.
- `esquema_entrada` solo puede contener entradas de la operación de origen.
- `esquema_salida` puede contener entradas, columnas de la tabla de la entidad
  propietaria o campos declarados en `campos_derivados` con su tipo lógico.
- `resolver_tipo_campo` ya no tiene tipo por defecto: un campo sin procedencia es un
  defecto de plantillas y no un `str` silencioso.

**Cuarto: el PIM tiene un tipo colección.** `lista`, con `tipo_elemento`, que puede ser
una entidad del PIM o un tipo escalar.
- Solo se admite en las entradas de una operación. En un atributo se rechaza, porque una
  colección persistente es una relación.
- Una lista de una entidad se genera como `list[dict]`, y una de escalares como
  `list[tipo]`.
- La Macro-QA sondea una lista de entidad con un objeto que lleva cada uno de sus
  atributos.

**Quinto: la evidencia del OE1 se mide con pruebas de mutación.** A partir de artefactos
válidos se inyecta un defecto conocido cada vez y se comprueba si el Micro-QA lo
rechaza (`benchmarks/mutaciones.py`).
- Las mutaciones semánticas —válidas pero equivocadas sobre el negocio— se incluyen a
  propósito, con detección esperada nula, para medir el límite de un contrato
  estructural en lugar de ocultarlo.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Citar siempre `valor_por_defecto` en la plantilla** | Arregla `owner`, pero rompe `0` en un entero y `CURRENT_TIMESTAMP`: el problema es la ambigüedad del campo, no la plantilla. |
| **Exigir `SERIAL` a toda clave primaria** | Rechazaría claves naturales de texto y tablas de unión legítimas. |
| **Mantener `str` como tipo por defecto y registrar un aviso** | El aviso no impide la respuesta 500; es exactamente el comportamiento que produjo el hallazgo. |
| **Inferir el tipo de un campo derivado por su nombre** (`*_count` → `int`) | Heurística frágil y opaca; declarar el tipo cuesta un campo al modelo y es verificable. |
| **Tipo colección también en atributos** | Solaparía las relaciones del PIM y el mapeo a tablas del PSM; se deja para entradas, donde era el hueco real. |
| **Evidencia del OE1 solo con ejecuciones reales** | Depende del motor y cuesta tokens; la mutación mide el contrato aislado, de forma determinista. |

## Consecuencias

**Favorables.**
- El proyecto de referencia pasa por primera vez la Macro-QA con **nivel 4 de 4**: todas
  sus rutas conformes, cuando antes quedaba en 3 por el campo sin procedencia.
- **47 de 47** mutaciones detectables son rechazadas, incluidas las 9 que reproducen los
  huecos de esta decisión.
- La comparativa de motores ya no penaliza defectos del contrato.

**Adversas y su mitigación.**
- *Contrato más exigente.* Puede aumentar los rechazos y las reparaciones. Es el
  propósito, y el Objetivo 2 lo mide. Los prompts describen las reglas nuevas.
- *El contrato admite la colección, pero no puede obligar a usarla.* Declarar unas
  líneas de venta como `referencia` sigue siendo un artefacto válido: la mutación
  PIM-S01 no se detecta. Es un defecto semántico, fuera del alcance de un contrato
  estructural; lo capta la Macro-QA (un 500 atribuido al modelo) o la comparación con
  la referencia (Fase 9).
- *Artefactos anteriores con `valor_por_defecto` de texto* ya no validan con el
  esquema nuevo. Solo afecta a reprocesar ejecuciones antiguas; su texto y su informe
  siguen en Atlas.

## Relación con los objetivos de la tesis

Cierra el **OE1**: convierte «contratos estrictos» en una garantía medida (tasa de
detección por capa y clase de defecto), declarando su límite. Es además precondición
del **OE3**: sin ella, la calidad del código medida por la Macro-QA mezclaría defectos
del motor con defectos del contrato.
