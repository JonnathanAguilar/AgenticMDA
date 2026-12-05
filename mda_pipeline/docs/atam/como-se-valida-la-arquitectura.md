# ¿Cómo se valida la arquitectura de Agentic MDA? (y para qué sirve ISO/IEC/IEEE 42010)

Guía para responder la pregunta que siempre aparece en revisiones y en la defensa. Complementa
`protocolo-revision-experta.md` (en esta misma carpeta).

---

## 1. La respuesta en 30 segundos

> «La arquitectura se valida en tres niveles. Primero, **analíticamente**, con ATAM: definí
> escenarios de calidad basados en ISO/IEC 25010, los prioricé en un árbol de utilidad y analicé
> cada uno contra las decisiones de diseño, usando evidencia de la plataforma congelada, por
> ejemplo 49 mutaciones del contrato que el Micro‑QA rechazó todas. Segundo, con una **revisión
> experta externa**: dos ingenieros ajenos al trabajo calificaron esos escenarios por su cuenta
> para contrastar mi priorización. Tercero, **empíricamente**: la arquitectura se implementó y se
> midió en los objetivos siguientes: el bucle de autocorrección en el OE2, la selección de modelos
> en el OE3 y, en el OE4, un caso de estudio donde la aplicación generada se ejecuta contra los
> criterios de aceptación del dueño y se compara con generar el código directamente con un LLM.»

La idea central: **una arquitectura no se «valida» con una sola prueba**. Se valida demostrando
que sus decisiones satisfacen los atributos de calidad prioritarios (ATAM), que otras personas
están de acuerdo con esa priorización (revisión experta) y que, implementada, se comporta como
se dijo (medición).

---

## 2. Los tres niveles en detalle

| Nivel | Pregunta que responde | Qué se hizo | Dónde está |
|---|---|---|---|
| **1. Analítico (ATAM)** | ¿Las decisiones de diseño atienden los atributos de calidad que importan? ¿Qué se sacrifica? | 13 escenarios ISO/IEC 25010 en un árbol de utilidad; 10 enfoques arquitectónicos (EA‑1 a EA‑10); análisis escenario por escenario con evidencia; riesgos, no‑riesgos, puntos de sensibilidad y compromisos | Cap. 4, sección «Validación arquitectónica mediante ATAM» y anexo de escenarios |
| **2. Revisión externa** | ¿Otras personas coinciden con la priorización del autor? ¿Hay riesgos que no vio? | 2 ingenieros externos, formulario a ciegas, acuerdo por escenario | Cap. 4 (resultado pendiente de F9) |
| **3. Empírico** | Implementada, ¿la arquitectura produce lo que promete? | OE2: el bucle de autocorrección repara; OE3: modelos por capa con medición; OE4: caso de estudio con aceptación del dueño frente a generación directa (Codex) | Cap. 5, 6 y 7 |

### Evidencia concreta que puedes citar del nivel 1

- **ESC‑01 (el contrato rechaza lo inválido):** 49 mutaciones estructurales, de coherencia y de
  ejecución sobre CIM, PIM, PSM y código de los seis casos; el Micro‑QA rechazó las 49.
- **ESC‑02 (el bucle repara):** en el lote de verificación, Requisitos y CIM validaron al primer
  intento; el PIM necesitó reparación en 4 de 5 casos que validó.
- **ESC‑05 (lo válido pero semánticamente equivocado):** el Micro‑QA solo detectó entre 3 de 9 y
  4 de 10 mutaciones semánticas por caso. **Esto es un riesgo declarado (R‑1)**, y es bueno
  decirlo: muestra que la evaluación no fue complaciente. La mitigación es ejecutar el sistema
  (oráculo OCL y criterios de aceptación) y la revisión humana por capa.

### Por qué cada nivel solo no basta (por si te lo preguntan)

- **Solo ATAM:** lo hace el mismo autor que diseñó; hay sesgo → por eso la revisión externa.
- **Solo revisión de expertos:** es opinión, no evidencia → por eso el ATAM usa mutaciones y el
  lote de verificación.
- **Solo resultados del OE4:** muestran que funciona en un caso, pero no explican **por qué**
  (qué decisión produce qué calidad) → eso lo da el ATAM.

---

## 3. Distinción que conviene tener clara

Hay dos cosas distintas que la gente mezcla:

| | Validar la **arquitectura** | Validar la **descripción** de la arquitectura |
|---|---|---|
| Pregunta | ¿El diseño es bueno para sus objetivos de calidad? | ¿Está bien documentado: completo, coherente, justificado? |
| Herramienta | ATAM, revisión experta, medición | **ISO/IEC/IEEE 42010** |

Cuando te pregunten «¿cómo validas tu arquitectura?», responde con la columna izquierda. La
42010 entra en la derecha.

---

## 4. ¿Te sirve ISO/IEC/IEEE 42010:2011?

**Sí, pero no para validar.** Lo que dice el propio estándar (leído del PDF):

- Su alcance es **cómo se organizan y expresan las descripciones de arquitectura** (cláusula 1).
- **No prescribe el método** para producirlas ni para evaluarlas (cláusula 4.2.2): «does not
  prescribe the process or method used to produce architecture descriptions».
- Distingue la **arquitectura** (abstracta) de la **descripción de la arquitectura** (el
  documento); solo pone requisitos sobre la descripción.

Así que **no reemplaza al ATAM**, lo complementa. Te sirve para tres cosas:

### a) Dar un marco formal a cómo está escrito el Cap. 4

El modelo conceptual del estándar (Figura 2) pide que una descripción identifique: partes
interesadas → sus preocupaciones (*concerns*) → puntos de vista (*viewpoints*) que encuadran
esas preocupaciones → vistas con modelos → justificación de las decisiones. En tu tesis eso ya
existe, con otros nombres:

| Concepto 42010 | Equivalente en tu tesis |
|---|---|
| Stakeholders | Dueño de la pyme, desarrollador que usa la plataforma, revisor humano, investigador/evaluador (y los 4 roles de la Denuncia: analista, arquitecto, desarrollador, QA) |
| Concerns | Los atributos ISO/IEC 25010 del árbol de utilidad (corrección, tolerancia a fallos, analizabilidad, costo…) |
| Viewpoints / views | Grafo de capas del pipeline (vista de comportamiento), metamodelos CIM/PIM/PSM (vista de información), despliegue con Docker y MongoDB Atlas (vista de despliegue) |
| Architecture decisions + rationale (5.8) | Tabla de enfoques EA‑1 a EA‑10 y los ADR del repositorio |
| Correspondences (5.7) | La trazabilidad historia → operación → ruta → código (ESC‑04) |

### b) Un vínculo directo con el ATAM

La cláusula 5.2 dice: **«Results from any evaluations of the architecture or its architecture
description shall be included»**. Es decir, el propio estándar exige que la descripción incluya
los resultados de la evaluación. Tu Cap. 4 hace exactamente eso con el ATAM. Es una frase muy útil
para la defensa: «la descripción sigue el modelo conceptual de 42010, y la evaluación que exige
incluir es el ATAM».

### c) Responder «¿con qué estándar documentaste la arquitectura?»

Ya tienes ISO/IEC 25010 para la calidad; 42010 cubre la descripción. Así queda: **25010 dice qué
calidades importan, 42010 dice cómo describir la arquitectura y ATAM dice cómo evaluarla.**

### Cuidados

- **No afirmes «conformidad» con 42010.** La cláusula 2 exige cumplir todos los requisitos de la
  cláusula 5 sin adaptaciones («tailoring is neither required nor permitted»), y para eso
  tendrías que definir formalmente cada viewpoint según la cláusula 7. Di que la descripción
  **sigue el modelo conceptual** de ISO/IEC/IEEE 42010, no que es conforme.
- **La edición de 2011 fue reemplazada por ISO/IEC/IEEE 42010:2022.** Puedes citar la de 2011
  (es la que tienes y los conceptos centrales se mantienen), pero un revisor podría notarlo; si
  puedes, cita la 2022 o menciona que existe. (Verificar antes de citar.)
- **Existe un estándar específico de evaluación: ISO/IEC/IEEE 42030:2019** (*Architecture
  evaluation framework*). Ese sí trata la evaluación de arquitecturas. No lo tienes en la
  bibliografía; si un tribunal pregunta «¿hay un estándar para evaluar arquitecturas?», esa es la
  respuesta, y ATAM es un método compatible con ese marco. (Verificar antes de citar.)
- El PDF que está en la raíz del proyecto (`ISO_IEC_IEEE 42010_2011 System and Software
  Engineering.pdf`) **está vacío (0 bytes)**. La copia buena está en
  `mda_pipeline/ISO/IEC/IEEE 42010-2011.pdf`.

### Cómo incorporarlo al manuscrito (opcional, corto)

Una o dos frases en la introducción del Cap. 4, con cita, sin más:

> «La descripción de la arquitectura sigue el modelo conceptual de ISO/IEC/IEEE 42010
> \cite{iso_42010}: identifica las partes interesadas y sus preocupaciones, expresadas como
> atributos de ISO/IEC 25010, las presenta en vistas de comportamiento, información y despliegue,
> justifica las decisiones clave e incluye los resultados de su evaluación, realizada con ATAM.»

Para eso habría que añadir la entrada `iso_42010` a `bibliografia.bib`.

---

## 5. Preguntas de seguimiento probables y respuestas

**«¿Eso no es autoevaluación?»**
En parte, por eso hay revisión externa a ciegas y evidencia objetiva (mutaciones, ejecución contra
los criterios del dueño). Además el ATAM declara riesgos que la arquitectura no resuelve (R‑1:
errores semánticos), lo que muestra que no se buscó solo confirmar.

**«¿Cómo sabes que la arquitectura es mejor que no tenerla?»**
Eso lo responde el OE4: la misma entrada y los mismos criterios de aceptación congelados se
aplican al pipeline y a la generación directa con Codex, y se compara.

**«¿Por qué ATAM y no otro método (SAAM, CBAM, ARID)?»**
ATAM evalúa varios atributos de calidad a la vez y sus compromisos, que es justo el problema: la
corrección compite con el costo y la latencia (más reintentos, más costo). SAAM se centra en la
modificabilidad, CBAM añade análisis económico sobre ATAM y ARID revisa diseños parciales.

**«¿ISO 42010 no es para evaluar?»**
No: es para describir. Exige incluir los resultados de la evaluación (5.2), pero no dice cómo
hacerla. Para el marco de evaluación existe ISO/IEC/IEEE 42030.

---

## Referencias

- ISO/IEC/IEEE 42010:2011. *Systems and software engineering — Architecture description*.
  (Reemplazada por la edición 2022; no está aún en `bibliografia.bib`.)
- ISO/IEC/IEEE 42030:2019. *Software, systems and enterprise — Architecture evaluation
  framework*. (Por verificar; no está en la bibliografía.)
- Kazman, Klein y Clements (2000), ATAM, CMU/SEI‑2000‑TR‑004. (`kazman_atam_2000`)
- Bass, Clements y Kazman (2021), *Software Architecture in Practice*, 4.ª ed.
- Babar y Gorton (2009), *Software Architecture Review: The State of Practice*.
  (`babar_review_2009`)
- ISO/IEC 25010:2023. (`iso_25010_2023`)
