# Revisión experta del ATAM: análisis

4 evaluadores externos, ninguno tutor. Codificación Alta=3, Media=2, Baja=1. Generado por `analizar.py`.

## Perfil

| Rev. | Formación | Experiencia | Rol | ¿Evaluó arquitecturas antes? |
|---|---|---|---|---|
| R1 | Ing. En tecnologías de la información | Menos de 2 años | Investigadora y desarrolladora | No |
| R2 | Ingeniero en Ciencias de la Computación | Menos de 2 años | Desarrollador Junior | No |
| R3 | Ingeniero en Ciencias de la Computación | De 2 a 5 años | Científico de datos | Sí |
| R4 | Ingeniero en Ciencias de la Computación | Menos de 2 años | Arquitecto de software | No |

## Importancia por escenario

| Esc. | Autor | R1 | R2 | R3 | R4 | Mediana panel | Coinciden con autor | Difieren 2 niveles |
|---|---|---|---|---|---|---|---|---|
| ESC-01 | A | A | A | M | A | 3 | 3/4 | 0 |
| ESC-02 | A | A | A | A | A | 3 | 4/4 | 0 |
| ESC-03 | A | A | A | A | A | 3 | 4/4 | 0 |
| ESC-04 | A | A | A | A | A | 3 | 4/4 | 0 |
| ESC-05 | A | A | A | A | A | 3 | 4/4 | 0 |
| ESC-06 | M | M | M | M | M | 2 | 4/4 | 0 |
| ESC-07 | M | A | M | M | M | 2 | 3/4 | 0 |
| ESC-08 | M | M | M | A | M | 2 | 3/4 | 0 |
| ESC-09 | M | A | A | B | M | 2/3 | 1/4 | 0 |
| ESC-10 | M | A | M | M | A | 2/3 | 2/4 | 0 |
| ESC-11 | M | M | M | A | M | 2 | 3/4 | 0 |
| ESC-12 | A | A | A | M | A | 3 | 3/4 | 0 |
| ESC-13 | M | M | M | M | M | 2 | 4/4 | 0 |

Escenarios donde al menos la mitad del panel coincide con el autor: **11 de 13**. Escenarios con algún desacuerdo de dos niveles: **0**. Acuerdo exacto medio revisor–autor: 0,81.

Kappa ponderado (lineal) de cada revisor con el autor: R1 0,55, R2 0,85, R3 0,33, R4 0,85. Kappa de Fleiss entre los 4 revisores: 0,40. Con 13 ítems concentrados en «Alta» el kappa es inestable (Feinstein y Cicchetti, 1990).

## Dificultad por escenario

| Esc. | Autor | R1 | R2 | R3 | R4 | Mediana panel | Coinciden con autor | Difieren 2 niveles |
|---|---|---|---|---|---|---|---|---|
| ESC-01 | M | B | B | B | M | 1 | 1/4 | 0 |
| ESC-02 | A | M | B | A | M | 2 | 1/4 | 1 |
| ESC-03 | B | B | B | B | B | 1 | 4/4 | 0 |
| ESC-04 | M | A | B | A | M | 2/3 | 1/4 | 0 |
| ESC-05 | A | A | B | B | A | 1/3 | 2/4 | 2 |
| ESC-06 | A | M | B | M | M | 2 | 0/4 | 1 |
| ESC-07 | M | M | B | M | B | 1/2 | 2/4 | 0 |
| ESC-08 | A | M | B | B | M | 1/2 | 0/4 | 2 |
| ESC-09 | M | B | B | A | M | 1/2 | 1/4 | 0 |
| ESC-10 | M | M | B | M | B | 1/2 | 2/4 | 0 |
| ESC-11 | A | M | B | A | M | 2 | 1/4 | 1 |
| ESC-12 | M | M | B | M | M | 2 | 3/4 | 0 |
| ESC-13 | B | M | B | M | M | 2 | 1/4 | 0 |

Escenarios donde al menos la mitad del panel coincide con el autor: **5 de 13**. Escenarios con algún desacuerdo de dos niveles: **5**. Acuerdo exacto medio revisor–autor: 0,37.

Kappa ponderado (lineal) de cada revisor con el autor: R1 0,16, R2 0,00, R3 0,16, R4 0,25. Kappa de Fleiss entre los 4 revisores: -0,01. Con 13 ítems concentrados en «Alta» el kappa es inestable (Feinstein y Cicchetti, 1990).

## ¿La arquitectura atiende el escenario?

| Esc. | R1 | R2 | R3 | R4 | Tratamiento |
|---|---|---|---|---|---|
| ESC-01 | Sí | Sí | Parcialmente | Sí | posible punto de sensibilidad |
| ESC-02 | Sí | Sí | Sí | Sí | no‑riesgo reforzado |
| ESC-03 | Sí | Sí | Sí | Sí | no‑riesgo reforzado |
| ESC-04 | Evidencia insuficiente | Sí | No | Sí | riesgo candidato (contrastar con el análisis) |
| ESC-05 | Parcialmente | Sí | No | Sí | riesgo candidato (contrastar con el análisis) |
| ESC-06 | Parcialmente | Sí | Sí | Sí | posible punto de sensibilidad |
| ESC-07 | Parcialmente | Sí | Parcialmente | Sí | posible punto de sensibilidad |
| ESC-08 | Parcialmente | Sí | No | Sí | riesgo candidato (contrastar con el análisis) |
| ESC-09 | Sí | Sí | Parcialmente | Sí | posible punto de sensibilidad |
| ESC-10 | Sí | Sí | Parcialmente | Sí | posible punto de sensibilidad |
| ESC-11 | Parcialmente | Sí | Sí | Sí | posible punto de sensibilidad |
| ESC-12 | Parcialmente | Sí | No | Sí | riesgo candidato (contrastar con el análisis) |
| ESC-13 | Parcialmente | Sí | Sí | Sí | posible punto de sensibilidad |

## Respuestas abiertas (literales)

### ¿Cuáles son los principales riesgos arquitectónicos que identifica?

- R1: Validación semántica insuficiente (ESC-05, ESC-01). Los mecanismos de Micro-QA basados en esquemas Pydantic y reglas permiten verificar la estructura y determinadas restricciones de los modelos, pero podrían no detectar inconsistencias semánticas respecto a los requisitos originales.
- R2: No identifico riesgos.
- R3: ESC-12 Faltaría una parte centralizada que pueda tener acceso a las diferentes capas para poder mostrar el linaje desde los requerimientos hasta el código, y el versionado de los mismo (Ejm. Si inicia con requerimiento A, pero tiempo después surge el requerimiento A' que es una actuliazación del anterior)
ESC-08 No se una parte que permita visulizar los costos por tokens generados por los LLM, ni la frecuencia de uso de los mismos
ESC-05 Faltaría una parte centralizada que pueda tener acceso a las diferentes capas para poder mostrar el linaje desde los requerimientos hasta el código, y el versionado de los mismo (Ejm. Si inicia con requerimiento A, pero tiempo después surge el requerimiento A' que es una actuliazación del anterior)
- R4: Potencial variabilidad en la etapa de CIM debido a la naturaleza probabilística de los LLMs.

### ¿Identifica alguna decisión arquitectónica que favorezca un atributo de calidad, pero perjudique otro?

- R1: La incorporación de ciclos automáticos de validación y reparación favorece la corrección y la tolerancia a fallos, al permitir identificar y corregir modelos inválidos antes de avanzar a la siguiente capa. Sin embargo, puede incrementar el consumo de tokens, el costo computacional y el tiempo de ejecución, afectando la eficiencia en el uso de recursos.
- R2: No identifico compromisos.
- R3: Ninguna
- R4: No se identificaron compromisos relevantes

### ¿Considera que falta algún escenario de calidad importante para Agentic MDA?

- R1: Un escenario relacionado con la seguridad y confidencialidad de a información.
- R2: No identifico escenarios faltantes.
- R3: Validación de estilos propios de negocio (Ejm. Cuando una empresa tiene un estilo propio y varias aplicaciones, cada una debería mostrar los componentes del Frontend con los mismos estilos)
- R4: No se identificaron escenarios faltantes

### ¿Qué limitaciones identifica en los mecanismos de validación automática y revisión humana para detectar errores semánticos?

- R1: Los mecanismos de validación automática (DA-02), basados en esquemas Pydantic y reglas, permiten identificar errores estructurales y restricciones previamente definidas, pero presentan limitaciones para detectar interpretaciones incorrectas, omisiones o contradicciones respecto a los requisitos originales.
- R2: No identifico limitaciones.
- R3: El DA-02 y DA-05 son determinstas y de revisión humana. Sería bueno poner un LLM para que de sugerencias de posibles errores, y que el humano los apruebe y rechace. Pues las reglas deterministas pueden tener una incongruencia que ni el humano se da cuenta
- R4: No se identificaron limitaciones.

### ¿Qué mejoras arquitectónicas recomendaría priorizar en Agentic MDA?

- R1: Fortalecer la validación semántica
- R2: No considero modificaciones necesarias.
- R3: Linaje de requerimientos a código centralizado
Monitoreo de consumo de LLM
- R4: Validación formal de los requisitos antes de pasar a las siguientes etapas

