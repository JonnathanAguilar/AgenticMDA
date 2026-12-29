# ADR-035 — Chat de refinamiento en REQUISITOS y CIM, y ejecución desde un CIM aprobado

**Estado:** Aceptado (implementado el 11 de octubre de 2026, fase C4)
**Fecha:** 11 de octubre de 2026
**Origen:** reunión 02 con los tutores («bucles iterativos de refinamiento con chat en requisitos y negocio»).
Plan de corrección, fase C4; fallas F05 (parcial) y F14 del
diagnóstico.
**Amplía:** ADR-019 (revisión humana) y ADR-018 (prompts versionados en Atlas).

---

## Contexto

La revisión humana (ADR-019) ofrecía tres decisiones: aprobar, editar el JSON o pedir que el
agente regenere la capa con una instrucción. Para el dueño de un negocio, editar el JSON no es
realista y regenerar rehace la capa entera. Los tutores pidieron un bucle conversacional en
las capas del negocio.

Los experimentos tienen otro problema: el CIM varía de una corrida a otra (F14). Así, una
diferencia en el código puede venir del CIM y no de las capas que se evalúan. Hace falta
poder fijar un CIM aprobado y repetir solo lo que sigue.

## Decisión

1. **Agente editor** (`agents/editor_agent.py`). Mientras REQUISITOS o el CIM esperan la
   revisión, el usuario conversa sobre el artefacto pendiente. En cada turno el agente
   devuelve `{respuesta, artefacto|null, preguntas[]}`:
   - si el mensaje pide un cambio, `artefacto` es la capa completa revisada;
   - si el mensaje responde una de las `preguntas` de la lista de requisitos, el agente escribe
     la respuesta en esa pregunta (F05 parcial).
2. **Mismo Micro-QA.** La propuesta pasa por `validar_artefacto` de la capa. Si falla, el agente
   la corrige con el error (dos intentos). Si aun así falla, la respuesta explica qué no pasa.
3. **Nada se aplica solo.** «Aplicar» carga la propuesta en el borrador del revisor. Desde ahí se
   ve en la vista de negocio y en «Cambios», y se aprueba con la decisión `editar`, que la API
   vuelve a validar. El grafo, la revisión y la persistencia no cambian.
   En REQUISITOS y CIM el chat **reemplaza** a «Pedir cambios»: regenerar la capa entera con una
   instrucción duplicaba la misma petición por otra vía (decisión del usuario, 11‑oct). En las capas
   sin chat (PIM, ARQ, PATRONES, CODE), «Pedir cambios» se mantiene. La API conserva `regenerar` para
   todas las capas.
4. **Prompts en Atlas.** El editor tiene su paquete `EDITOR` versionado como los demás. Por eso
   `LayerName` gana el miembro `EDITOR`, pero queda fuera de `ordered()`: el grafo no lo conoce.
   El hilo se guarda en `runs.conversaciones.<capa>` y sus tokens se suman a la ejecución bajo
   `EDITOR`.
5. **Ejecución desde un CIM aprobado** (`POST /runs/{id}/desde-cim`). El registro de capas acepta
   `desde=PIM`. La ejecución nueva copia REQUISITOS y el CIM de la de origen, no los vuelve a
   generar, y guarda en la metadata `cim_aprobado: {run_id, huella_cim}`. La huella es el
   SHA-256 del JSON canónico. Al reanudar tras una revisión, el grafo se reconstruye con la
   misma capa de inicio.

## Alternativas consideradas

| Alternativa | Por qué no |
|---|---|
| Que el chat reanude el grafo con cada mensaje | Mezcla conversación y ejecución; cada mensaje dispararía las capas siguientes |
| Aplicar la propuesta automáticamente | El usuario perdería la última palabra que ADR-019 le garantiza |
| Prompt del editor en el código | Rompe ADR-018: no se podría versionar ni comparar |
| Fijar el CIM con una semilla del modelo | DeepSeek no garantiza determinismo; copiar el artefacto sí |

## Consecuencias

- El usuario puede refinar REQUISITOS y CIM con lenguaje natural. Lo que aprueba sigue
  validado por el mismo Micro-QA.
- Los experimentos pueden partir todos de un mismo CIM y aislar la variabilidad del PIM y del
  CODE (OE2, OE3).
- Toda ejecución registra también la versión del paquete EDITOR, aunque no use el chat.
