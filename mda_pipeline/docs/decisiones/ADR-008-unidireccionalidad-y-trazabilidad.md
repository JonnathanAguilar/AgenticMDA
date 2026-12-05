# ADR-008 — Pipeline unidireccional y trazabilidad entre capas

**Estado:** Aceptado
**Fecha:** 21 de septiembre de 2026
**Fase:** 4

---

## Contexto

Con la incorporación de las capas PIM y PSM aparece por primera vez la posibilidad de
que una capa contradiga a su predecesora. Hasta la Fase 3 el CIM solo podía ser
incoherente consigo mismo; desde el PIM, el sistema puede inventar una entidad que
el glosario no declara, o perder una historia de usuario en la formalización.

Esto plantea la pregunta de diseño central de la fase: **¿qué hace el sistema cuando
detecta que la incoherencia proviene de la capa anterior?**

El `README` del proyecto sugiere una respuesta en cascada: «el reporte de error
volverá en cascada al agente de código o de diseño PSM». Llevada al límite, esa idea
implica que un fallo en el PIM podría devolver el flujo al CIM para regenerarlo.

## Decisión

### Primero: el pipeline es estrictamente unidireccional

**No existe retroceso automático entre capas.** La autocorrección es local y acotada:
la única arista cíclica de cada capa va de su Micro-QA a su propio nodo generador.

El fundamento es que el retroceso automático destruiría la propiedad que hace valioso
el enfoque MDA. La tesis sostiene que descomponer la generación en capas validadas
reduce progresivamente el espacio de decisión del modelo, porque **cada capa recibe
una entrada ya fijada**. Si una capa posterior pudiera reabrir una anterior, esa
entrada dejaría de estar fijada: el CIM se convertiría en una variable más del bucle,
y el sistema pasaría de ser una cadena de transformaciones verificadas a una búsqueda
global sobre todas las capas a la vez.

Consecuencias concretas, todas verificadas por pruebas:

| Propiedad | Verificación |
|---|---|
| Ninguna arista retrocede a una capa anterior | Recorrido de la topología comprobando el orden |
| Un artefacto aprobado es inmutable | El estado final contiene el artefacto exacto aprobado |
| Repararse no reejecuta las capas anteriores | Conteo de invocaciones por capa |

Hay además un argumento de método: un sistema con retroceso global tiene un espacio
de estados mucho mayor y un costo en tokens difícil de acotar, lo que haría las
métricas del Objetivo 1 mucho menos interpretables. Con reparación local, el costo
máximo de una ejecución es acotado y calculable: capas × cota de intentos.

### Segundo: la validación cruzada se hace por contexto de solo lectura

Los validadores cruzados necesitan ver el artefacto de la capa anterior. Se resuelve
con el contexto de validación de Pydantic v2: `LayerSpec.build_context(state)`
construye el contexto y el nodo Micro-QA lo pasa a `model_validate()`.

Lo decisivo es que **el contexto es de solo lectura**. El validador consulta el CIM y
nunca lo modifica. Esto convierte la unidireccionalidad en una propiedad del código y
no solo de la topología: incluso un validador mal escrito no tendría forma de
alterar la capa anterior.

La alternativa —validar en el nodo, fuera del esquema— se descartó porque repartiría
la validación entre dos lugares, y el esquema dejaría de ser la definición completa
de lo que la capa considera válido.

### Tercero: trazabilidad hacia atrás, con totalidad selectiva

La regla general es **hacia atrás**: cada elemento de una capa debe rastrearse hasta
la anterior, pero no todo elemento de la capa anterior tiene que aparecer en la
siguiente.

El fundamento es que las capas no son isomorfas. Un término del glosario puede ser un
atributo (`vat`, `unit_price`) o un concepto sin estado propio; exigir que todo
término se convierta en entidad generaría entidades artificiales, es decir, empeoraría
el modelo en nombre de la trazabilidad.

Hay tres excepciones donde **sí se exige totalidad**, y cada una tiene su razón:

| Frontera | Regla total | Por qué |
|---|---|---|
| CIM → PIM | Toda historia tiene ≥1 operación | El CIM contiene la intención de comportamiento del negocio: perder una historia es perder un requisito |
| PIM → PSM | Toda entidad tiene ≥1 tabla | Una entidad lógica sin materializar es un dato que el sistema no podrá almacenar |
| PIM → PSM | Toda operación tiene ≥1 ruta | Una operación sin ruta es comportamiento que el sistema no podrá ejecutar |

En los tres casos es «al menos una» y no «exactamente una»: una historia puede
originar varias operaciones (reprogramar y cancelar una cita provienen de la misma
necesidad), y una relación muchos-a-muchos requiere tabla intermedia.

### Cuarto: asimetría en la declaración de procedencia

Las **entidades no llevan** campo `origen_cim`; su `identificador` debe ser el del
glosario. Las **operaciones sí lo llevan**.

Puede parecer una inconsistencia, y tiene una razón: el nombre canónico se fijó en el
CIM y no se redefine, de modo que el identificador de la entidad *ya es* la
declaración de procedencia y un campo aparte sería redundante. El identificador de una
operación (`OP-01`), en cambio, es necesariamente nuevo y no puede coincidir con el de
la historia (`HU-01`), así que la procedencia debe declararse explícitamente.

### Quinto: el defecto de origen, clasificado al agotar la cota

Si el pipeline no retrocede, ¿qué ocurre cuando la incoherencia sí está en la
entrada? Por ejemplo, una historia de usuario que no admite formalizarse como
operación.

Se añade `RunStatus.SOURCE_DEFECT`, distinto de `EXHAUSTED`:

| Estado | Diagnóstico |
|---|---|
| `EXHAUSTED` | El modelo no logra producir un artefacto válido. El problema está en el motor |
| `SOURCE_DEFECT` | El artefacto de entrada no admite la transformación. El problema está aguas arriba |

La clasificación se hace **al agotar la cota** y no en la primera detección. El motivo
es que en el primer intento una historia ausente es indistinguible de un olvido del
modelo, y un olvido sí es reparable: detener de inmediato descartaría ejecuciones que
el segundo intento habría completado. Solo la persistencia del mismo motivo tras
agotar los reintentos permite atribuirlo a la entrada.

La detección se implementa marcando el mensaje del validador de totalidad con
`MARCA_DEFECTO_ORIGEN`, que el nodo terminal inspecciona. Es una solución simple y
verificable, aunque acopla el grafo a una constante del esquema.

El sistema entonces **se detiene y lo reporta**. No fabrica la operación por
aproximación, que sería precisamente la alucinación estructural que el trabajo busca
evitar: rellenar un hueco con algo plausible en lugar de reconocer que no se puede
derivar.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Retroceso automático PIM → CIM** | Destruye la propiedad central del enfoque: si una capa posterior puede reabrir una anterior, la entrada deja de estar fijada y el sistema pasa de una cadena de transformaciones verificadas a una búsqueda global. Además, el espacio de estados y el costo en tokens dejarían de ser acotables, degradando las métricas del Objetivo 1. |
| **Retroceso con cota global** | Acotaría el costo, pero mantiene el problema conceptual y añade una segunda cota que interactúa con la local de forma difícil de razonar y de explicar en la tesis. |
| **Trazabilidad bidireccional total** | Exigir que todo término del glosario se vuelva entidad rechazaría modelos correctos y forzaría entidades artificiales. La trazabilidad mejoraría en apariencia y el modelo empeoraría en realidad. |
| **Sin reglas de totalidad** | Más permisivo, pero permitiría perder silenciosamente una historia de usuario, es decir, un requisito del negocio. Es justamente el defecto que el trabajo pretende detectar. |
| **Validar la coherencia cruzada en el nodo**, fuera del esquema | Repartiría la validación entre dos lugares y el esquema dejaría de ser la definición completa de lo válido para la capa. |
| **Detener en la primera historia huérfana** | Más fiel a «no se aproxima la operación», pero descartaría ejecuciones donde el modelo solo olvidó una historia y la habría recuperado al segundo intento. |
| **Tratar el defecto de origen como `EXHAUSTED`** | Más simple, pero pierde la distinción entre «el modelo no converge» y «la entrada es defectuosa», que son diagnósticos distintos y ambos relevantes para la tesis. |

## Consecuencias

**Favorables.**
- El costo máximo de una ejecución es acotado y calculable: capas × cota de intentos.
  Sin ello, las métricas del Objetivo 1 serían mucho menos interpretables.
- La unidireccionalidad es verificable de tres formas independientes: la topología del
  grafo, la inmutabilidad de los artefactos y el conteo de invocaciones por capa.
- La cadena historia → operación → ruta quedó recorrible en ejecuciones reales, lo que
  constituye evidencia directa de la integridad relacional que el trabajo mide.
- Un fallo intermedio conserva los artefactos ya aprobados, de modo que el resultado
  parcial sigue siendo analizable.
- `SOURCE_DEFECT` aporta un diagnóstico que un sistema con retroceso no podría dar:
  señala *dónde* está el problema en lugar de reintentar indefinidamente.

**Adversas y su mitigación.**
- *Un CIM defectuoso condena la ejecución completa.* Es el costo aceptado de la
  decisión, y se mitiga informando con precisión mediante `SOURCE_DEFECT` en lugar de
  fallar de forma opaca. La corrección queda en manos del operador, que puede reejecutar
  el pipeline desde el principio.
- *La totalidad se verifica por frontera, no globalmente.* La cadena completa se
  garantiza por transitividad, de modo que ningún validador la comprueba de extremo a
  extremo. Lo cubre una prueba de integración, no el Micro-QA.
- *El grafo queda acoplado a `MARCA_DEFECTO_ORIGEN`*, una constante del esquema PIM. Es
  un acoplamiento débil y explícito; una alternativa más limpia sería un tipo de error
  propio, que se consideró desproporcionado para un único caso.
- *`SOURCE_DEFECT` no se ha observado con el LLM real.* La mecánica está verificada con
  dobles, pero no hay evidencia de que un CIM real lo produzca. Debe declararse así al
  presentarlo.
- *El `README` describe una cascada que esta decisión descarta.* La divergencia es
  deliberada y queda registrada aquí; afecta también al Macro-QA de la Fase 6, que
  tendrá que reportar sin retroceder.

## Relación con los objetivos de la tesis

- **Objetivo 1** (contratos estrictos): las reglas cruzadas son el primer instrumento
  que mide la coherencia *entre* capas, y no solo dentro de una.
- **Objetivo 2** (autocorrección): la unidireccionalidad delimita el alcance del
  mecanismo —local y acotado— y hace su costo calculable.
- **Objetivo 3** (comparativa de motores): el número de violaciones de trazabilidad por
  motor es una medida directa de su tendencia a la alucinación estructural, y más
  exigente que la coherencia interna de una sola capa.
- **Objetivo 4** (contraste con la línea base): la cadena historia → operación → ruta es
  precisamente lo que una generación directa de un solo prompt no puede garantizar, de
  modo que es la comparación más informativa del trabajo.
