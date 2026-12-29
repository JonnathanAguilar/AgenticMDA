# ADR-001 — Selección del stack tecnológico

**Estado:** Aceptado
**Fecha:** 20 de septiembre de 2026
**Fase:** 1

---

## Contexto

El prototipo debe ejecutar un pipeline de transformaciones MDA en el que cada
capa puede fallar la validación y requerir reparación autónoma. Esto impone
cuatro exigencias poco habituales sobre la elección de herramientas:

1. El flujo de control **no es lineal**: debe poder retroceder a un nodo ya
   ejecutado un número acotado de veces.
2. La validez estructural de cada artefacto debe ser **verificable
   mecánicamente**, no por inspección.
3. Los artefactos intermedios deben conservarse **con la forma exacta que
   produjo el modelo**, porque esa forma es el objeto de estudio.
4. La generación de código no puede partir de cero, o se reintroduce
   precisamente la incoherencia estructural que el trabajo busca mitigar.

## Decisión

Se adopta el siguiente stack, con la exigencia que justifica cada elección:

| Componente | Herramienta | Exigencia que satisface |
|---|---|---|
| Orquestación | **LangGraph** | Flujo no lineal (1) |
| Validación | **Pydantic v2** | Verificabilidad mecánica (2) |
| Persistencia | **MongoDB Atlas** | Conservación fiel de artefactos (3) |
| Generación de código | **Jinja2** | Restricción estructural de la salida (4) |
| Capa expositiva | **FastAPI** + SSE | Observabilidad del proceso en curso |
| Lenguaje | **Python 3.12** | Ecosistema de las herramientas anteriores |

### Fundamento por componente

**LangGraph.** El pipeline no es una secuencia de pasos sino un grafo de
estado con aristas condicionales: tras validar una capa, el sistema decide
entre avanzar, reparar o abortar. LangGraph modela esto explícitamente
mediante nodos, aristas condicionales y un estado compartido con reductores
por campo. Una alternativa basada en cadenas lineales exigiría implementar el
bucle de reintentos con estructuras de control propias, con el efecto de que
el mecanismo de autocorrección —que es la contribución central del
trabajo— quedaría disperso en el código en lugar de ser una estructura
declarada y por tanto inspeccionable.

**Pydantic v2.** Cumple dos funciones simultáneas que normalmente requerirían
dos herramientas. Primero, su integración con `with_structured_output()`
traduce el esquema a la especificación de salida estructurada que el proveedor
de LLM entiende, orientando la generación *antes* de que ocurra. Segundo,
valida la salida recibida y, al fallar, produce un mensaje que identifica el
campo y la restricción incumplidos: ese mensaje es precisamente el insumo del
bucle de reparación. Es decir, el mecanismo de autocorrección no requiere un
componente adicional de diagnóstico, porque el validador ya lo entrega.

**MongoDB.** Véase [ADR-003](ADR-003-persistencia-mongodb-atlas.md).

**Jinja2.** La restricción de no generar código «desde el lienzo en blanco» es
metodológica, no de conveniencia. Las convenciones de estructura de
directorios, importaciones y patrones del framework quedan fijadas en las
plantillas, y el LLM solo completa la lógica algorítmica en huecos
delimitados. Esto acota el espacio en el que puede introducirse una
alucinación estructural: el modelo no puede inventar una organización de
proyecto inexistente porque no es él quien la determina.

**FastAPI con Server-Sent Events.** Una ejecución completa del pipeline
involucra múltiples capas con posibles reintentos y dura del orden de minutos.
Una respuesta HTTP bloqueante dejaría el proceso opaco justo en los momentos
que interesa observar. SSE es suficiente porque el flujo de eventos es
unidireccional del servidor al cliente; WebSockets añadiría bidireccionalidad
sin uso previsible.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **CrewAI / AutoGen** en lugar de LangGraph | Su abstracción se centra en la delegación conversacional entre agentes. El pipeline no requiere negociación entre pares, sino una secuencia determinista con bucles acotados y control explícito del estado. El control de bajo nivel sobre el grafo es aquí un requisito, no un detalle. |
| **JSON Schema** puro en lugar de Pydantic | Valida, pero no ofrece la integración con la salida estructurada de los proveedores ni tipado estático en el código de los agentes. Obligaría a mantener el esquema y las estructuras de datos de Python por separado, con riesgo de divergencia. |
| **PostgreSQL con columnas JSONB** | Técnicamente viable. Se descartó porque cada capa MDA produce documentos de forma distinta y anidada; modelarlos relacionalmente exigiría normalizar (perdiendo la forma original que se quiere estudiar) o degenerar en tablas con una única columna JSONB, lo que renuncia a las ventajas del modelo relacional sin obtener las del documental. |
| **Generación de código sin plantillas** | Es justamente la práctica cuyo resultado el trabajo pretende superar. Se conserva, no obstante, como línea base de comparación en `evaluation/baseline_direct.py` (Objetivo 4). |
| **Django / Flask** en lugar de FastAPI | Django impone estructura innecesaria para un backend que solo expone unos pocos endpoints. Flask carece de validación de esquemas y documentación automática integradas, ya disponibles en FastAPI sobre el mismo Pydantic que valida las capas MDA. |

## Consecuencias

**Favorables.**
- Pydantic actúa como frontera única de validación: el mismo esquema orienta
  la generación y verifica el resultado, sin posibilidad de divergencia.
- El mecanismo de autocorrección queda expresado como topología del grafo, de
  modo que es descriptible en la tesis como diagrama y no solo como código.
- Una única tecnología (Pydantic) cubre la validación de las capas MDA y la de
  la API, reduciendo la superficie conceptual del sistema.

**Adversas y su mitigación.**
- *Acoplamiento a LangGraph*, proyecto de evolución rápida: se mitiga fijando
  la versión por rango menor en `requirements.txt` y confinando el uso de su
  API a `graph/`.
- *Dependencia de que el proveedor soporte salida estructurada*: no todos los
  motores la implementan con la misma fidelidad. Esta limitación deja de ser
  un riesgo y se convierte en objeto de medición dentro del Objetivo 3.
- *Sin esquema en la base de datos*: MongoDB no impide almacenar un artefacto
  malformado. Aceptable porque la validación ocurre aguas arriba, en la
  frontera del agente, y porque preservar los artefactos rechazados tiene
  valor analítico.

## Relación con los objetivos de la tesis

- **Objetivo 1** (contratos estrictos): Pydantic v2 es el instrumento directo.
- **Objetivo 2** (autocorrección): el grafo cíclico de LangGraph es la
  estructura que lo hace posible.
- **Objetivo 3** (comparativa de motores): habilitado por la abstracción de
  proveedores descrita en [ADR-002](ADR-002-llm-agnostico-deepseek.md).
- **Objetivo 4** (contraste con generación directa): Jinja2 materializa el
  enfoque experimental, frente a la línea base sin plantillas.
