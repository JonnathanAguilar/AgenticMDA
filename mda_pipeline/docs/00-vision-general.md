# Visión General del Prototipo Agentic MDA

## 1. Planteamiento del problema

La generación automática de software mediante modelos de lenguaje de gran
escala (LLM) presenta dos limitaciones documentadas que se agravan conforme
crece el tamaño del sistema solicitado:

1. **Pérdida de coherencia relacional.** Cuando un LLM genera un sistema
   completo en una sola pasada, las entidades, claves foráneas, rutas de API y
   nombres de campo tienden a divergir entre archivos: el modelo "olvida" en
   el archivo *n* las decisiones que tomó en el archivo *1*. La consistencia
   no está garantizada por ninguna estructura, solo por la capacidad del
   modelo de mantener coherencia dentro de su ventana de contexto.
2. **Alucinaciones estructurales.** El modelo produce artefactos
   sintácticamente plausibles pero estructuralmente inválidos: campos que no
   existen, relaciones imposibles o referencias a componentes que nunca
   generó. Estos defectos no se detectan hasta la ejecución, cuando el costo
   de corregirlos ya se propagó al resto del sistema.

La hipótesis de este trabajo es que **someter la generación a las
transformaciones formales de la Arquitectura Dirigida por Modelos (MDA),
validando cada transición contra un esquema estricto, mitiga ambas
limitaciones**. La justificación es que cada capa MDA recibe como entrada un
artefacto ya validado en lugar de lenguaje natural ambiguo, lo que reduce
progresivamente el espacio de decisión del modelo: para cuando se genera
código, las entidades, los tipos y las rutas ya están fijados y verificados.

## 2. Objetivos

**Objetivo general.** Construir y evaluar un prototipo de sistema
multi-agente que automatice la transformación de requisitos informales de
PYMEs en un servicio contenerizado y ejecutable, aplicando las
transformaciones formales de MDA con validación estructural en cada capa.

**Objetivos específicos.**

| # | Objetivo | Instrumento en el prototipo |
|---|---|---|
| 1 | Definir contratos de datos estrictos que garanticen la validez estructural de cada transformación de modelo | Esquemas Pydantic por capa (`schemas/layers/`) |
| 2 | Implementar un mecanismo de autocorrección que repare los fallos de validación sin intervención humana | Grafo de estado cíclico con nodo de ruteo condicional (`graph/`) |
| 3 | Determinar empíricamente qué motor de inferencia ofrece la mejor relación entre adherencia al esquema y costo | Comparativa automatizada de LLM (`benchmarks/`) |
| 4 | Contrastar la calidad del software generado por el pipeline MDA frente a la generación directa mediante un único prompt | Línea base y ejecutor de pruebas (`evaluation/`) |

## 3. El pipeline de transformación

El sistema implementa la cadena canónica de MDA, donde cada flecha es una
transformación validada y no un simple paso de datos:

```
Lenguaje Natural
      │  (requisitos informales de la PYME)
      ▼
    CIM  ── Modelo Computacional Independiente, en dos pasos (ADR-027)
      │     1. Requisitos aprobados: RF con criterios de aceptación, RNF (ISO 25010)
      │     2. Modelo del negocio sobre esa lista: glosario, actores, historias, reglas
      ▼
    PIM  ── Modelo Independiente de la Plataforma
      │     Entidades lógicas, relaciones, casos de uso abstractos
      ▼
    PSM  ── Modelo Específico de la Plataforma
      │     Tipos de datos reales, DDL, rutas. La pila VIENE DADA por configuración
      ▼
  CÓDIGO ── Transformación Model-to-Text
      │     Esqueleto determinista en plantillas Jinja2 + cuerpos del LLM
      ▼
  DOCKER ── Entorno de ejecución
            Construcción de la imagen, arranque y pruebas de integración
```

Las transiciones CIM → PIM → PSM son transformaciones **modelo a modelo**
(M2M): un artefacto JSON produce otro artefacto JSON de mayor especificidad.
La transición PSM → Código es una transformación **modelo a texto** (M2T), y es
deliberadamente la única que produce texto libre. La restricción es más fuerte de lo
que sugiere la palabra «plantillas»: el esqueleto del proyecto —modelos del ORM,
contratos, routers, DDL, configuración— se deriva del PSM de forma **determinista**,
sin intervención del modelo, porque todo ello es una función del artefacto de entrada.
El LLM escribe únicamente el cuerpo algorítmico de cada operación de dominio, que es
lo que ninguna plantilla puede deducir de unas precondiciones y postcondiciones. En la
ejecución de referencia, 34 de 44 archivos generados provienen solo de plantillas.

La pila tecnológica y el estilo arquitectónico **no son decisiones del modelo**: se
fijan por configuración antes de ejecutar, tanto porque en MDA la plataforma es un
parámetro del mapeo PIM → PSM como porque, siendo una salida del modelo, haría
incomparables las corridas de evaluación. Véase
[ADR-011](decisiones/ADR-011-pila-y-estilo-como-parametros-de-entrada.md).

## 4. Mecanismo de control: Micro-QA y Macro-QA

La validación opera en dos niveles con propósitos distintos:

**Micro-QA (por capa, síncrono).** La salida de cada agente se intercepta
contra su esquema Pydantic antes de pasar a la capa siguiente. Si la
validación falla, el mensaje de error de Pydantic —que indica exactamente qué
campo y qué restricción se incumplió— se reinyecta en el contexto del mismo
agente como retroalimentación de reparación. El nodo de ruteo condicional
devuelve el flujo al agente en lugar de avanzar:

```
[Agente de Capa] ──(genera JSON)──> [Esquema Pydantic]
       ▲                                   │
       │ (inyecta la excepción)            ├──(válido)──> [Capa siguiente]
       │                                   ▼
 [Router condicional] <───(falla)──── [Micro-QA]
```

Este bucle está acotado por `MAX_SELF_HEALING_ATTEMPTS`: sin una cota
superior, un modelo incapaz de satisfacer el esquema produciría un ciclo
infinito. Agotar los intentos no se considera un error del sistema sino un
resultado observable, registrado como estado `agotado` y contabilizado como
métrica del motor evaluado.

**El flujo es estrictamente unidireccional.** La autocorrección es *local*: el
bucle de cada capa vuelve a su propio generador y nunca a una capa anterior. Un
artefacto aprobado es inmutable. La razón es que el valor del enfoque MDA reside
precisamente en que cada capa recibe una entrada ya fijada; si una capa posterior
pudiera reabrir una anterior, el sistema dejaría de ser una cadena de
transformaciones verificadas y pasaría a ser una búsqueda global sobre todas las
capas a la vez, con un costo imposible de acotar. El argumento completo está en
[ADR-008](decisiones/ADR-008-unidireccionalidad-y-trazabilidad.md).

De ahí un tercer resultado posible, además de éxito y agotamiento: el estado
`defecto_origen`, cuando la incoherencia proviene del artefacto de entrada y no del
intento actual. El sistema no puede repararla sin retroceder, de modo que se detiene
y la reporta en lugar de rellenar el hueco por aproximación.

Y un cuarto, introducido con la capa de código: `defecto_configuracion`, cuando el
fallo está en el prototipo y no en el modelo ni en la entrada —una plantilla
defectuosa, una plataforma sin plantillas—. Distinguirlo importa porque un generador
determinista falla siempre igual: reintentarlo no repara nada, y contar esos rechazos
como fallos de adherencia al esquema atribuiría al motor de inferencia un defecto
propio, falseando la comparativa del Objetivo 3.

**El instrumento del Micro-QA cambia según el artefacto, no su posición en el grafo.**
En las tres capas de modelo es un esquema Pydantic; en la capa de código, donde el
artefacto es texto ejecutable y no tiene campos que restringir, es análisis sintáctico
y estructural con `ast`: que todo módulo compile, que cada tabla del PSM tenga su
clase, cada ruta su función decorada y cada operación del PIM su función de servicio
con la firma exacta que el PIM declaró. La comprobación es distinta; el mecanismo del
bucle, idéntico. Véase
[ADR-010](decisiones/ADR-010-m2t-hibrido-y-micro-qa-con-ast.md).

**Macro-QA (al final, asíncrono).** Una vez construido el contenedor, se
ejecutan análisis estático y pruebas funcionales. Coherentemente con lo anterior, un
fallo aquí **se reporta pero no retrocede** a las capas de modelado.

## 5. Alcance y delimitación

**Dentro del alcance.** Generación de servicios de backend con persistencia
relacional para dominios administrativos de PYMEs (facturación, inventario,
reservas, gestión de clientes), hasta el punto de un contenedor que arranca y
responde a sus endpoints.

**Fuera del alcance.** Generación de interfaces de usuario, despliegue en
infraestructura productiva, migración de sistemas heredados y dominios con
requisitos regulatorios o de seguridad crítica.

## 6. Métricas de evaluación

| Métrica | Definición operacional | Fuente de datos |
|---|---|---|
| Consistencia iterativa | Intentos de reparación consumidos por capa; tokens gastados en bucles fallidos | `runs.metrics.attempts`, `runs.metrics.token_usage` |
| Tasa de ejecución libre de errores | Proporción de ejecuciones cuyo contenedor construye y arranca en el primer o segundo intento | `runs.status`, `docker_report` |
| Mantenibilidad estática | Métricas de análisis estático sobre el código generado, contrastadas con la línea base | `evaluation/test_runner.py` |
| Integridad relacional | Proporción de la cadena historia → operación → ruta que se conserva íntegra, y violaciones de trazabilidad detectadas por capa | Campos `origen_cim` y `origen_pim` de `artifacts`; `validation_errors` |

Toda métrica se deriva de datos persistidos durante la ejecución, no de
observación manual: es lo que hace que los experimentos sean reproducibles y
auditables a posteriori (véase
[ADR-003](decisiones/ADR-003-persistencia-mongodb-atlas.md)).

## 7. Estado de avance

El desarrollo procedió por fases, cada una con su verificación empírica. Las
decisiones que dejaron están en los registros de `decisiones/`.
