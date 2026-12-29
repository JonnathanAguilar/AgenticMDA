# Evaluación de la arquitectura con ATAM

**Versión final** · diciembre de 2026 · **Plataforma evaluada:** la congelada para el lote de
verificación (tag `plataforma-final`), con la evidencia de ese lote y de las pruebas de mutación.
Este documento coincide con la Sección 4.8 y el Anexo A del manuscrito. Las versiones anteriores
(septiembre de 2026, fases 1 a 8b) quedaron superadas; los resultados preliminares de
`resultados_preliminares/` corresponden a esa versión.

## 1. Método

Se aplicó la evaluación ligera derivada de ATAM (Kazman et al., 2000; Bass, Clements y Kazman,
2021). La presentación y la generación colectiva de escenarios se reemplazaron por una
priorización del autor, revisada por cuatro ingenieros de software ajenos al trabajo. Se
conservaron los enfoques arquitectónicos, los escenarios con medida de respuesta y los puntos de
sensibilidad, compromisos, riesgos y no-riesgos. Los atributos de calidad son los de
ISO/IEC 25010:2023.

La protección (*safety*) no aplica, y la seguridad y la capacidad de interacción se tratan como
cualidades de la aplicación generada, atendidas por las tácticas del PSM, no del pipeline.

## 2. Árbol de utilidad

Prioridad = (importancia, dificultad), en escala alta (A), media (M) y baja (B).

| Característica | Subcaracterística | Escenario | ID | Prioridad |
|---|---|---|---|---|
| Adecuación funcional | Corrección | El contrato rechaza un artefacto inválido | ESC-01 | (A, M) |
| | Corrección | El bucle repara un artefacto inválido sin intervención humana | ESC-02 | (A, A) |
| | Corrección | Un artefacto válido pero semánticamente equivocado atraviesa el pipeline | ESC-05 | (A, A) |
| Fiabilidad | Tolerancia a fallos | La reparación no converge y la ejecución termina de forma ordenada | ESC-03 | (A, B) |
| | Tolerancia a fallos | El sistema generado no construye o no arranca | ESC-10 | (M, M) |
| Mantenibilidad | Analizabilidad | Un elemento del código se rastrea hasta la historia que lo pidió | ESC-04 | (A, M) |
| | Analizabilidad | Un defecto de la entrada se atribuye a su capa de origen | ESC-12 | (A, M) |
| | Analizabilidad | Una ejecución se sigue en vivo y se audita después | ESC-09 | (M, M) |
| | Modificabilidad | El contrato admite un requisito que hoy no puede expresar | ESC-06 | (M, A) |
| | Capacidad de prueba | Una medición se repite con exactamente la misma entrada | ESC-07 | (M, M) |
| Eficiencia de desempeño | Uso de recursos | El costo por artefacto válido es conocido y comparable entre motores | ESC-08 | (M, A) |
| Flexibilidad | Adaptabilidad | El sistema genera para otra pila tecnológica | ESC-11 | (M, A) |
| Compatibilidad | Coexistencia | Dos ejecuciones concurrentes comparten los mismos recursos | ESC-13 | (M, B) |

## 3. Revisión experta

Cuatro revisores (experiencia de menos de dos a cinco años; tres con menos de dos; uno con
evaluaciones de arquitectura previas) calificaron cada escenario con el formulario de
`atam/formulario-revision-experta.md`. Las respuestas y su análisis están en
`atam/respuestas/analisis.md`.

- La mayoría coincide con la priorización final del autor en 11 de 13 escenarios; en ninguno la
  diferencia es de dos niveles. Tras la revisión se ajustó la importancia de ESC-07 y ESC-08 (antes
  alta), ESC-11 (antes baja) y ESC-12 (antes media). Discrepancias: ESC-09 y ESC-10.
- κ de Fleiss entre revisores: 0,40.
- Todos consideraron atendidos ESC-02 y ESC-03. Dos señalaron como parcial o no atendido ESC-05
  (riesgo R-1); uno marcó además ESC-04, ESC-08 y ESC-12 y pidió un registro centralizado con
  versiones de los requisitos y el costo de cada ejecución en la interfaz.
- Escenarios propuestos y fuera de alcance: confidencialidad de la información y coherencia
  visual entre aplicaciones de una misma empresa.

## 4. Enfoques arquitectónicos

| ID | Enfoque |
|---|---|
| EA-1 | El LLM solo en los puntos de decisión; lo derivable se genera con transformaciones deterministas |
| EA-2 | Esquemas Pydantic como metamodelo y contrato entre capas, con Ecore y XMI derivados |
| EA-3 | Micro-QA con reglas cruzadas con nombre; un modelo evaluador solo en la revisión del CIM |
| EA-4 | Autocorrección local y acotada: reintento con la respuesta rechazada y el error, tope de tres |
| EA-5 | Unidireccionalidad: un artefacto aprobado no se modifica; corregir crea una ejecución nueva |
| EA-6 | M2T híbrida: plantillas, cuerpos compilados del OCL y cuerpos del LLM con su origen registrado |
| EA-7 | Verificación en dos niveles: Micro-QA por capa y Macro-QA terminal como informe, con oráculo OCL |
| EA-8 | Pila y estilo como parámetros de entrada, nunca como salida del modelo |
| EA-9 | Motor único multiproveedor, con prompts versionados y condiciones de llamada idénticas |
| EA-10 | Entradas de medición congeladas con SHA-256 |

## 5. Escenarios y resultado del análisis

| ID | Escenario | Respuesta esperada y medida | Resultado |
|---|---|---|---|
| ESC-01 | El agente de una capa devuelve un artefacto que viola el contrato | El Micro-QA lo rechaza antes de la capa siguiente. Medida: mutaciones detectables rechazadas | 49 de 49 mutaciones rechazadas en cada uno de los cinco casos (245 en total), sin falsos negativos (NR-1) |
| ESC-02 | El Micro-QA rechaza el artefacto de un agente | El agente regenera con su respuesta rechazada y el error, hasta tres intentos | Requisitos y CIM, válidos al primer intento; el PIM se reparó en cuatro de los cinco casos que validó y el código en tres de cinco (SP-1) |
| ESC-03 | El Micro-QA rechaza tres intentos seguidos de una capa | La ejecución termina en *agotado*, con sus rechazos registrados | El PIM de mascotas terminó agotado y registrado; la regla en conflicto pasó al CIM (NR-3, SP-3) |
| ESC-04 | Un revisor pregunta de qué requisito proviene una ruta | La cadena requisito, historia, operación, ruta, cuerpo y sonda se recorre sin ambigüedad | Total por construcción: un origen no resoluble es un rechazo del Micro-QA |
| ESC-05 | Un artefacto cumple el contrato pero modela mal el dominio | El contrato detecta lo que puede comprobar; el oráculo OCL y la aceptación, el resto | 48 de 49 mutaciones semánticas detectadas; la aceptación encontró omisiones del PIM (R-1, mitigado en parte) |
| ESC-06 | Un requisito legítimo no se puede expresar en el contrato | Se distingue de un fallo del modelo y se resuelve ampliando el metamodelo | Consume los intentos y termina en *agotado*, igual que un fallo del modelo (R-4, TO-1) |
| ESC-07 | El investigador repite un ensayo semanas después | Misma entrada y mismas instrucciones. Medida: coincidencia de huellas SHA-256 | La medición no se ejecuta si alguna huella no coincide (NR-5, SP-4) |
| ESC-08 | El investigador elige el modelo de cada agente | Tokens y costo en USD con las mismas reglas para todo proveedor | Entre 0,018 y 0,132 USD por ejecución completa, con tarifas fechadas (R-6) |
| ESC-09 | Un operador sigue una ejecución en vivo y la audita después | Estado y eventos visibles durante la ejecución y conservados | Estado y eventos en MongoDB Atlas, transmitidos a la interfaz por SSE |
| ESC-10 | El sistema generado no se construye o no arranca | La Macro-QA informa el nivel alcanzado y la etapa que falló, sin abortar | En el lote, tres casos llegaron al nivel 4 y dos al nivel 3 |
| ESC-11 | Se pide generar para otra pila tecnológica | Basta con un nuevo juego de plantillas | La pila es un parámetro de entrada, pero existe un solo juego de plantillas (R-3) |
| ESC-12 | El defecto viene del artefacto de entrada y no del intento actual | Se atribuye a su capa de origen y no al modelo | El rechazo se marca como defecto de origen y, si la capa agota sus intentos, la ejecución termina con esa clasificación; la derivación del PSM se detiene sin reintentar |
| ESC-13 | Dos ejecuciones concurrentes usan el mismo recurso | Las ejecuciones no interfieren entre sí | El gestor de ejecuciones admite una a la vez y rechaza la segunda simultánea con un error 429 |

## 6. Puntos de sensibilidad

| ID | Decisión | Atributos en tensión |
|---|---|---|
| SP-1 | Tope de tres intentos de autocorrección | Corrección frente a costo |
| SP-2 | Granularidad del contrato | Detección frente a expresividad del dominio |
| SP-3 | Reglas cruzadas que pueden contradecirse entre sí | Corrección frente a terminación útil |
| SP-4 | Temperatura y modelo por capa | Reproducibilidad: se congela la entrada, no la salida |
| SP-5 | Datos sintéticos de las sondas | Validez de la medición: la sonda puede chocar con la siembra |
| SP-6 | Resolución de nombres sin coincidencia aproximada | Corrección frente a tolerancia a variaciones |

## 7. Puntos de compromiso

| ID | Compromiso | Resolución |
|---|---|---|
| TO-1 | Rigidez del contrato: detección frente a expresividad | Se privilegia la detección; un requisito no expresable se resuelve ampliando el metamodelo |
| TO-2 | M2T determinista: control frente a alcance de lo generable | El LLM solo escribe los cuerpos que el PIM no especifica |
| TO-3 | Unidireccionalidad: costo acotado frente a capacidad de corregir | Un defecto de una capa anterior se corrige en una ejecución nueva desde esa capa |
| TO-4 | Validación determinista frente a profundidad semántica | Reglas deterministas sobre los cálculos del PIM, la derivación y el código; un modelo evaluador solo en el CIM |
| TO-5 | Tope de reparación: costo frente a tasa de validez | Tope fijo e igual para todos los modelos, condición de la comparación de modelos |

## 8. Riesgos y no-riesgos

| ID | Riesgo o no-riesgo | Evidencia y mitigación |
|---|---|---|
| R-1 | El contrato no detecta errores semánticos | Mitigado en parte: las reglas detectan contradicciones dentro del modelo y rechazaron 48 de 49 mutaciones semánticas; en el CIM depende de un modelo evaluador. Queda fuera lo que está bien formado pero no refleja el negocio, que solo se descubre al ejecutar, con el oráculo y la aceptación |
| R-2 | Corpus reducido, de seis casos de un dominio administrativo | Tres casos de personas reales y tres redactados con IA, en tres niveles de complejidad |
| R-3 | Pila única, con un solo juego de plantillas | La pila es un parámetro; falta un segundo juego para demostrar la portabilidad |
| R-4 | Un requisito inexpresable se confunde con un fallo del modelo | Parcialmente atendido: el grafo distingue el defecto de la entrada y el de la configuración del agotamiento |
| R-5 | La sonda atribuye a una operación un fallo de la preparación de sus datos | Declarado como límite del instrumento |
| R-6 | Tarifas y disponibilidad de los modelos cambian | Selección fechada; instrumento reutilizable |
| NR-1 | Ninguna transición entre capas ocurre sin validación | El Micro-QA rechazó las 245 mutaciones estructurales, de coherencia y de ejecución, 49 por caso |
| NR-2 | Un modelo aprobado no se modifica | Solo la reparación en ejecución vuelve al código, y solo con los cuerpos del LLM |
| NR-3 | La reparación no puede quedar en un ciclo | Tope duro de intentos y estado terminal registrado |
| NR-4 | La pila tecnológica no la decide el modelo | Parámetro de la configuración |
| NR-5 | Toda métrica se deriva de datos persistidos | Estado, eventos e informes en MongoDB Atlas, con huellas de entradas y prompts |

## 9. Fuentes

- Lote de verificación: `evaluacion/oe2/` y `regresion/R3d.tabla.md`.
- Pruebas de mutación: `evaluacion/oe2/` (Tabla 5.4 del manuscrito).
- Revisión experta: `atam/respuestas/analisis.md` y `atam/respuestas/respuestas-revision-experta.csv`.
