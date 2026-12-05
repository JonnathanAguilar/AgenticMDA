# ADR-007 — El bucle de autocorrección como arista cíclica del grafo

**Estado:** Aceptado
**Fecha:** 21 de septiembre de 2026
**Fase:** 3
**Supersede:** la quinta decisión de [ADR-006](ADR-006-estrategia-salida-estructurada.md)

---

## Contexto

Tras la Fase 2 el mecanismo de autocorrección funcionaba: `invoke_with_repair()`
reintentaba hasta la cota reinyectando el error del validador, y estaba verificado
con pruebas deterministas y con ejecuciones reales. Desde el punto de vista
funcional no había nada que corregir.

El problema era de otra naturaleza. Ese bucle era un `for` dentro de una función:
**invisible desde fuera**. No aparecía en ninguna estructura inspeccionable, de
modo que el mecanismo central de la tesis solo podía describirse leyendo el código
o dibujando a mano un diagrama que nada garantizaba que correspondiera a la
implementación.

Esto importa por dos razones concretas. Primero, el README declara una topología
de control ([Agente] → [Esquema] → [Micro-QA] → [Router]) que era una ilustración
sin contraparte en el código. Segundo, el Objetivo 2 exige demostrar el mecanismo
de autocorrección, y demostrar una estructura declarada es cualitativamente
distinto de demostrar el comportamiento de una función.

## Decisión

### Primero: el bucle es una arista del grafo

El reintento se expresa como entrada del mapa de aristas condicionales:

```python
grafo.add_conditional_edges(
    spec.qa_node,
    route_after_qa,
    {
        AVANZAR: destino_avance,
        REPARAR: spec.agent_node,   # <-- el bucle de autocorreccion
        ABORTAR: NODO_ABORTAR,
    },
)
```

La consecuencia práctica es que el grafo puede exportar su propia topología, de
modo que **el diagrama de la tesis se genera del código compilado**
(`scripts/export_graph.py`). Si una arista desaparece de la implementación,
desaparece del diagrama: no pueden divergir.

### Segundo: el Micro-QA es un nodo propio

Generar y validar son nodos separados: `<capa>_agente` y `<capa>_qa`. El primero
produce un candidato y **no decide su validez**; el segundo aplica el contrato
Pydantic y fija `is_valid` y la retroalimentación.

La separación es condición técnica de lo anterior: una arista de reparación va
*desde* el punto donde se detecta el fallo *hasta* el punto donde se regenera, así
que ambos deben ser nodos distintos. Pero también tiene valor por sí misma: hace
del Micro-QA un elemento visible de la arquitectura, coherente con que sea el
instrumento de medición del Objetivo 1, y no un paso implícito dentro de la
generación.

### Tercero: un solo primitivo, dos orquestadores

`agents/base.py` se reorganizó en:

| Pieza | Responsabilidad |
|---|---|
| `invoke_once()` | Una invocación. Devuelve candidato sin validar |
| `validate_candidate()` | El Micro-QA. Función pura `(artefacto, feedback)` |
| `invoke_with_repair()` | Bucle secuencial delgado sobre las dos anteriores |

El grafo orquesta las dos primitivas como nodos; `invoke_with_repair()` las
orquesta como bucle. **Esto es lo que supersede la quinta decisión del ADR-006**,
que situaba el bucle dentro de `invoke_with_repair` precisamente para evitar dos
mecanismos de reintento anidados. El objetivo de aquella decisión se conserva —y
se cumple mejor—: al compartir el primitivo no hay dos mecanismos, sino dos
orquestaciones de las mismas piezas, y el conteo de intentos es inequívoco sea cual
sea la vía.

`invoke_with_repair()` se conserva porque la línea base de la Fase 9 debe ejecutar
una capa sin grafo, y porque permite probar una capa de forma aislada.

### Cuarto: el candidato se extrae de la salida cruda, no de `parsed`

`invoke_once()` obtiene el candidato de `raw.tool_calls[0]["args"]` y no del objeto
`parsed` que devuelve el proveedor.

El fundamento es que usar `parsed` implicaría que el Micro-QA **solo vería
artefactos que ya pasaron la validación del proveedor**, es decir, nunca vería uno
inválido, que es exactamente lo que debe detectar. Un detalle adicional lo hace
obligatorio: con salida estructurada por *tool calling*, `content` viene vacío y el
JSON viaja en los argumentos de la llamada a herramienta.

Esto obligó a corregir el doble de prueba de la Fase 2, que devolvía el JSON en
`content` como `repr` de Python. Esa infidelidad habría ocultado el camino de
extracción real.

### Quinto: el checkpointer y `state_repository` son complementarios

Ambos escriben en Atlas, con propósitos que no deben confundirse:

| | Guarda | Para qué | Formato |
|---|---|---|---|
| **Checkpointer** | Estado mecánico del grafo: nodo actual, valores de cada canal | Reanudar una ejecución, inspeccionar el estado intermedio | Lo define LangGraph |
| **`state_repository`** | Artefactos, métricas, bitácora | Auditar y medir; fuente de las cifras de la tesis | Propio, pensado para consultarse |

La distinción es importante para el método: analizar los experimentos sobre las
colecciones del checkpointer significaría analizar una estructura interna de la
librería, sujeta a cambios entre versiones y no diseñada para agregarse. El
`thread_id` del checkpointer es el `run_id`, de modo que ambas vistas se
correlacionen sin tabla intermedia.

### Sexto: los eventos se persisten en el momento, no al final

Cada nodo escribe su evento en cuanto ocurre. Dos razones: el streaming de la
Fase 7 consume esa bitácora mientras el grafo corre, y una ejecución interrumpida
debe dejar rastro de los intentos ya realizados.

Un fallo de persistencia se registra como advertencia y **no aborta el pipeline**:
perder un registro de auditoría es menos grave que perder una ejecución que puede
haber consumido minutos de inferencia.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Conservar el bucle dentro del nodo** | Menos nodos y menos escrituras de estado. Se descartó porque deja el mecanismo central de la tesis sin representación estructural: el diagrama del README seguiría siendo una ilustración sin contraparte verificable. |
| **Validar dentro del nodo del agente** y rutear sobre el resultado | Permitiría la arista cíclica con la mitad de nodos, pero el Micro-QA dejaría de ser un elemento visible de la topología, y el diagrama no correspondería al del README. |
| **Nodos específicos de CIM** en lugar de fábrica genérica | Más directo de leer, pero la Fase 4 implicaría triplicar código casi idéntico, con riesgo de que las tres capas divergieran en cómo actualizan estado y métricas. |
| **Nodo de persistencia dedicado** | Haría visible la persistencia en la topología, pero añade un nodo por capa que no toma decisiones, alargando el diagrama sin aportar al razonamiento. |
| **Sin checkpointer / `MemorySaver`** | Evitaría arrastrar `langchain-mongodb` con SQLAlchemy, numpy y lark, que el proyecto no usa. Se descartó para disponer de reanudación e inspección del estado intermedio, aceptando esas dependencias como costo. |
| **Checkpointer propio sobre `pymongo`** | Evitaría la migración y las dependencias sobrantes, pero añade infraestructura que hay que mantener y probar, y que no aporta al argumento de la tesis. |
| **Eliminar `invoke_with_repair()`** | Dejaría una sola vía de ejecución, más simple. Se descartó porque la línea base del Objetivo 4 debe ejecutar una capa sin grafo: si usara el grafo, la comparación mediría dos configuraciones del mismo sistema en lugar de dos arquitecturas. |

## Consecuencias

**Favorables.**
- El mecanismo de autocorrección es una estructura declarada, inspeccionable y
  exportable; el diagrama se genera del código y no puede divergir de él.
- Las pruebas pueden verificar la **secuencia de nodos recorrida**, no solo el
  resultado final: es evidencia directa de que la reparación ocurre por la arista.
- Un solo punto de contacto con el modelo (`invoke_once`), de modo que las métricas
  de consumo se miden igual con grafo y sin él.
- Añadir capas en la Fase 4 no requiere escribir código de grafo.
- El estado del grafo queda persistido, habilitando reanudación e inspección.

**Adversas y su mitigación.**
- *Más nodos y más escrituras de estado* que con el bucle interno. Es el costo de
  la visibilidad estructural, y se considera justificado por ser el mecanismo
  central del trabajo.
- *El encadenamiento entre capas está escrito pero sin ejercitar*: con una sola
  capa registrada, la rama `avanzar` siempre va a `finalizar`. Se verifica
  realmente en la Fase 4.
- *Los fallos de transporte consumen cuota de reparación.* Un error de red gasta un
  intento igual que una incoherencia del modelo. Las métricas distinguen ambos
  casos en `validation_errors`, pero la cota no; con red inestable podría agotarse
  sin que el modelo haya fallado. Pendiente de reconsiderar si se observa en la
  práctica.
- *Dependencias sobrantes* por el checkpointer, ya señaladas.
- *El `recursion_limit` es una segunda cota*, distinta de
  `max_self_healing_attempts`. Podría confundirse con ella; se documenta que
  protege de un ciclo imprevisto en la topología y no de un modelo que no converge.

## Relación con los objetivos de la tesis

- **Objetivo 2** (autocorrección): esta decisión es la que permite presentar el
  mecanismo como arquitectura y no como detalle de implementación. El diagrama
  generado es evidencia directa.
- **Objetivo 1** (consistencia iterativa): el nodo Micro-QA aísla el punto exacto
  donde se mide la incoherencia, y las métricas se acumulan por capa a través del
  ciclo.
- **Objetivo 3** (comparativa de motores): `build_pipeline(llm=...)` inyecta el
  motor en todos los nodos generadores, de modo que la comparación no requiere
  tocar el grafo.
- **Objetivo 4** (contraste con la línea base): conservar `invoke_with_repair()`
  permite que la línea base ejecute sin grafo compartiendo el primitivo, de modo
  que la diferencia medida sea atribuible a la arquitectura y no al instrumento.
