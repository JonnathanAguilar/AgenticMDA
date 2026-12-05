# ADR-030 — El cuerpo de las operaciones se deriva del PIM cuando este lo especifica

**Estado:** Aceptado (implementado el 10 de octubre de 2026, fase R2-F3)
**Fecha:** 10 de octubre de 2026
**Origen:** reunión 02 con los tutores (3-oct): el LLM solo en los puntos de decisión; las
transformaciones entre modelos, con plantillas deterministas. Continúa el ADR-029.
**Sustituye en parte a:** ADR-010 («el modelo escribe los cuerpos algorítmicos de todas
las operaciones»).

---

## Contexto

Desde el ADR-010, el esqueleto del proyecto (modelos, esquemas, routers, DDL, frontend)
se genera con Jinja2, pero el agente de código escribe el cuerpo de **todas** las
operaciones de dominio, también las que el PIM ya especifica por completo. Ejemplos de la
ejecución de reservas del 10-oct:

- `confirm_appointment`: el PIM dice `pre: …exists(a | a = appointment_id and a.status = 'agendada')`
  y `post: self.status = 'confirmada' and self.confirmed = true and self.confirmation_datetime = confirmation_datetime`.
  No hay nada que decidir: cargar la cita, comprobar el estado y asignar tres columnas.
- `register_product`: un alta cuyas entradas se llaman como los atributos.

El análisis de los cuerpos de la demostración (R2-F1) mostró que los defectos del CODE
vienen del modelo: columnas obligatorias sin valor, campos de salida olvidados, Strategy
mal invocado. Cada cuerpo trivial escrito por el modelo es una oportunidad de ese error y
cuesta tokens.

## Decisión

1. **Un compilador de operaciones** (`services/transformaciones/cuerpos.py`) decide, para
   cada operación, si su cuerpo se deriva del PIM o lo escribe el agente, y en el primer
   caso arma un plan que una plantilla Jinja2 por estilo convierte en código
   (`templates/<estilo>/app/services/cuerpo.py.jinja2`).
2. **Traducción de OCL a Python** (`services/transformaciones/ocl_a_python.py`), con tipos
   y en los dos estilos (sesión del ORM o unidad de trabajo):
   - la instancia por su clave (`patient.allInstances()->any(p | p = patient_id)`) se
     carga una vez (`session.get` / `uow.<tabla>.obtener`);
   - la unicidad (`->forAll(p | p.cedula <> cedula)`) y la existencia por valores son una
     consulta filtrada, no un recorrido;
   - comparar un rol con una referencia usa la clave foránea;
   - lo que no tiene una traducción única (comparar una fecha con una fecha y hora,
     aritmética sobre fechas, `@pre` de otra instancia) no se traduce.
3. **Qué se deriva.** Precondiciones → guardas (`ValueError` con su texto → 422 de regla).
   Postcondiciones → el efecto que las hace verdaderas: igualdad sobre un atributo
   (asignación, con `@pre` para el valor anterior y `implies` para un efecto condicional),
   `exists(e | e.a = x)` en un alta, `result.campo = expr`, `result->forAll(...)` como
   filtro de un listado, «deja de existir» como borrado. La naturaleza aporta lo implícito:
   un alta asigna las entradas homónimas de una columna; una actualización, las que lleguen;
   una eliminación sin estado que fijar, borra.
4. **Cuándo no** (el agente escribe el cuerpo, con el motivo registrado): una condición
   sin OCL, una postcondición que no describe un efecto (`a.end > a.start`), una entrada que
   ninguna condición usa, una entrada lista (crear sus elementos no está especificado), una
   regla de cálculo con Strategy, un campo de resultado sin definir o un alta que no da
   valor a una columna obligatoria.
5. **El agente recibe solo las operaciones restantes**; si no queda ninguna, la capa CODE
   no llama al modelo. Un cuerpo que el modelo envíe para una operación derivada se ignora:
   el PIM manda sobre la inferencia.
6. **Trazabilidad:** `CodeArtifact.cuerpos` registra el origen de cada cuerpo
   (`plantilla`, `ocl` o `llm`) y el motivo; el archivo de una operación derivada es de
   origen `plantilla`.
7. **PIM v4** en Atlas: pide los efectos como igualdades con el valor final, `result.campo`
   para los campos calculados y `result->forAll` en los listados, y asignar solo valores
   disponibles. Cuanto más formal el PIM, menos inferencia en el código.

Además, y porque las operaciones derivadas lo hicieron visible: el router generado declara
los parámetros de ruta (`GET /products/{product_id}` ya no exige `?product_id=`) y registra
las rutas sin parámetros antes que las parametrizadas, para que `/products/{product_id}` no
capture `/products/list-low-stock`.

## Alternativas consideradas

- **Solo CRUD por plantilla** (el plan inicial). Deja al modelo las acciones de estado
  (`confirmar`, `anular`, `descontar existencia`), que son la mayoría de las operaciones de
  una PYME y están igual de especificadas en OCL.
- **Que el modelo escriba todo y se verifique contra el OCL en ejecución.** Comprueba,
  pero no evita el error ni el costo.
- **Un intérprete de OCL en el código generado.** Haría el código ilegible y dependiente
  del pipeline; la tesis compara la legibilidad del código generado.

## Consecuencias

- El tamaño de la parte del agente pasa a ser una medida de **cuán completo es el PIM**,
  no una decisión de diseño. En las ejecuciones del 10-oct con PIM v4: 10 de 24 operaciones
  derivadas en facturación y 7 de 19 en reservas (con PIM v3: 4/14 y 1/16); la petición al
  agente de código, un 31 % y un 24 % más corta.
- Un PIM incompleto produce un cuerpo fiel al PIM e incompleto: si una postcondición no
  recalcula un total, el código tampoco. Es lo correcto en MDA (el modelo es la
  especificación) y se corrige en el PIM.
- El código derivado es reproducible y legible (cargas por clave, guardas con el texto de
  la precondición, asignaciones), y no sufre los defectos del modelo.
- Experimentos: la capa CODE mide ahora solo los cuerpos que el PIM no especifica; se
  reporta la proporción derivada junto a los tokens.

## Relación con los objetivos de la tesis

Extiende al comportamiento el principio del ADR-029: transformaciones deterministas entre
modelos y el LLM en los puntos de decisión. Refuerza el OE1 (coherencia del código con el
PIM, por construcción) y reduce el costo del OE3.
