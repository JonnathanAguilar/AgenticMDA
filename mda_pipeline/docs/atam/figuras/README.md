# Figuras para la revisión experta del ATAM

Tres vistas de la arquitectura de Agentic MDA, verificadas contra el código de la plataforma
evaluada. Las dos primeras son las Figuras 4.1 y 4.7 del manuscrito, cuyas fuentes TikZ forman
parte del manuscrito y no de este repositorio. La tercera solo se usa en la revisión experta y su
fuente está en esta carpeta.

| Archivo | Tipo de vista | Fuente editable |
|---|---|---|
| `fig4-1_arquitectura_niveles.{svg,png}` | Comportamiento: capas sobre los niveles de MDA | Manuscrito, Figura 4.1 |
| `fig4-7_grafo_capa.{svg,png}` | Comportamiento: grafo que se repite en cada capa | Manuscrito, Figura 4.7 |
| `vista_componentes.{svg,png}` | Estructura: componentes y conectores | `vista_componentes.tex` (con `estilo.tex`, el estilo de figuras del manuscrito) |

Para la vista 3, ejecutar `xelatex vista_componentes.tex` en esta carpeta. Las
exportaciones se hacen con `pdftocairo -svg` y `pdftoppm -png -r 300`.

## Descripción de cada figura (para el documento de evaluación)

**Figura 1. Capas de Agentic MDA sobre los niveles de MDA.** Muestra cómo la descripción del
negocio que hace el dueño de la pyme recorre los requisitos, el CIM, el PIM con sus marcas
opcionales (ARQ y Patrones), el PSM, el código y la Macro‑QA. El color distingue lo que escribe
un modelo de lenguaje de lo que se obtiene con transformaciones deterministas. Hace visibles la
separación por niveles, el Micro‑QA al que se somete cada capa, la reparación acotada a tres
intentos, la revisión humana opcional entre capas y la verificación final contra los criterios
de aceptación del dueño. Esta última es la única que vuelve atrás, y solo con los cuerpos que
escribió el modelo.

**Figura 2. Grafo de ejecución de una capa.** Detalla las transiciones de una capa: el candidato
siempre pasa por el Micro‑QA. Si es válido, sigue a la revisión humana, o directo a la capa
siguiente cuando la revisión no está activada. Si es
inválido y quedan intentos, vuelve al agente con el error. Si es inválido y no quedan intentos, la
ejecución se aborta con su motivo. La revisión puede aprobar, editar (la edición se valida con
el mismo Micro‑QA) o pedir una regeneración que no consume intentos. El estado de cada nodo se
guarda en MongoDB Atlas, lo que permite pausar la revisión y reconstruir la ejecución después.

**Figura 3. Componentes y conectores.** Presenta la estructura que soporta el comportamiento de
las figuras anteriores: la interfaz y la API, el orquestador, los agentes y su adaptador
multiproveedor, los metamodelos que actúan como Micro‑QA, las transformaciones M2M y M2T, la
Macro‑QA y la persistencia, con los sistemas externos de los que dependen. Permite examinar los
escenarios de uso de recursos (proveedores de LLM), analizabilidad (eventos y persistencia),
adaptabilidad (plantillas por pila) y coexistencia (gestor de ejecuciones y un proyecto de
Docker por ejecución).

Las figuras hacen visibles las decisiones; no demuestran que un atributo de calidad se cumpla.

## Diagnóstico de las versiones anteriores

| # | Figura | Qué decía | Qué hace el código | Corrección aplicada |
|---|---|---|---|---|
| 1 | 4.1 y 4.7 | «hasta 3» reintentos | La cota de 3 incluye la generación inicial: 1 generación y 2 reparaciones (`graph/router.py`, `tests/test_router.py`) | «hasta 3 intentos (1 generación y 2 reparaciones)» |
| 2 | 4.1 | Macro‑QA sin LLM | El plan de aceptación lo escribe un LLM (`agents/qa_agent.py`, `aceptacion_agent.py`) | Marca naranja «plan: LLM» |
| 3 | 4.1 | Código «plantillas, OCL y LLM» sin distinción | Solo los cuerpos no derivables vienen del LLM | Marca naranja «cuerpos: LLM» |
| 4 | 4.1 | Sin entradas del dueño | La descripción alimenta Requisitos y los criterios alimentan la Macro‑QA | Entradas explícitas del dueño |
| 5 | 4.1 | Sin revisión entre Código y Macro‑QA | El CODE es revisable; DOCKER no (`graph/pipeline.py`) | Círculo agregado |
| 6 | 4.1 | «reparación en ejecución (hasta 2)» sin alcance | 1 ronda inicial y hasta 2 rondas que devuelven al CODE solo cuerpos de origen LLM (`services/reparacion_en_ejecucion.py`) | Rótulo con su alcance |
| 7 | 4.1 | Leyenda «capa… que los experimentos omiten (el estilo se fija por capas)» | ARQ y PATRONES existen y son opcionales (`omitir_arq`, `omitir_patrones`) | «capa opcional, omitida en los experimentos» |
| 8 | 4.1 | Sin terminación | Nodo `abortar` con clasificación (`graph/pipeline.py`) | Clave de leyenda para el aborto |
| 9 | 4.7 | Revisión solo con «regenerar» | Aprobar, editar (validada con el Micro‑QA) o regenerar sin consumir intentos (`graph/revision.py`) | Las tres decisiones en el nodo y en las aristas |
| 10 | 4.7 | «cota agotada» → «agotado o defecto» | Clases agotado, defecto de origen y defecto de configuración | «inválido, sin intentos» → aborto con motivo y clase |
| 11 | 4.7 | Reparación aplicable a toda capa | El PSM y DOCKER no se reparan: un fallo aborta | «(solo capas con LLM)» |
| 12 | 4.7 | Estado compartido sin responsabilidades | Checkpointer `MongoDBSaver` para el estado del grafo; `runs` y `events` para artefactos y bitácora | Dos cajas con su responsabilidad |
| 13 | Cap. 4 | «Ninguna arista vuelve a una capa anterior» | La Macro‑QA vuelve al CODE (`docker_qa → code_agente`) | Texto, pie y NR‑2 corregidos |

Se verificó para la vista 3: cada Macro‑QA usa su propio proyecto de Compose (`mda-<run_id>`,
`services/m2t_filtros.py::nombre_proyecto_compose`) con puertos efímeros en loopback (plantilla
`docker-compose.yml.jinja2`), y la API limita las ejecuciones simultáneas con
`max_concurrent_runs` (1 por defecto, `config/settings.py`).

## Revisión final de precisión y presentación

| Figura | Cambio | Justificación en el código |
|---|---|---|
| 1 | Encabezado «Requisitos y CIM» | Las dos capas son independientes de la computación |
| 1 | PIM: «3 candidatos por intento» | `candidatos_pim=3`: en cada intento se generan 3 en paralelo y se elige uno (`graph/nodes.py::_ronda_de_candidatos`). No es la cota de intentos |
| 1 | Leyenda del aborto con sus tres clases y «la Macro‑QA no aborta» | `clasificar_aborto` (agotado, defecto de origen, defecto de configuración). El informe de la Macro‑QA no es una compuerta |
| 2 | La reparación, el aborto y el paso directo van por caminos separados (izquierda, centro y abajo) | Ya no hay superposición |
| 2 | Arista explícita «válido, sin revisión activada: pasa directo» | Con `revision_humana` apagada no existe el nodo de revisión (`graph/pipeline.py`) |
| 2 | Lazo de edición: «se valida con el Micro‑QA; si falla, vuelve con el error» | `validar_edicion` usa el mismo esquema; si falla, el nodo vuelve a interrumpir con los errores (`graph/revision.py`) |
| 3 | Columnas reordenadas (M2M, Metamodelos, Agentes, Macro‑QA, M2T) | Todas las dependencias entre vecinos quedan cortas; desaparece el conector largo de la Macro‑QA |
| 3 | Leyenda: «invoca un LLM», «no invoca un LLM», «interfaz de usuario» y «sistema externo» | Solo `agents/` llama al modelo; la Macro‑QA lo hace a través del agente de aceptación |
| 3 | Etiquetas de conectores: «valida», «pide el plan», «genera y escribe», «pide el cliente», «registra y lee» | `validate_candidate`, `aceptacion_agent.planificar`, render y `escribir_en_disco`, `llm_factory`, `registrar_ejecucion` y lectura de eventos para SSE |
| 3 | `max_concurrent_runs`: hasta N a la vez (1 por defecto), 429 sin cupo, una ejecución en pausa no ocupa cupo | `api/ejecuciones.py` (`CapacidadAgotada`, `_correr`), `api/routes.py` |
| 3 | EA‑9 también en Agentes | El motor multiproveedor y los prompts versionados se usan desde `agents/` |

Se conservó «Requisitos y CIM» aunque el nivel MDA sea el CIM, porque las franjas agrupan capas
del pipeline. EA‑10 (entradas congeladas con SHA‑256) no aparece en ninguna figura porque es una
decisión del procedimiento de medición, no un componente.

## Correspondencia con los enfoques del Cap. 4

| Decisión | Enfoque del Cap. 4 | Dónde se ve |
|---|---|---|
| Separación por niveles de abstracción | EA‑2 | Franjas de la Figura 1 |
| Validación intermedia con Micro‑QA | EA‑3 | Barra de la Figura 1, nodo de la Figura 2, `schemas/` en la Figura 3 |
| Reparación controlada | EA‑4 | Reintentos de las Figuras 1 y 2 |
| Transformaciones deterministas | EA‑1, EA‑6 | Colores de la Figura 1; componentes M2M y M2T de la Figura 3 |
| Supervisión humana opcional | Táctica de ESC‑05 | Círculos de la Figura 1, nodo de la Figura 2 |
| Verificación con Macro‑QA | EA‑7 | Caja de la Figura 1 y componente de la Figura 3 |
