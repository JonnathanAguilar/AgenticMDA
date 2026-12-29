# ADR-047 — Patrones que el motor aprende a derivar sin LLM

**Estado:** Aceptado (implementado el 19 de octubre de 2026, fase M6b)
**Fecha:** 19 de octubre de 2026
**Origen:** los «límites conocidos» de la fase M5b y el recuento de las operaciones
que en la línea base M5b5 todavía escribía el LLM (33 de 76). Amplía [ADR-030](ADR-030-cuerpos-derivados-del-pim.md)
(cuerpos derivados del PIM).

---

## Contexto

Lo que falla en el pipeline son, sobre todo, los cuerpos que escribe el LLM: el motor determinista los manda al LLM
cuando no reconoce la forma del OCL. Agrupadas por forma, las 33 operaciones de M5b5 tienen unas pocas causas que se
repiten. La más costosa es «cada línea crea un movimiento en el kárdex», que concentra los fallos del kárdex y del
complejo.

## Decisión

1. **Crear una fila de otra entidad.** `E.allInstances()->exists(e | e.a = v and ...)` en una operación que modifica
   significa que queda creada una fila de E con esos valores. Dentro de `lines->forAll(l | ...)` es una fila por
   línea, que se crea después de los demás efectos de la línea, porque el saldo del kárdex lee la existencia ya
   actualizada. La fila nueva se enlaza con la línea, con el documento y con lo que la línea referencia cuando E tiene
   esa clave foránea y el OCL no la fija. Si queda una columna obligatoria sin valor, el cuerpo va al agente con el
   motivo exacto: el PIM no dice cuánto vale.
2. **Condiciones que solo comprueban.** No piden un efecto: el cuerpo las cumple sin hacer nada y el oráculo las
   sigue evaluando. Son el marco (`x.a = x.a@pre`, «las ventas conservan su precio»), `result = la instancia` en una
   consulta, la completitud de un listado (`E->forAll(e | A implies result->excludes(e))`) y
   `A implies result.x = 0` cuando `result.x` ya está definido. Una eliminación cuyo marco conserva la instancia no
   la borra.
3. **Consulta por el identificador natural** (`find_product_by_code`): se carga con `obtener_por`, por la columna
   única.
4. **«ahora».** Es una variable reservada de tipo fecha y hora, válida solo en pre y postcondiciones:
   `self.voided_at = ahora`, `b.expiry_date > ahora`. El cuerpo la traduce a `datetime.now()`, con la zona horaria
   del contenedor. El oráculo evalúa después de la operación y compara la igualdad con cinco minutos de margen.
5. **Seguridad del motor.** No se deriva una división por una suma o un conteo que puede ser cero: en OCL es
   `invalid` y en el código es un 500. Se exceptúa la suma sobre la entidad que la operación da de alta, porque la
   fila nueva ya está en ella. El oráculo sí evalúa esas divisiones. La regla de entradas opcionales (ADR-046) ve
   además que el iterador de `allInstances()` nunca es null.
6. **Informe por grupo** («cuánto le compramos a cada proveedor»): el motor ya lo deriva cuando el PIM lo modela
   como un listado de la entidad del grupo con totales por fila. Pasó así en M5b3 y M5b4. La descripción de
   `resultado` en el metamodelo indica esa forma. Se descartó endurecer el Micro-QA para rechazar campos que solo
   aparecen comparados: sobre los 152 PIM guardados rechazaba 54, y a cuatro días del congelamiento habría
   trasladado los fallos a reparaciones del PIM, que tienen cota de intentos.

## Consecuencias

- Sobre los PIM ya guardados, sin volver a llamar al LLM, las operaciones que van al agente bajan de 33 a 23 en
  M5b5 y de 23 a 18 en M5. Cada cambio de código respecto del motor anterior se revisó uno por uno
  (`comparar.py` sobre M5, M5b3, M5b4 y M5b5).
- Un cuerpo de M5 que el motor ya derivaba pasa al agente: el costo promedio sin compras dividía por cero.
- Todo es vocabulario del metamodelo o reglas deterministas: el LLM sigue interpretando solo el lenguaje natural.
