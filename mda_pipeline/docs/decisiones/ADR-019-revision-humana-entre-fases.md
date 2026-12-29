# ADR-019 — Revisión humana entre fases con `interrupt` de LangGraph

**Estado:** Aceptado
**Fecha:** 29 de septiembre de 2026
**Fase:** Reunión 01, F1

---

## Contexto

Hasta ahora el pipeline era autónomo de principio a fin. «Aprobado» significaba que el
Micro-QA automático no encontró defectos. En la reunión 01 los tutores establecieron
como obligatorio que un humano pueda revisar, corregir y aprobar el artefacto de cada
fase antes de que alimente a la siguiente. La razón es que el Micro-QA solo verifica
**coherencia**, no **significado**: un CIM puede ser coherente y aun así haber
entendido mal el negocio. Esa ambigüedad se hereda en todas las capas siguientes, y
el pipeline es unidireccional (ADR-008), así que no hay forma de corregirla después.

Hay dos restricciones que no se pueden perder:

1. Los experimentos (arnés, OE1–OE3) deben seguir siendo automáticos y comparables.
   Un revisor humano en el bucle los haría irreproducibles.
2. La revisión no puede romper la unidireccionalidad. Un humano que corrige el PIM
   corrige el PIM y no el CIM.

## Decisión

**Primero: la revisión es un nodo del grafo, no un paso de la API.**
- Tras la aprobación del Micro-QA de las capas CIM, PIM, PSM y CODE se inserta un
  nodo `<capa>_revision` que llama a `langgraph.types.interrupt`.
- El grafo se suspende y su estado queda en el checkpointer de Atlas
  (`thread_id = run_id`). Se reanuda con
  `Command(resume={decision, artefacto?, comentario?})`.
- DOCKER no se revisa: es un informe terminal (ADR-012), no un artefacto que alimente
  a otra capa.

**Segundo: tres decisiones posibles.**

| Decisión | Efecto |
|---|---|
| `aprobar` | El artefacto pasa tal cual a la capa siguiente. |
| `editar` | El artefacto editado se **revalida con el mismo Micro-QA determinista** (Pydantic + validadores cruzados, sin LLM) y con el mismo contexto de la capa. Si no es válido, no se acepta: la API responde con los errores y el nodo vuelve a esperar. Si es válido, reemplaza al generado. |
| `regenerar` | El comentario del revisor vuelve al agente de la capa como retroalimentación, junto con el artefacto rechazado. El nuevo candidato pasa otra vez por el Micro-QA y luego otra vez por la revisión. |

Un humano nunca puede introducir un artefacto que el Micro-QA rechazaría. La
revisión amplía el control sin rebajar la garantía de coherencia.

**Tercero: la regeneración no consume la cota de autocorrección.**
- `max_self_healing_attempts` mide la capacidad del motor para reparar sus propios
  errores. Si se consumiera con peticiones humanas, un comentario del revisor podría
  llevar a abortar.
- El estado guarda `intentos_base[capa]`, que son los intentos consumidos al momento
  de regenerar. El router compara solo los intentos posteriores a ese punto.
- `attempts` sigue acumulando el total, que es la métrica de costo.

**Cuarto: el modo es un parámetro de la ejecución.**
- `revision_humana=False`, el valor por defecto de `run_pipeline` y del arnés,
  construye exactamente el grafo anterior, sin nodos de revisión. Así los
  experimentos y la topología ya documentada no cambian.
- La interfaz lanza por defecto en modo humano. El modo queda en
  `metadata.modo_revision`.
- El modo humano exige un checkpointer: sin él el grafo no podría reanudarse, y
  `run_pipeline` lo rechaza antes de empezar.

**Quinto: la revisión es trazable.**
- Cada resolución se guarda en `runs.revisiones` con la capa, la decisión, el
  comentario, la lista de cambios (rutas agregadas, eliminadas y modificadas) y la
  duración.
- El primer artefacto generado de una capa editada se conserva en
  `artefactos_originales.<capa>`.
- La bitacora registra `revision_solicitada` y `revision_resuelta`.
- La latencia humana no entra en `timings`, que mide solo al motor.

**Sexto: una ejecución en espera no ocupa un hilo.**
- Al llegar al `interrupt`, el hilo termina y la ejecución queda en estado
  `esperando_revision`, con `revision_pendiente` en su documento.
- Reanudar lanza un hilo nuevo y está sujeto a la misma cota de concurrencia.
- Una ejecución en espera se puede cancelar.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Una ejecución por capa, encadenadas desde la API** | Duplica el estado fuera del grafo, pierde la topología como evidencia (ADR-007) y obliga a reimplementar la autocorrección en la API. |
| **`interrupt_before` en el agente siguiente** | Pausa, pero no ofrece un punto natural para devolver la decisión ni para revalidar una edición. El nodo explícito sí, y además aparece en el diagrama. |
| **Hilo bloqueado esperando al humano** | Una revisión puede tardar horas. Un hilo bloqueado ocuparía la cota de concurrencia y se perdería al reiniciar el servidor. |
| **Aceptar la edición humana sin revalidar** | Permitiría introducir incoherencias que el sistema garantiza que no existen, y la trazabilidad del ADR-008 dejaría de ser verificable. |
| **Contar la regeneración como intento de reparación** | Mezclaría dos fenómenos distintos en la métrica del OE2 y podría abortar una ejecución por pedir un cambio. |

## Consecuencias

**Favorables.**
- El significado del negocio queda bajo control humano en la fase donde más importa,
  el CIM, sin perder la garantía de coherencia.
- Los experimentos no cambian: el modo automático es el grafo anterior.
- Las ediciones humanas son un dato medible (cuántas, en qué capa, de qué tipo), y
  sirven para el estudio con revisión humana de la evaluación final.

**Adversas y su mitigación.**
- *La regeneración reutiliza la pieza `reparacion` de los prompts*, cuyo texto habla
  de «no superó la validación». La retroalimentación se marca con
  `[REVISION_HUMANA]` y explica que la pide el revisor. Una pieza propia se añadirá
  en una versión posterior de los paquetes (ADR-018), sin cambiar el mecanismo.
- *La reanudación reconstruye el grafo con los mismos paquetes de prompts.* El
  gestor los conserva en memoria; si el servidor se reinicia, se resuelven de nuevo
  por la versión registrada en la metadata. Un borrador que cambió entre medias es
  el único caso inexacto, y queda registrado.
