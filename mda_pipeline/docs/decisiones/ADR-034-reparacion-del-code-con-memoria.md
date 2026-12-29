# ADR-034 — Reparación del CODE con memoria: se conserva lo válido y se pide solo lo que falló

**Estado:** Aceptado (implementado el 10 de octubre de 2026, fase C3)
**Fecha:** 10 de octubre de 2026
**Origen:** diagnóstico del 10‑oct, falla F03 (causa raíz n.º 3: «bucle del CODE sin
memoria del candidato»). Plan de corrección, fase C3.
**Extiende:** ADR-028 (reparación con la respuesta rechazada), que solo cubría las capas JSON.

---

## Contexto

ADR-028 hizo que las capas de modelo repararan viendo su respuesta rechazada. La capa
CODE quedó fuera: su candidato no es la salida del modelo, sino el ensamblaje del
esqueleto con los cuerpos, y la reparación reenviaba solo la petición y el error.

El modelo reescribía entonces **todos** los cuerpos desde cero, y el error saltaba de una
operación a otra. En el nivel medio c2 del diagnóstico:

- intento 1: falla OP-11;
- intento 2: fallan OP-10 y OP-12;
- intento 3: vuelve a fallar OP-11, y se agota la cota.

En total agotó 1 de 9 corridas en cadena y 2 de 2 aisladas, y 5 de 9 corridas
necesitaron más de un ciclo.

## Decisión

1. **Recuperar los cuerpos del candidato rechazado** (`cuerpos_previos`). Del archivo de
   cada operación escrita por el modelo se extrae con `ast` lo que sigue al docstring y a
   los imports de la plantilla. Los imports que no estaban en el esqueleto son los del
   modelo. No hace falta guardar nada nuevo en el estado ni en el artefacto.
2. **Repartir la reparación** (`repartir_reparacion`):
   - se vuelven a pedir las operaciones que el rechazo **nombra**, por su identificador
     (`OP-11`) o por su archivo (`app/services/x.py`), y las que no tienen un cuerpo
     anterior recuperable;
   - las demás se **conservan tal cual**: si el modelo las reescribe igualmente, se
     ignora;
   - si el rechazo no se puede atribuir a ninguna operación, o hay políticas Strategy en
     juego, se piden todas, como antes, pero con los cuerpos anteriores a la vista.
3. La petición de reparación lleva solo las operaciones que se piden y su versión
   anterior, con la pieza `reparacion` del prompt («corrígela en lugar de rehacerla»).
4. El evento de fin de generación registra `regenerados` y `conservados`.

## Alternativas consideradas

| Alternativa | Por qué no |
|---|---|
| Reenviar el artefacto completo como en ADR-028 | Son decenas de archivos de plantilla que el modelo no escribe; encarece cada intento sin ayudar |
| Guardar los cuerpos del modelo en el estado o en el artefacto | Duplica el código y cambia el contrato del estado; `ast` los recupera del propio candidato |
| Pedir siempre todas las operaciones, pero mostrar las anteriores | Sigue permitiendo que una operación correcta se rompa en el siguiente intento |

## Consecuencias

- Una operación que pasó el Micro-QA **no puede romperse** en un intento posterior.
- Un contrato insatisfacible (F04: un listado con salida de objeto) sigue agotando la
  cota: la reparación no puede cumplirlo. Lo resuelve C7 en el esquema del PIM.
- Los intentos de reparación piden menos tokens, porque las operaciones conservadas no
  viajan.

## Relación con los objetivos de la tesis

- **OE2 (self-healing):** la reparación pasa a ser incremental también en el código.
  Las cifras de reparación del CODE anteriores y posteriores a este ADR no son
  comparables sin indicarlo.
