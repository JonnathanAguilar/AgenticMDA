# ADR-025 — CIM con requisitos funcionales y no funcionales, y agente clarificador

**Estado:** Aceptado (implementado en R1-F2). La capa ACLARACIONES fue reemplazada por el ADR-027: las preguntas pasan al paso de requisitos, primer paso del CIM.
**Fecha:** 30 de septiembre de 2026
**Fase:** Reunión 01
**Complementa:** ADR-005 (esquema del CIM) y ADR-019 (revisión humana)

---

## Contexto

En la reunión 01 los tutores pidieron que la primera fase garantice una **lista exacta
de requisitos funcionales y no funcionales**, construida con un asistente y revisada
por un humano antes de avanzar.

El CIM tenía glosario, actores, historias y reglas, pero no requisitos. Eso causaba dos
problemas:
- **Las necesidades no quedaban enunciadas como compromisos.** Las historias cuentan lo
  que necesita cada actor, pero no dicen qué se obliga a hacer el sistema.
- **No había cualidades.** Sin requisitos no funcionales, el agente arquitecto
  (ADR-020) argumentaba solo con el tamaño del sistema y la naturaleza de las reglas.

Además, el texto de una PYME casi nunca dice cuántas personas usan el sistema, quién
puede hacer qué, ni qué pasa en los casos límite. El agente CIM debía suponerlo.

## Decisión

### 1. Requisitos en el CIM

El CIM suma dos listas, ambas obligatorias.

- **`requisitos_funcionales[RF-NN]`**: un enunciado («El sistema debe…») y las historias
  que el requisito cubre.
- **`requisitos_no_funcionales[RNF-NN]`**: tiene tres campos.
  - Una **categoría de ISO/IEC 25010**: rendimiento, seguridad, usabilidad, fiabilidad,
    mantenibilidad, portabilidad o compatibilidad. Se omite la adecuación funcional
    porque ya la cubren los RF.
  - Un enunciado.
  - Un `criterio_medible` opcional. Solo lleva una cifra si el negocio la dio: el prompt
    prohíbe inventarla.

El Micro-QA comprueba:
- que los identificadores son únicos;
- que todo RF cita historias que existen;
- que **toda historia queda cubierta por algún RF**, porque la lista debe ser exacta.

### 2. Un agente clarificador antes del CIM

Se agrega la capa **ACLARACIONES**, primera del pipeline. Su agente lee el texto y
devuelve de 1 a 8 preguntas `{identificador PA-NN, tema, pregunta, motivo,
opciones_sugeridas, respuesta}`.
- Los temas son alcance, actores, reglas, datos y calidad.
- El agente debe incluir al menos una pregunta de calidad, porque de ahí salen los RNF.

**Responder es editar.** El humano completa las respuestas en la revisión (ADR-019).
La edición pasa por el mismo Micro-QA, y una respuesta vacía equivale a omitir la
pregunta.

Las respuestas llegan al CIM como un bloque «Aclaraciones del usuario» agregado a los
requisitos. El prompt del CIM no cambia de variables: las aclaraciones son más
requisitos, dichos por el mismo usuario, y prevalecen sobre el texto si lo contradicen.

**La capa solo existe con revisión humana.** Sin nadie que responda, preguntar no
aporta. En modo automático el registro de capas es exactamente el anterior, así que los
experimentos no cambian de topología.

### 3. El arquitecto se apoya en los RNF

La proyección del CIM que recibe ARQ incluye los RF y los RNF. Un factor puede citar un
RNF-NN o un RF-NN. Si el CIM declara RNF, **al menos un factor debe citar uno**: son las
cualidades que la arquitectura debe garantizar.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Diálogo libre en varias rondas** | Más natural, pero no tiene esquema ni Micro-QA, y cada ronda es una llamada más. Una ronda de preguntas estructuradas cubre lo esencial; si falta algo, el revisor puede regenerar con un comentario. |
| **Que el agente CIM pregunte dentro de su propio artefacto** | Mezcla dos tareas en un esquema y obliga a regenerar el CIM para incorporar las respuestas. |
| **Clarificador también en modo automático, con respuestas por defecto** | Cambiaría la entrada de los experimentos sin aportar información nueva. |
| **RNF con las ocho características de ISO 25010** | La adecuación funcional duplica los RF. |

## Consecuencias

- El CIM pasa a tener una lista de requisitos verificable, y el humano la revisa en
  tablas editables.
- ARQ argumenta con las cualidades que el negocio exige y no solo con el tamaño.
- Hay nuevas versiones de prompts en Atlas: ACLARACIONES v1, CIM v2 y ARQ v2.
- Las referencias v1 no tienen RF/RNF y no validan contra el esquema nuevo. Quedan como
  registro de las corridas anteriores. Las referencias v2 de la fase R1-F10 los
  incluirán.

## Relación con los objetivos

Responde al acuerdo de la reunión 01 sobre la primera fase. Además, refuerza la
trazabilidad del OE1: la cadena pasa a ser RF → HU → OP → ruta, y RNF → decisión
arquitectónica.
