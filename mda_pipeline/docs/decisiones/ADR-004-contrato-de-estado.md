# ADR-004 — Diseño del contrato de estado global del pipeline

**Estado:** Aceptado
**Fecha:** 20 de septiembre de 2026
**Fase:** 1

---

## Contexto

En un grafo de estado, el estado compartido es el **único** canal de
comunicación entre nodos: los agentes no se invocan entre sí, sino que leen y
escriben sobre una estructura común. Esto convierte su diseño en una decisión
arquitectónica de primer orden, porque determina qué puede observar cada nodo
y qué información sobrevive a un ciclo de reparación.

El estado debe satisfacer simultáneamente cuatro necesidades que compiten entre
sí:

1. **Transportar los artefactos** de cada capa hacia la siguiente.
2. **Sostener el bucle de autocorrección**: qué falló, cuántas veces se ha
   intentado, qué retroalimentación se reinyecta.
3. **Acumular métricas** sin perderlas al sobrescribirse entre pasos.
4. **Ser serializable** para persistirse en MongoDB y transmitirse por SSE sin
   conversiones intermedias.

La tensión principal está entre (2) y (3): la retroalimentación de reparación
debe **reemplazarse** en cada intento —solo interesa el error vigente—,
mientras que el historial de errores debe **acumularse**, porque es la métrica
de consistencia iterativa.

## Decisión

Se define `MDAPipelineState` en `schemas/state.py` como `TypedDict` con
`total=False`, organizado en cuatro bloques.

### 1. Artefactos como diccionarios, no como objetos Pydantic

Los campos `cim`, `pim` y `psm` almacenan `dict[str, Any]` ya validado, no
instancias de modelos Pydantic.

**Fundamento.** El objeto Pydantic es un *instrumento de validación en la
frontera del agente*, no un formato de transporte. Una vez que el artefacto
aprueba el Micro-QA, se serializa. De este modo el estado es JSON puro en todo
momento y puede persistirse en MongoDB y emitirse por SSE sin conversiones,
que es donde se introducen las discrepancias entre lo que el sistema procesó y
lo que registró. Cada capa conserva su esquema Pydantic como validador; lo que
no hace es propagarlo aguas abajo.

### 2. Reductores solo donde la acumulación es la semántica correcta

```python
validation_errors: Annotated[list[str], operator.add]
events:            Annotated[list[dict[str, Any]], operator.add]
```

Estos dos campos acumulan; el resto se sobrescribe con el último valor emitido.
La distinción es deliberada y refleja la diferencia entre historial y estado
vigente:

| Campo | Comportamiento | Razón |
|---|---|---|
| `validation_errors` | Acumula | Es la medida cruda de consistencia iterativa: cuántos fallos de esquema produjo el modelo en total |
| `events` | Acumula | Es la bitácora; perder eventos intermedios eliminaría la evidencia del bucle |
| `feedback` | Sobrescribe | Solo el error vigente debe reinyectarse; acumular inflaría el contexto con errores ya corregidos y degradaría la reparación |
| `attempts` | Sobrescribe (mapa completo) | Se explica en el punto 3 |

### 3. `attempts` como mapa por capa, actualizado por copia

```python
attempts: dict[str, int]   # {"CIM": 1, "PIM": 3}
```

Un contador único sería insuficiente, porque la cota de reintentos debe
aplicarse **por capa**: si el CIM consumió dos intentos, el PIM debe disponer
de su cuota completa. El router compara `attempts[capa]` con
`MAX_SELF_HEALING_ATTEMPTS` para decidir entre reparar y abortar.

Como el campo no lleva reductor, la función auxiliar `bump_attempt()` devuelve
un **mapa nuevo** en lugar de mutar el existente. El nodo emite ese mapa
completo como parte de su actualización. Mutar el diccionario del estado
recibido produciría un efecto secundario invisible para el mecanismo de fusión
de LangGraph, un fallo difícil de diagnosticar precisamente porque
aparentemente funciona. Existe una prueba específica que verifica que
`bump_attempt` no altera el estado original.

### 4. Enumeraciones con la secuencia del pipeline incorporada

`LayerName` declara las capas y expone `ordered()` y `next_layer()`. El orden
del pipeline queda así definido en un solo lugar, consultable por el router en
lugar de replicado en condicionales. `RunStatus` y `EventType` normalizan el
vocabulario compartido con la base de datos y con el frontend, de modo que
añadir un tipo de evento no requiera coordinar cadenas literales entre
componentes.

`RunStatus` incluye el valor **`exhausted`**, distinto de `failed`. La
distinción es metodológicamente relevante: agotar los reintentos no es un error
del sistema —que funcionó como se diseñó— sino un resultado observable acerca
del motor evaluado, y se contabiliza como tal.

### 5. Funciones auxiliares en lugar de construcción manual

`initial_state()`, `make_event()`, `bump_attempt()` y `attempts_for()`
centralizan la manipulación del estado. Ningún nodo construye un estado o un
evento a mano, lo que garantiza que todo evento tenga la misma forma y sea
comparable entre ejecuciones.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **`BaseModel` de Pydantic como estado** | LangGraph lo soporta, pero la validación se ejecutaría en cada actualización parcial de cada nodo, incluidas las que dejan el estado transitoriamente incompleto. El estado es un canal de transporte; la validación corresponde a la frontera del agente. |
| **Objetos Pydantic para los artefactos dentro del estado** | Exigiría serializar y deserializar en cada escritura a MongoDB y en cada evento SSE, multiplicando los puntos donde el artefacto puede divergir de su forma original. |
| **Contador único de intentos** | No permite aplicar la cota por capa: una capa problemática agotaría la cuota de las siguientes. |
| **Acumular también `feedback`** | El contexto crecería con errores ya resueltos, degradando la capacidad del modelo para atender el fallo vigente y encareciendo cada reintento. |
| **Un estado distinto por capa** | Cada capa necesita leer los artefactos de las anteriores (el PSM requiere el PIM, y el agente de código requiere el PSM). Fragmentar el estado obligaría a copiar datos entre estructuras, reintroduciendo el riesgo de divergencia que el pipeline busca eliminar. |

## Consecuencias

**Favorables.**
- El estado es serializable en todo momento: persistir o transmitir no requiere
  transformación alguna.
- El bucle de autocorrección dispone exactamente de la información que
  necesita: el error vigente para reparar, el conteo por capa para decidir, y
  el historial completo para medir.
- Las métricas se acumulan por construcción, no por instrumentación añadida:
  no es posible ejecutar el pipeline sin generar los datos de evaluación.
- El orden de las capas está declarado una sola vez.

**Adversas y su mitigación.**
- *`TypedDict` no valida en tiempo de ejecución*: un nodo podría escribir un
  campo inexistente sin error inmediato. Se mitiga con verificación estática de
  tipos y con las funciones auxiliares como única vía de manipulación.
- *`dict[str, Any]` para los artefactos renuncia al tipado preciso aguas
  abajo*: un agente que consume el PIM no obtiene autocompletado de sus
  campos. Contrapartida aceptada a cambio de la serializabilidad; la garantía
  de forma la aporta el esquema Pydantic que validó el artefacto al entrar.
- *Los campos con reductor crecen sin cota* durante ejecuciones con muchos
  reintentos. Acotado en la práctica por `MAX_SELF_HEALING_ATTEMPTS`.

## Relación con los objetivos de la tesis

- **Objetivo 1** (contratos estrictos): el estado es el contrato de más alto
  nivel, del que dependen todos los esquemas por capa.
- **Objetivo 2** (autocorrección): `attempts`, `feedback` e `is_valid` son la
  base sobre la que el router de la Fase 3 implementará el bucle.
- **Objetivo 3** (comparativa de motores): `token_usage` y `timings` acumulan
  por capa, permitiendo atribuir el costo al motor y a la capa específica.
- **Objetivo 4** (contraste con la línea base): la línea base escribirá en el
  mismo contrato, de modo que ambas estrategias se midan con el mismo
  instrumento.
