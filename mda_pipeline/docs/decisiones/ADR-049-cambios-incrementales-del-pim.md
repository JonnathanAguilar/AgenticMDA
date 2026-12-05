# ADR-049 — Cambios incrementales del PIM

**Estado:** Aceptado (implementado el 19 de octubre de 2026, fase M6e)
**Fecha:** 19 de octubre de 2026
**Origen:** pregunta del autor del 19‑oct: si en el PIM el campo `identificador` pasa a llamarse `cedula`, ¿cómo se
vuelve a correr sin que el LLM rehaga todo, para que solo se actualice ese atributo? Amplía
[ADR-029](ADR-029-psm-determinista.md) y la ejecución desde el CIM (C4).

---

## Contexto

Un cambio pequeño en el PIM obligaba a dos cosas caras. Pedirle al LLM que reescribiera el PIM entero, con el riesgo de
que tocara lo que nadie pidió. Y relanzar desde el CIM: el agente PIM, ARQ y PATRONES vuelven a correr, y el agente de
código reescribe todos los cuerpos aunque su contrato no haya cambiado.

## Decisión

1. **Un renombre es una refactorización del modelo, sin LLM** (`services/transformaciones/refactorizar.py`).
   `renombrar_atributo(pim, entidad, de, a)` actualiza:
   - **el OCL sobre el árbol y con los tipos del comprobador.** `c.status` cambia si `c` es de la entidad, y `e.status`
     de otra entidad no cambia: no es un reemplazo de texto. También cambian `result.x` y los elementos de `result` en
     las operaciones de la entidad;
   - **las entradas homónimas.** Son la de la operación de la entidad y la que el OCL compara con el atributo
     (`c.cedula = cedula`), junto con sus usos;
   - **los campos del resultado** con el mismo nombre en las operaciones de la entidad;
   - **el identificador natural y las marcas del PSM** (`entidad.atributo`).

   Lo que no se puede analizar (OCL inválido) queda igual y se avisa. Un nombre inválido o ya en uso se rechaza con el
   motivo.
2. **El editor lo detecta solo.** Si en una edición manual un atributo cambia de nombre en la misma posición y con el
   mismo tipo, `editar_pim` propaga el renombre antes del Micro‑QA. Lo que el usuario ya actualizó a mano queda como lo
   dejó.
3. **«Nueva ejecución desde este PIM»** (`POST /runs/{id}/desde-pim`). La ejecución nueva arranca en el **PSM** y copia
   REQUISITOS, el CIM, el estilo (ARQ) y las políticas (PATRONES) de la de origen. El PIM editado pasa el mismo Micro‑QA
   que una edición en la revisión. La metadata guarda el origen, la huella del PIM, los renombres y los cambios
   narrados.
4. **Los cuerpos del LLM se reutilizan por la huella de su contrato** (`huella_de_contrato`). La huella es el SHA‑256
   de lo que el modelo ve para escribir un cuerpo: el contrato de la operación, las columnas de las tablas que toca y el
   estilo. La ejecución nueva hereda los cuerpos de la de origen. En el primer intento, los de huella igual se
   conservan sin llamar al modelo y solo se piden los demás. Si no queda ninguno, la capa CODE no gasta tokens. Lo
   heredado pasa el mismo Micro‑QA, y si lo rechaza, la reparación C3 pide solo lo señalado. El evento de generación
   informa cuántos cuerpos se heredaron.

## Consecuencias

- Renombrar `identificador` → `cedula` cuesta cero tokens hasta el PSM. En el código, el LLM solo reescribe los cuerpos
  cuya firma o tablas cambiaron.
- La interfaz (jueves 22) ofrece «Nueva ejecución desde este PIM» y el chat del PIM puede pedir el renombre en lenguaje
  natural: el LLM traduce la frase a `renombrar_atributo` y el motor lo aplica.
- **Límite:** solo los renombres de atributos son refactorizaciones automáticas. Agregar o quitar elementos sigue siendo
  una edición del PIM que pasa el Micro‑QA. Las políticas de PATRONES se copian tal cual: si una cita una operación que
  la edición borró, la derivación del PSM lo rechaza.
