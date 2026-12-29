# ADR-006 — Estrategia de salida estructurada y formato de la retroalimentación

**Estado:** Aceptado; el método por proveedor lo modifica [ADR-038](ADR-038-motor-multiproveedor.md)
**Fecha:** 20 de septiembre de 2026
**Fase:** 2

---

## Contexto

El pipeline necesita que cada agente devuelva JSON que cumpla un esquema
Pydantic. Existen dos formas de conseguirlo, con implicaciones opuestas para la
tesis:

- **Salida estructurada nativa**: el proveedor recibe el JSON Schema y garantiza
  la forma de la respuesta. Reduce los fallos, pero también reduce la ocasión de
  observar el mecanismo de autocorrección en funcionamiento.
- **Modo JSON con parseo propio**: se pide JSON por prompt y se interpreta a
  mano. Genera más fallos, pero mezcla errores sintácticos (comillas, comas) con
  incoherencias semánticas, que son de naturaleza distinta.

Existe además una tensión metodológica real: el Objetivo 2 requiere demostrar que
el bucle de autocorrección funciona, lo que exige que ocurran fallos. Pero
provocar fallos deliberadamente degradando el sistema sería un artificio. La
decisión debe resolver cómo obtener evidencia del mecanismo sin construir un
prototipo peor de lo necesario.

## Decisión

### Primero: salida estructurada nativa con validación propia encima

Se usa `llm.with_structured_output(schema, include_raw=True)` y, además, la
validación completa de Pydantic con las reglas semánticas cruzadas.

El reparto de responsabilidades es explícito:

| Responsable | Qué garantiza |
|---|---|
| Proveedor (vía JSON Schema) | Validez sintáctica: tipos, campos obligatorios, cardinalidades, patrones |
| Prototipo (vía `model_validator`) | Coherencia semántica: referencias entre secciones, unicidad, uso efectivo |

Esta separación es lo que permite atribuir cada fallo observado a una causa
determinada. Un fallo sintáctico indicaría una deficiencia del proveedor; un
fallo semántico es alucinación estructural del modelo, que es el fenómeno objeto
de estudio. Mezclarlos haría que las cifras del Objetivo 1 no distinguieran entre
ambos.

### Segundo: `include_raw=True` para conservar la salida rechazada

La invocación devuelve `{"raw", "parsed", "parsing_error"}` en lugar del objeto
validado directamente. Es más verboso, y deliberado: **la salida que el validador
rechazó es la evidencia directa de la alucinación estructural**. Descartarla
dejaría constancia de que hubo un fallo, pero no de en qué consistió, y esa
constancia es lo que se analiza en la tesis. Las salidas crudas de todos los
intentos se acumulan en `LayerResult.raw_outputs`.

### Tercero: formato de la retroalimentación de reparación

`format_validation_errors()` produce una lista de líneas con la ruta exacta del
campo y el mensaje del validador:

```
- Campo 'historias_usuario.2.criterios_aceptacion': List should have at least 1 item
- Campo '(raiz)': Value error, Estas historias referencian actores inexistentes: [...]
```

Tres decisiones concretas, cada una con su razón:

1. **Ruta completa del campo** (`historias_usuario.2.actor`, no solo
   `historias_usuario`). El modelo debe poder ubicar el elemento exacto; sin el
   índice tendría que adivinar cuál de las historias corregir.
2. **Se conserva el mensaje del validador sin reescribirlo.** Los mensajes de los
   validadores cruzados ya incluyen el elemento culpable, el valor incorrecto y
   las alternativas válidas (véase [ADR-005](ADR-005-esquema-cim.md)), de modo que
   reformularlos solo podría perder información.
3. **Se acotan a 12 errores** con un resumen del resto. Una lista de decenas de
   fallos diluye la atención del modelo y encarece el reintento sin mejorar la
   reparación.

### Cuarto: solo se reinyecta el error vigente, con la petición original completa

`build_repair_prompt()` reenvía la petición original seguida de los errores del
último intento. Dos aspectos:

- **Se reenvía la petición completa** porque el modelo no conserva memoria entre
  invocaciones: un mensaje que solo contuviera los errores no tendría los
  requisitos sobre los que corregir.
- **Solo el error vigente**, no el historial. Acumular fallos ya resueltos
  inflaría el contexto con información obsoleta, degradando la atención sobre el
  problema actual y encareciendo cada reintento. El historial completo sí se
  conserva, pero en `LayerResult.errors` para la medición, no en el prompt.

### Quinto: la reparación vive en `agents/base.py`, no en el agente

`invoke_with_repair()` es una función transversal que recibe esquema, prompts y
capa. La Fase 2 la ejercita sobre el CIM y el grafo la invocará desde cada nodo en
la Fase 3. Un único mecanismo de reintento evita que, al llegar el grafo, existan
dos ciclos anidados y las métricas de intentos resulten ambiguas.

### Sexto: agotar la cota no es una excepción

Al agotarse los intentos, `invoke_with_repair()` devuelve un `LayerResult` con
`artifact=None` y los errores acumulados, en lugar de lanzar una excepción. El
fundamento es conceptual: el sistema funcionó como se diseñó —detectó la
incoherencia y agotó las reparaciones previstas—, de modo que el resultado es un
dato observable sobre el motor evaluado y no un fallo del prototipo. Esto es
coherente con el estado `RunStatus.EXHAUSTED`, distinto de `FAILED`, decidido en
[ADR-004](ADR-004-contrato-de-estado.md).

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Modo JSON con parseo manual** | Genera más fallos y ejercitaría más el bucle, pero mezcla errores sintácticos con semánticos, que tienen causas distintas y no deberían contarse juntos. Además desperdicia una capacidad que el proveedor ya ofrece, produciendo un prototipo peor que el estado del arte. |
| **Ambos métodos configurables por variable de entorno** | Convertiría la decisión en un resultado medido, que es atractivo. Se descartó por alcance: duplica el camino de código a mantener y probar en todas las capas. Reconsiderable en la Fase 8, donde la medición es el objetivo. |
| **`with_structured_output()` sin `include_raw`** | Más simple, pero pierde la salida rechazada, que es la evidencia del fenómeno estudiado. |
| **Debilitar el prompt de producción** para que fallen más las validaciones | Produciría evidencia del bucle al costo de un prototipo deliberadamente peor. El bucle se mide con el prompt real: éxito al primer intento frente a éxito final. |
| **Reparación implementada dentro de cada agente** | Al llegar el grafo habría dos mecanismos de reintento anidados y el conteo de intentos sería ambiguo. |
| **Excepción al agotar la cota** | Obligaría a envolver cada invocación en manejo de excepciones y, sobre todo, trataría como error del sistema lo que es un resultado del experimento. |

## Consecuencias

**Favorables.**
- Cada fallo observado es atribuible a una causa determinada, sintáctica o
  semántica.
- Las salidas rechazadas quedan disponibles como evidencia primaria.
- Un único mecanismo de reparación para todas las capas, reutilizable por el grafo
  sin modificación.
- La normalización del consumo de tokens (`extract_token_usage`) permite comparar
  motores que reportan el uso en formatos distintos.

**Adversas y su mitigación.**
- *Dependencia de que el proveedor implemente salida estructurada.* No todos lo
  hacen con igual fidelidad. Deja de ser un riesgo y pasa a ser objeto de medición
  en el Objetivo 3.
- *Con el prompt completo, un buen modelo puede acertar al primer intento* y el bucle
  ejercitarse poco. El Objetivo 2 lo mide tal cual, sin forzar fallos; el
  comportamiento del bucle en sí se verifica de forma determinista con un motor
  simulado.
- *Se descubrió que el modo de razonamiento de DeepSeek es incompatible con la
  salida estructurada nativa* —rechaza el `tool_choice` forzado— y además ignora
  `temperature`, anulando el determinismo. Se desactiva en la factory; el hecho
  queda documentado porque condiciona qué configuraciones son comparables en la
  Fase 8.
- *Un `max_errors` de 12 es un valor elegido sin evidencia.* No se midió si un
  límite distinto mejora la tasa de reparación. Es un parámetro candidato a
  estudiarse si la Fase 8 revela que las reparaciones fallan por saturación.

## Relación con los objetivos de la tesis

- **Objetivo 1** (consistencia iterativa): `LayerResult` acumula intentos, tokens
  y errores por capa, que son las cifras a minimizar.
- **Objetivo 2** (autocorrección): `invoke_with_repair` es la implementación del
  mecanismo; el éxito al primer intento frente al éxito final, su medida.
- **Objetivo 3** (comparativa de motores): la normalización del consumo y el
  parámetro `llm` inyectable permiten intercambiar motores sin tocar los agentes.
- **Objetivo 4** (contraste con la línea base): la línea base usará la misma
  infraestructura de invocación pero sin descomposición por capas, de modo que la
  diferencia medida sea atribuible a la arquitectura MDA y no al instrumento.
