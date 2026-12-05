# ADR-012 — La Macro-QA es una capa terminal que informa, no una puerta que repara

**Estado:** Aceptado, parcialmente superseded
**Fecha:** 21 de septiembre de 2026
**Fase:** 6

> **Nota de reemplazo (R2-F3b).** El [ADR-031](ADR-031-validacion-semantica.md) agrega
> a la capa un agente que traduce los criterios de aceptación a escenarios ejecutables, y
> un oráculo OCL que evalúa las postcondiciones del PIM en la base. La capa sigue siendo
> terminal y de informe, como decide este documento.

---

## Contexto

La capa de código de la Fase 5 produce un proyecto que compila y cuya estructura es
coherente con el PSM, pero ningún instrumento del pipeline había comprobado todavía que
ese proyecto **funcione**: que la imagen se construya, que el servicio arranque, que
PostgreSQL acepte su DDL o que un endpoint responda. Es el alcance de la Fase 6.

Al diseñarla aparece una tensión entre dos decisiones ya tomadas:

- Las cuatro capas anteriores tienen un bucle de autocorrección local, expresado como
  arista cíclica `<capa>_qa → <capa>_agente` ([ADR-007](ADR-007-bucle-como-arista-ciclica.md)).
  La simetría sugiere que la capa DOCKER tenga el suyo.
- Un servicio que no arranca por un error en un cuerpo de operación **sería reparable**
  reinvocando la capa de código. Pero eso es retroceder, y el
  [ADR-008](ADR-008-unidireccionalidad-y-trazabilidad.md) lo prohíbe en todo el
  pipeline: un artefacto aprobado es inmutable.

Además, lo que la capa DOCKER puede reparar *por sí misma* es casi nada. El Dockerfile y
el Compose se generan desde plantillas deterministas con valores fijos, de modo que
sus fallos son defectos del prototipo (el mismo razonamiento que llevó al
`CONFIG_DEFECT` de la Fase 5) y no material que un modelo pueda corregir.

## Decisión

**Primero: la capa DOCKER no tiene arista cíclica.** Es la primera capa terminal por
diseño. `LayerSpec` gana el atributo `reparable` (verdadero por defecto) y
`build_graph` omite la arista de reparación cuando es falso. La decisión de ruteo sigue
siendo `route_after_qa`, envuelta para que la rama `reparar` se trate como `abortar`.
Así `build_graph` no conoce ninguna capa concreta (invariante de la Fase 3) y el
diagrama exportado no muestra un ciclo que no existe.

**Segundo: el resultado es un informe, no una puerta.** El artefacto de la capa es un
`DockerReport` ([schemas/layers/docker.py](../../schemas/layers/docker.py)) con un
veredicto, un nivel alcanzado en una escala acumulativa de 0 a 4 y las métricas de las
sondas. Una ruta que responde 500 o un DDL rechazado **no** abortan la ejecución: esta
termina en `COMPLETED` y el informe registra hasta dónde llegó el sistema. Solo un
informe que no cumple su propio esquema, o una excepción inesperada de la Macro-QA, se
tratan como defecto del prototipo y terminan en `CONFIG_DEFECT`.

**Tercero: la escala de niveles se ejecuta en su propio orden.** (i) la imagen se
construye; (ii) el servicio arranca y `/health` responde; (iii) PostgreSQL acepta el
DDL; (iv) cada ruta del PSM responde con su `codigo_exito`. El servicio se levanta
*antes* de aplicar el DDL —no crea tablas al arrancar, de modo que no lo necesita—
para que un fallo de importación y un DDL inválido sean etapas distintas.

**Cuarto: PostgreSQL real y DDL explícito.** La base es un servicio `postgres:16-alpine`
en el Compose, no SQLite: el DDL que genera el PSM es de PostgreSQL y solo ese motor lo
valida de verdad. El DDL se aplica con `psql -v ON_ERROR_STOP=1 --single-transaction`,
enviado por la entrada estándar, y no como script de `docker-entrypoint-initdb.d`. Así
su resultado es una etapa con código de salida propio en lugar de un error enterrado en
el arranque del contenedor, y no depende de cómo Docker Desktop monte rutas de Windows.

**Quinto: Compose por la CLI; el SDK, para la disponibilidad.** El SDK `docker` fijado
desde la Fase 1 no gestiona proyectos de Compose. El ciclo de vida se controla con
`docker compose` como subproceso, a través de un ejecutor inyectable, y el SDK se usa
para comprobar que el daemon responde antes de construir.

**Sexto: limpieza garantizada y etiquetada.** Todo recurso creado lleva la etiqueta
`mda.run_id`. La limpieza (`compose down -v --remove-orphans --rmi local`) ocurre en el
`finally` de un gestor de contexto, y `limpiar_huerfanos()` recupera lo que un proceso
interrumpido a la fuerza pudiera dejar.

**Séptimo: la atribución es por ubicación.** Un 5xx o un arranque fallido se atribuyen
al modelo o a la plantilla según el `origen` (`mixto` o `plantilla`) del archivo del
marco más profundo del proyecto en la traza. Es el paralelo en ejecución de la
distinción `EXHAUSTED` / `CONFIG_DEFECT`.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Bucle local sobre los artefactos Docker** (Dockerfile, Compose, entorno) | Mantendría la simetría con las capas anteriores sin retroceder. Se descartó porque sería un bucle vacío: los artefactos Docker son deterministas y sin intervención del modelo, así que sus fallos son defectos del prototipo y reintentar no repara nada. Un bucle que por construcción nunca converge ensuciaría las métricas del Objetivo 1. |
| **Excepción al ADR-008 para esta capa** (reinvocar la capa de código ante un fallo de ejecución) | Defendible —el fallo aquí es de comportamiento, no de estructura—, pero debilita la propiedad más fuerte del prototipo: que la unidireccionalidad no tiene excepciones. Además convertiría la Macro-QA en una puerta y le quitaría su valor como instrumento de medición para la Fase 9. |
| **Paso posterior fuera del grafo** (un script tras `COMPLETED`) | Más simple, pero rompe la regla de que la topología se deriva del registro, y la Macro-QA no aparecería en la bitácora ni en el streaming de la Fase 7. |
| **SQLite dentro del contenedor** | Mucho más rápido, pero no valida el mismo DDL (tipos, `CHECK`, `SERIAL`, claves foráneas). El nivel (iii) dejaría de medir lo que dice medir. |
| **DDL como script de inicialización del contenedor** | Es la vía idiomática de la imagen de PostgreSQL. Se descartó porque un DDL inválido hace que el contenedor de la base termine con un error solo visible en su log, indistinguible a primera vista de un fallo del entorno. |
| **Controlar Compose con una biblioteca de terceros** | Añadiría una dependencia no fijada a la reproducibilidad para envolver una CLI que Docker Desktop ya instala. |

## Consecuencias

**Favorables.**
- El ADR-008 se mantiene sin excepciones.
- La Fase 9 dispone de una medida de calidad del código generado, comparable entre
  ejecuciones: nivel alcanzado, tasa de conformidad y 5xx atribuidos al modelo.
- La suite sigue corriendo sin Docker: con `run_id` vacío la capa emite un informe
  `omitido` y no toca el sistema. Las pruebas contra Docker real se activan con
  `RUN_DOCKER_TESTS=1`.
- La primera ejecución real encontró un defecto propio: la plantilla del DDL declaraba
  las claves foráneas dentro de cada `CREATE TABLE`, y PostgreSQL rechazaba un PSM que
  no enumerara las tablas en orden topológico. Se registra en la bitácora de la Fase 6.

**Adversas y su mitigación.**
- *Un fallo trivial en un cuerpo de operación queda sin corregir.* Es el precio de la
  unidireccionalidad y se asume: el informe lo registra y lo atribuye.
- *La Fase 6 no aporta datos al Objetivo 1*, porque no hay bucle que medir. Su aporte
  es al Objetivo 4.
- *La atribución por ubicación no es atribución por responsabilidad.* Un cuerpo que
  devuelve un diccionario incompleto hace fallar al router de plantilla, y el fallo se
  atribuye a la plantilla. El informe conserva la excepción para el análisis manual.
- *Un 4xx es ambiguo*: puede ser una precondición bien aplicada a datos sintéticos, un
  recurso inexistente o la limitación conocida de los `GET` con cuerpo. Se clasifica
  aparte de los 5xx y no se imputa al modelo.
- *La capa DOCKER tarda minutos* (construir la imagen, descargar PostgreSQL). Se puede
  desactivar con `ENABLE_MACRO_QA=false`, que retira la capa del registro.

## Relación con los objetivos de la tesis

- **Objetivo 4** (contraste con generación directa): la Macro-QA es el instrumento que
  mide si el código funciona, y puede aplicarse igual a la salida de la línea base.
- **Objetivo 2** (self-healing): delimita dónde termina el mecanismo. La
  autocorrección es estructural y local; la verificación de comportamiento informa.
- **Objetivo 3** (selección del motor): la atribución separa los fallos del motor de
  los del prototipo, igual que `CONFIG_DEFECT` en la Fase 5.
