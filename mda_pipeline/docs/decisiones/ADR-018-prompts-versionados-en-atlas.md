# ADR-018 — Los prompts como paquetes versionados en Atlas

**Estado:** Aceptado; la semilla del repositorio la reemplaza el ADR-026
**Fecha:** 26 de septiembre de 2026
**Fase:** Gestión de contexto, fase A

---

## Contexto

Hasta ahora los prompts eran constantes de cada agente (`SYSTEM_PROMPT`,
`USER_PROMPT_TEMPLATE`), más el texto de reparación y los diagnósticos de salida vacía, repartidos en `agents/base.py`. Se justificaba así:
son objeto de estudio y debían quedar versionados junto al código, citables tal como
se ejecutaron.

El tutor pidió separarlos del código, con versionamiento, para poder editarlos sin
tocarlo. Es el primer paso de la gestión de contexto por niveles. Las fases
siguientes cambiarán lo que recibe cada agente y necesitan poder hacerlo, y medirlo,
sin redeplegar el código.

El requisito que no se puede perder es la trazabilidad. Cada ejecución y cada ensayo
de los experimentos deben poder atribuirse a un texto de prompt exacto, igual que ya
ocurre con la entrada del corpus (ADR-015).

## Decisión

**Primero: la unidad versionada es el paquete de un agente.**
- Un paquete agrupa las siete piezas de un agente: rol, petición, reparación y
  cuatro diagnósticos.
- Una ejecución registra «PIM v3» y no una combinación de versiones de piezas. Así
  nunca corre una mezcla de piezas que no se probaron juntas.
- La reparación y los diagnósticos se copian en cada paquete en lugar de
  compartirse: cada paquete es autosuficiente.

**Segundo: el ciclo es borrador → publicada.**
- Editar abre un borrador. Solo hay uno por agente, toma el número N+1 y es la única
  versión modificable.
- Publicarlo exige una nota, lo congela y lo deja activo.
- Reactivar una versión anterior no crea otra. El documento del agente guarda el
  historial de activaciones.
- Las versiones publicadas no se borran; los borradores sí.
- Publicar un texto idéntico a una versión existente se rechaza: lo que corresponde
  es reactivar esa versión.

**Tercero: Atlas es la fuente de verdad.**
- *Reemplazado por el ADR-026:* la semilla `prompts/semilla/` se eliminó; Atlas es la
  única fuente y su respaldo es `prompts/respaldo.json`.
- Sin Atlas no se ejecuta. `resolver_juego` lanza `PromptsNoDisponibles` y no recurre
  a la semilla: una ejecución con un prompt no registrable sería inatribuible.
- Las pruebas siembran colecciones en memoria (`tests/conftest.py`), de modo que
  ejercitan el código real de resolución.

**Cuarto: las piezas son plantillas Jinja2 con un contrato de variables.**
- Cada pieza declara sus variables obligatorias y opcionales
  (`agents.prompts.variables_de`).
- Al guardar se rechaza una pieza vacía, una que no compila, una que omite una
  variable obligatoria o una que usa una desconocida. Esto último casi siempre es
  una errata que en ejecución sería un error.
- El entorno es *sandbox*: las plantillas se editan desde la interfaz y se ejecutan
  en el servidor. Con `StrictUndefined`, una variable sin valor falla en lugar de
  convertirse en una cadena vacía.

**Quinto: una ejecución resuelve sus prompts una vez, al arrancar, y los registra.**
- `metadata.prompts` guarda, por agente, `{version, estado, hash}`.
- Si el paquete no está publicado (un borrador, o el paquete genérico de las pruebas), guarda
  además una copia de las piezas: un borrador puede seguir cambiando.
- Publicar otra versión mientras la ejecución corre no le cambia los prompts.
- La API acepta `prompts: {"CIM": 2, "PIM": "borrador"}`; los agentes omitidos usan
  la versión activa.

**Sexto: los experimentos solo aceptan versiones publicadas y no las mezclan.**
- El arnés resuelve los paquetes una vez por matriz y rechaza los borradores.
- Cada ensayo registra `prompt: {version, estado, hash}`.
- `run_agent_eval.py --prompts CIM=2` fija versiones. Si el experimento ya tiene
  ensayos con otro hash, se niega a continuar, porque mezclaría dos tratamientos
  bajo la misma clave de reanudación.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Archivos en el repositorio, versionados con git** | Más simple y con diff gratis, pero no se editan desde la interfaz y la versión de una ejecución sería un commit, no un dato consultable en Atlas. |
| **Versionar cada pieza por separado** | Más flexible, pero una ejecución tendría que registrar siete versiones por agente y habría combinaciones nunca probadas juntas. |
| **La última versión guardada es la vigente (como el corpus)** | Cada guardado cambiaría el comportamiento de las ejecuciones siguientes. El borrador permite probar un cambio antes de exponerlo. |
| **Recurrir a la semilla si Atlas no responde** | Más tolerante, pero las ejecuciones correrían con un prompt que no es el activo y quedarían mezcladas con las demás. |
| **`str.format` en lugar de Jinja2** | Obliga a duplicar las llaves literales (`'/invoices/{{invoice_id}}'`), fácil de romper al editar desde la interfaz, y no permite detectar variables al guardar. |
| **Mem0 o Honcho como almacén** | Son memoria conversacional con extracción hecha por un LLM, no determinista. Un prompt versionado necesita identidad exacta por hash. |

## Consecuencias

**Favorables.**
- Los prompts se editan, se comparan y se prueban desde la interfaz, sin tocar
  código.
- Cada ejecución y cada ensayo identifican su prompt por versión y hash, igual que
  su entrada del corpus.
- La vista previa renderiza el prompt con la entrada real de un caso, usando los
  mismos `build_user_prompt` del pipeline, y estima sus tokens. Es la herramienta
  para la fase C: medir cuánto contexto recibe cada agente.

**Adversas y su mitigación.**
- *La v1 no es el texto con que se midieron el OE1, el OE2 y el piloto del OE3.* La
  v1 incorpora tildes y eñes. Esos experimentos corrieron con el texto sin tildes,
  que queda en el commit `98b83cf` y así se cita. La extracción se hizo primero byte
  a byte (se verificó que renderizaba idéntico), y después se comprobó que el paso a
  tildes solo cambia diacríticos.
- *Los ensayos anteriores no registran su prompt.* `conflictos_de_prompts` los trata
  como un tratamiento distinto: esos experimentos no se reanudan con los prompts
  nuevos.
- *Queda texto dirigido al modelo en el código*: el formato de los contratos de la
  capa CODE (`_describir_punto`), los mensajes de los validadores y el formateo de
  errores. Todo eso forma parte de la proyección de la entrada o de la
  retroalimentación del Micro-QA, no del prompt. Se revisa en la fase C.

## Relación con los objetivos de la tesis

Es una condición de validez para el OE3 definitivo y el OE4: compararán motores y
enfoques con prompts identificados por hash. Además, habilita el trabajo de gestión
de contexto que pidió el tutor: variar lo que recibe cada agente es editar y
publicar una versión, y medirla es fijarla en un experimento.
