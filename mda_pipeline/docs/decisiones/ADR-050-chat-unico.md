# ADR-050 — Un solo chat para todo el pipeline

**Estado:** Aceptado (backend implementado el 19 de octubre de 2026, fase M6f; la interfaz, el 20‑oct)
**Fecha:** 19 de octubre de 2026
**Origen:** decisión del autor del 18‑oct. Pidió un solo chat conversacional que acompañe la construcción de la
aplicación siguiendo MDA, sin «Añadir una nota» ni pestaña JSON aparte. Amplía el chat de refinamiento de REQUISITOS y
CIM (C4) y respeta la regla permanente MDA + LLM.

---

## Contexto

El chat existía solo en REQUISITOS y CIM, con un hilo por capa. En las demás capas, el usuario editaba el JSON o
dejaba una nota, y nada le contaba qué había cambiado. Abrir el chat a todas las capas tenía un riesgo: que el LLM
reescribiera modelos que deben derivarse sin él (el PSM, ADR‑029) o que no debe tocar (el código).

## Decisión

1. **Chat en todas las capas que se revisan**, con permisos por capa. La guía de cada capa va al prompt (`guia`):
   | Capa | Qué puede hacer el chat |
   |---|---|
   | REQUISITOS, CIM | proponer el artefacto completo revisado |
   | PIM | renombrar con `refactorizaciones`, que el motor aplica sin LLM (ADR‑049); otros cambios, el PIM completo |
   | PSM | solo **marcas** (tipo, longitud, al borrar, tácticas retiradas); el PSM se vuelve a derivar del PIM |
   | ARQ, PATRONES, CODE | explicar; proponer regenerar con una instrucción |
2. **Las acciones se confirman.** «Apruébalo» o «rehazlo con…» se convierten en `accion` (`aprobar` / `regenerar`, con su
   comentario). El chat nunca aplica nada: la interfaz muestra una tarjeta de confirmación y el usuario decide con la
   misma revisión de siempre (ADR‑019).
3. **Toda propuesta pasa por el mismo Micro‑QA** de su capa. Si el PIM vigente ya no pasa las reglas actuales (viene de
   una corrida anterior a ellas), el chat lo dice y no le pide al modelo que lo repare: lo reescribiría entero.
4. **Narración sin LLM** (`services/narracion.py`). Cada propuesta lleva `cambios` en palabras, que salen del diff, de
   las refactorizaciones o de las marcas. Cada decisión de revisión queda en el hilo como mensaje del sistema. Si fue
   una edición manual, el mensaje lleva lo que cambió.
5. **Un hilo por ejecución** (`GET /runs/{id}/chat`): los mensajes de todas las capas en orden, con su capa, y la capa
   en revisión, que es donde actúa el mensaje siguiente.
6. **El chat ve una proyección de los artefactos grandes.** Del PSM, tablas, columnas, claves, rutas, tácticas y marcas,
   sin `modelo_logico`. Del código, archivos y origen de cada cuerpo, sin el contenido.
7. Prompt EDITOR **v4** publicado en Atlas sobre la v3, conservando la inspección de requisitos. El respaldo está en
   `prompts/respaldo.json`.

## Consecuencias

- Prueba con un modelo real (deepseek‑flash) sobre el PIM congelado de `facturacion_tienda`:
  - «que la identificación del cliente se llame cedula» → `renombrar_atributo` al primer intento, con atributo,
    identificador natural e invariante propagados (10,5 k tokens);
  - «apruébalo» → acción `aprobar` sin cambios.
- El EDITOR no forma parte del OE3: sus cambios no tocan la medición.
- **Límite:** el chat no edita ARQ ni PATRONES en el lugar. Para cambiarlos se regenera la capa con la instrucción
  del usuario.
