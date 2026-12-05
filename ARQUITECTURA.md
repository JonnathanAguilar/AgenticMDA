# Agentic MDA: arquitectura

> Mapa de los componentes del prototipo y de cómo se relacionan. Los diagramas están en Mermaid,
> que GitHub dibuja directamente.

---

## 1. Qué hace el sistema, en una frase

Recibe los requisitos de un pequeño comercio escritos en español y, a través de una cadena de modelos (**MDA**:
CIM → PIM → PSM → código), genera un sistema de gestión comercial completo: inventario, compras y ventas. El
sistema generado incluye una API FastAPI con PostgreSQL, un frontend web, login por roles y `docker-compose`. Lo
valida ejecutándolo en Docker y deja el proyecto listo en `mda_proyectos/`.

El LLM interviene **solo en los puntos de decisión**: entender el negocio, modelarlo y escribir el código que el
modelo no permite derivar. Todo lo demás son transformaciones deterministas con plantillas.

---

## 2. Vista general de los componentes

![Componentes y conectores de Agentic MDA](mda_pipeline/docs/atam/figuras/vista_componentes.svg)

Fuente editable: [mda_pipeline/docs/atam/figuras/](mda_pipeline/docs/atam/figuras/README.md).

| Pieza | Tecnología | Para qué |
|---|---|---|
| `mda_ui/` | Next.js 16, React 19, TanStack Query | Lanzar y seguir ejecuciones en vivo, revisar y editar cada capa, conversar por el chat, gestionar prompts, corpus y referencias |
| `mda_pipeline/` | Python 3.12, FastAPI, LangGraph, Pydantic, Jinja2 | El pipeline MDA: agentes, grafo, transformaciones, Micro-QA y Macro-QA |
| MongoDB Atlas | base `agentic_mda` | Ejecuciones, bitácora de eventos, prompts versionados, corpus, checkpoints del grafo |
| DeepSeek (`deepseek-flash`) | vía `config/llm_factory.py` | Motor por defecto; se puede asignar otro modelo por capa (ADR-023) |
| Docker | `docker compose` | La Macro-QA levanta el sistema generado y lo prueba |
| `mda_proyectos/` | carpeta local | Entrega final: cada proyecto, listo para `docker compose up --build` |

---

## 3. El pipeline: capas y flujo

### 3.1 Las capas

| # | Capa | ¿LLM? | Entrada → salida | Quién la produce | Contrato (Micro-QA) |
|---|---|---|---|---|---|
| 1 | **REQUISITOS** | Sí | texto del negocio → lista de requisitos funcionales y no funcionales, más dudas | `agents/requisitos_agent.py` | `schemas/layers/requisitos.py` |
| 2 | **CIM** | Sí | requisitos aprobados → glosario, actores, historias (con `otros_actores`), reglas | `agents/cim_agent.py` | `schemas/layers/cim.py` |
| 3 | **PIM** | Sí | CIM → entidades, relaciones, operaciones con OCL (pre, post, invariantes) | `agents/pim_agent.py` | `schemas/layers/pim.py` (el más estricto) |
| 4 | ARQ | Sí (*desactivada en el lote de verificación y en la selección principal*) | PIM → estilo (por capas o hexagonal) | `agents/arq_agent.py` | `schemas/layers/arquitectura.py` |
| 5 | PATRONES | Sí (*desactivada en el lote de verificación y en la selección principal*) | PIM → dónde aplicar Strategy (marca sobre el PIM) | `agents/patrones_agent.py` | `schemas/layers/patrones.py` |
| 6 | **PSM** | **No** | PIM + marcas de estilo y patrones → tablas, restricciones, rutas REST | `services/transformaciones/pim_a_psm.py` | `schemas/layers/psm.py` |
| 7 | **CODE** | Parcial | PSM + PIM → proyecto completo (plantillas, cuerpos derivados y cuerpos del LLM) | `agents/code_agent.py` + `services/m2t_service.py` | `schemas/layers/code.py` (con `ast`) |
| 8 | **DOCKER** | Solo la aceptación | código → informe de la Macro-QA | `agents/qa_agent.py` + `agents/aceptacion_agent.py` | `schemas/layers/docker.py` |

Configuración del lote de verificación y de la selección principal de modelos (en la evaluación con casos reales ambas capas se usan): `OMITIR_ARQ=true` y `OMITIR_PATRONES=true`, con estilo fijo por capas (ver
`docs/alcance.md`).

### 3.2 Flujo completo con los bucles de autocorrección

```mermaid
flowchart TD
    NL[/Requisitos en lenguaje natural/] --> REQ

    subgraph CIM_["CIM (dos pasos)"]
        REQ[REQUISITOS<br/>agente LLM] --> QR{Micro-QA}
        QR -- rechaza --> REQ
        QR -- aprueba --> HR{{Revisión humana<br/>+ chat}}
        HR --> CIM[CIM<br/>agente LLM]
        CIM --> QC{Micro-QA}
        QC -- rechaza --> CIM
        QC -- aprueba --> HC{{Revisión humana<br/>+ chat · quién puede qué}}
    end

    HC --> PIM[PIM<br/>agente LLM]
    PIM --> QP{Micro-QA<br/>OCL · trazabilidad al CIM<br/>contratos cumplibles · sin roles}
    QP -- rechaza --> PIM
    QP -- aprueba --> HP{{Revisión humana}}

    HP -. ARQ y PATRONES<br/>omitidas en experimentos .-> PSM
    HP --> PSM[PSM<br/>transformación determinista]
    PSM --> QS{Micro-QA}
    QS --> CODE

    subgraph CODE_["CODE"]
        CODE[Esqueleto por plantillas<br/>+ cuerpos derivados del OCL<br/>+ cuerpos del LLM solo donde hace falta]
        CODE --> QK{Micro-QA con ast}
        QK -- rechaza: pide solo<br/>las operaciones que fallaron --> CODE
    end

    QK -- aprueba --> SAVE[(generated/run_id<br/>+ mda_proyectos/dominio-id)]
    SAVE --> DOCKER[DOCKER · Macro-QA<br/>construir · levantar · DDL<br/>sondas · permisos · aceptación · frontend]
    DOCKER --> FIN([Informe: nivel 0-4<br/>tasa real de rutas conformes])

    QR & QC & QP & QK -. agota 3 intentos .-> AB([Ejecución agotada])
```

- **Bucle de autocorrección:** cada capa con LLM pasa por su Micro-QA, que es un esquema Pydantic con
  validadores. Si este la rechaza, el agente repara viendo su respuesta rechazada y el error (ADR-028), hasta 3
  intentos. En el CODE solo se vuelven a pedir los cuerpos que fallaron; los demás se conservan (ADR-034).
- **Revisión humana**, cuando la ejecución se lanza con ese modo (ADR-019): el grafo se suspende tras cada capa.
  El usuario aprueba, edita o pide regenerar. En REQUISITOS y CIM, en lugar de «Pedir cambios» hay un **chat**
  (ADR-035) que propone el artefacto corregido, ya validado.
- **Ejecución desde un CIM aprobado:** arranca en el PIM con el mismo CIM. La huella SHA-256 del CIM queda en la
  metadata, para que los experimentos partan todos de la misma entrada.

### 3.3 Dentro de la capa CODE: qué es determinista y qué no

```mermaid
flowchart LR
    PSM[(PSM)] --> M2T
    PIM[(PIM)] --> DER
    CIM[(CIM)] --> PERM

    subgraph Determinista
        M2T[m2t_service<br/>render_esqueleto] --> ESQ[Modelos ORM · esquemas<br/>routers · main · SQL<br/>seguridad.py · frontend]
        DER[transformaciones/cuerpos.py<br/>OCL → Python] --> CD[Cuerpos derivados<br/>origen plantilla u ocl]
        PERM[transformaciones/permisos.py] --> ESQ
        DET[transformaciones/detalle.py<br/>contrato de las líneas] --> ESQ
        DET --> DER
    end

    subgraph LLM
        LL[code_agent<br/>solo las operaciones<br/>que no se derivan] --> CL[Cuerpos del LLM]
    end

    DER -- lo que no traduce --> LL
    ESQ & CD & CL --> ENS[ensamblar] --> QK{Micro-QA ast}
```

En las corridas recientes, la mayoría de los cuerpos salen de plantilla o se derivan del OCL. El LLM escribe sobre
todo informes agrupados y acciones con lógica que el PIM no formalizó. Cada cuerpo registra su `origen`
(`plantilla`, `ocl` o `llm`), y la Macro-QA atribuye cada 5xx a su origen.

### 3.4 La Macro-QA (capa DOCKER)

```mermaid
sequenceDiagram
    participant G as Grafo
    participant Q as qa_agent
    participant D as Docker
    participant A as App generada
    participant L as LLM (aceptación)
    G->>Q: código aprobado
    Q->>D: construir imagen · levantar Postgres · levantar app
    Q->>D: aplicar sql/schema.sql (etapa DDL)
    Q->>A: POST /auth/login (un token por rol)
    loop por cada ruta del PSM, en orden topológico por FK
        Q->>A: sonda negativa con un rol sin permiso (espera 403)
        Q->>A: sonda con un rol permitido y datos que cumplen las invariantes
        A-->>Q: código HTTP + cuerpo
        Q->>Q: clasificar: conforme · rechazo de regla trazado al PIM<br/>· rechazo no trazable · 5xx (modelo, derivado o plantilla) · sin dependencia
        Q->>A: oráculo OCL: ¿se cumplieron las postcondiciones en la base?
    end
    Q->>L: criterios de aceptación de las historias → escenarios
    Q->>A: ejecutar escenarios con la base limpia
    Q->>D: levantar el frontend (nginx) y comprobarlo
    Q->>D: limpiar contenedores y volúmenes
    Q-->>G: informe: nivel 0-4, tasa real, permisos, aceptación
```

**Escala de niveles:** 0 sin imagen, 1 no arranca, 2 DDL rechazado, 3 evaluado con rutas no conformes, 4 todas
conformes.
**Métrica principal (ADR-032): tasa real** = rutas conformes / rutas del PSM. Un 422 solo cuenta como «rechazo de
regla» si se traza a una invariante, precondición o identificador del PIM.

---

## 4. Patrones del alcance y cómo se resuelven

| Patrón | Qué es | Cómo se genera hoy |
|---|---|---|
| **P1** Maestras | Altas, consultas y modificaciones de producto, proveedor, cliente | Plantillas CRUD (`cuerpos.py`, origen `plantilla`) |
| **P2** Cabecera–detalle | Venta o compra con líneas | Contrato de la línea (`detalle.py`) + cuerpo derivado con efecto en el stock por línea (ADR-033) |
| **P3** Movimientos con stock | Entradas, salidas, mermas | Postcondiciones `@pre` traducidas; F10 exige la precondición de stock |
| **P4** Roles | Dueño, cajero, bodeguero… | Roles = actores del CIM; plantilla de login, token y 403 (ADR-036) |
| **P5** Informes | Totales, conteos y listados con filtros | Informe global derivado (`sum`, `size`); campos de entidades relacionadas; contratos verificados (ADR-037) |

---

## 5. Estructura del repositorio

```
agentic-mda/
├── mda_pipeline/          el pipeline (backend)
├── mda_ui/                la interfaz de control (frontend del investigador)
├── evaluacion/            herramientas y corridas de la evaluación citadas en el manuscrito
├── mda_proyectos/         los proyectos generados, listos para usar (se crea al ejecutar; no versionado)
├── mda_generated/         carpeta de trabajo de cada ejecución (se crea al ejecutar; no versionado)
├── ARQUITECTURA.md        este documento
└── README.md
```

### 5.1 `mda_pipeline/` — el backend

```
mda_pipeline/
├── agents/        agentes: hablan con el LLM y producen el candidato de su capa
├── api/           servidor FastAPI: REST + SSE, ejecuciones en segundo plano
├── graph/         grafo LangGraph: nodos, ruteo, revisión humana, checkpointer
├── schemas/       contratos Pydantic de cada capa (= el Micro-QA) y estado del grafo
├── services/      transformaciones deterministas, M2T, Docker, persistencia
├── templates/     plantillas Jinja2 del código generado y el frontend compilado
├── frontend_base/ código fuente del frontend genérico de los sistemas generados
├── config/        settings, fábrica de LLM, logging
├── prompts/       respaldo.json: copia de los prompts versionados en Atlas
├── corpus/casos/  casos de evaluación: texto.md + aceptacion.json (+ aclaraciones.json) por caso
├── benchmarks/    evaluación: mutaciones (OE1), ensayos por agente (OE2, OE3), referencias
├── scripts/       utilidades de línea de comandos
├── tests/         pytest (~1780 pruebas)
└── docs/          ADR, alcance, conformidad con MDA, ATAM, diagramas
```

#### `agents/` — los agentes

| Archivo | Qué hace |
|---|---|
| `base.py` | Infraestructura común: `invoke_once` (una llamada con salida estructurada, tokens y diagnósticos), `validate_candidate` (Micro-QA), `build_repair_prompt` (reparación con la respuesta rechazada) |
| `prompts.py` | Modelo de los paquetes de prompts (7 piezas: `system`, `user`, `reparacion` y diagnósticos), sus variables y su renderizado con Jinja2 en sandbox. La lista `AGENTES` incluye `EDITOR` |
| `requisitos_agent.py` | Texto del negocio → lista de requisitos con dudas aclaratorias |
| `cim_agent.py` | Requisitos aprobados → modelo del negocio (glosario, actores, historias, reglas) |
| `pim_agent.py` | CIM → PIM con OCL |
| `arq_agent.py` | Recomienda el estilo arquitectónico (omitido en experimentos) |
| `patrones_agent.py` | Recomienda dónde aplicar Strategy (omitido en experimentos) |
| `code_agent.py` | Deriva lo derivable, pide al LLM solo el resto y conserva en la reparación los cuerpos válidos |
| `editor_agent.py` | Chat de refinamiento de REQUISITOS y CIM: responde, propone el artefacto revisado y lo valida |
| `qa_agent.py` | Macro-QA: planifica y envía las sondas, inicia sesión por rol, clasifica, atribuye los 5xx, oráculo OCL y aceptación |
| `aceptacion_agent.py` | Traduce los criterios de aceptación de las historias a escenarios HTTP y los ejecuta |

#### `api/` — el servidor

| Archivo | Qué hace |
|---|---|
| `main.py` | Crea la app FastAPI, CORS, checkpointer y gestor de ejecuciones |
| `routes.py` | Endpoints: `/runs` (lanzar, estado, artefactos, cancelar, SSE `/events`), `/runs/{id}/revision`, `/runs/{id}/chat/{capa}`, `/runs/{id}/desde-cim`, `/runs/{id}/app` (despliegue de demostración), `/prompts`, `/corpus`, `/referencias`, `/modelos`, `/graph` |
| `ejecuciones.py` | `GestorEjecuciones`: hilos con cota de concurrencia, cancelación cooperativa, reanudación tras revisión y `lanzar_desde_cim` |

#### `graph/` — la orquestación

| Archivo | Qué hace |
|---|---|
| `pipeline.py` | Registro de capas (`build_layer_registry`, con `omitir_arq`, `omitir_patrones` y `desde`), construcción del grafo, `run_pipeline`, `reanudar_pipeline`, guardado del código y del proyecto |
| `nodes.py` | Fábrica de nodos: agente (LLM), transformación (sin LLM), código y Docker; registra eventos y tokens |
| `router.py` | Decide tras cada Micro-QA: avanzar, reparar o abortar (cota de 3 intentos por capa) |
| `revision.py` | Nodo de revisión humana: suspende el grafo (`interrupt`) y aplica aprobar, editar o regenerar |
| `checkpointer.py` | Persistencia del estado del grafo en Atlas, para reanudar |

#### `schemas/` — los contratos (el Micro-QA)

| Archivo | Lo más importante que valida |
|---|---|
| `state.py` | Estado del grafo, `LayerName` (incluye `EDITOR`, fuera del orden), eventos y estados de ejecución |
| `layers/requisitos.py`, `aclaraciones.py` | Identificadores únicos, criterios no vacíos, dudas con respuesta |
| `layers/cim.py` | Actores y `otros_actores` existentes, términos citados, historias que realizan los requisitos aprobados |
| `layers/pim.py` | El más completo: OCL válido sobre el modelo, trazabilidad al CIM (glosario, historias y `otras_historias`), altas completas, postcondiciones con OCL, **sin roles**, **contratos cumplibles** (naturaleza, colección, entradas usadas, campos obtenibles, precondición de stock) |
| `layers/psm.py` | Tablas, claves, restricciones y rutas coherentes |
| `layers/code.py` | Python válido (`ast`), firmas y retornos con todos los campos de la salida |
| `layers/docker.py` | Informe, clasificación de sondas, métricas (tasa real), `permisos` |
| `layers/aceptacion.py` | Plan y resultados de los criterios de aceptación |

#### `services/` — lo determinista

| Archivo | Qué hace |
|---|---|
| `transformaciones/pim_a_psm.py` | PIM → PSM sin LLM: tipos, PK y FK, CHECK desde invariantes, rutas según la naturaleza, `id` en toda alta |
| `transformaciones/cuerpos.py` | Compilador de cuerpos: CRUD por plantilla, OCL → Python, cabecera–detalle, informes globales; si no puede, dice por qué y lo deja al LLM |
| `transformaciones/ocl_a_python.py` | Traductor de expresiones OCL a Python |
| `transformaciones/detalle.py` | Contrato de las líneas de una venta o compra (FK, copiados, calculados) |
| `transformaciones/permisos.py` | Matriz rol → operaciones desde el CIM |
| `ocl/` | Gramática OCL (`sintaxis.py`), comprobación contra el PIM (`comprobador.py`), invariante → CHECK SQL (`sql.py`), valores que cumplen invariantes (`satisfacer.py`) |
| `m2t_service.py`, `m2t_filtros.py` | Motor Model-to-Text: renderiza el proyecto desde el PSM con Jinja2, ensambla los cuerpos, escribe en disco y genera los archivos Docker |
| `modelo_frontend.py` | `modelo.json` del frontend: entidades con su nombre del glosario, operaciones por naturaleza, validaciones desde los CHECK, contrato de las líneas y acceso |
| `disposicion.py` | Dónde va cada pieza según el estilo (por capas o hexagonal) |
| `docker_service.py` | `docker compose`: construir, levantar, DDL, URLs, logs y limpieza |
| `oraculo.py` | Verifica en la base, dentro del contenedor, las postcondiciones del PIM |
| `trazabilidad.py` | Traza un 422 a la regla del PIM que lo justifica |
| `proyectos.py` | Copia cada proyecto a `mda_proyectos/<dominio>-<id>` con compose autónomo y `LEEME.md` |
| `despliegue.py` | Despliegue de demostración desde la UI (con datos de ejemplo) |
| `state_repository.py` | Atlas: `runs` (artefactos, métricas, metadata, conversaciones) y `events` |
| `prompts_repository.py` | Prompts versionados: borrador → publicada, activación y respaldo |
| `corpus_repository.py`, `referencias_repository.py`, `ensayos_repository.py` | Corpus de casos, referencias congeladas y ensayos de la evaluación |
| `modelos_por_capa.py` | Modelo asignado a cada capa (OE3) |
| `vista_previa_prompts.py` | Vista previa de un prompt sobre un caso real |

#### `templates/` — lo que se genera

```
templates/
├── python_fastapi/                 estilo por capas
│   ├── app/main.py                 app, manejadores de error (422 de regla, 500), router de acceso
│   ├── app/core/                   config, database, seguridad.py (login, token, 401/403)
│   ├── app/models|schemas|routers/ ORM, esquemas Pydantic, rutas con requiere("OP-xx")
│   ├── app/services/               una operación por archivo: plantilla o marca para el cuerpo
│   └── sql/schema.sql              tablas, CHECK de reglas, UNIQUE, FK, app_usuarios
├── python_fastapi_hexagonal/       el mismo proyecto con puertos y adaptadores (hereda lo común)
├── docker/python_fastapi/          Dockerfile, docker-compose (modo Macro-QA o autónomo), nginx
└── frontend/dist/                  el frontend compilado de frontend_base
```

#### `frontend_base/` — el frontend de los sistemas generados

Una sola app React, compilada una vez, que se adapta a cada negocio leyendo su `modelo.json` (ADR-021):

| Archivo | Qué hace |
|---|---|
| `componentes/App.tsx` | Login si hay roles; menú lateral por entidad con operaciones agrupadas (Listar, Registrar…) |
| `componentes/VistaOperacion.tsx` | Una operación a pantalla completa: formulario, validación y resultado |
| `componentes/Campos.tsx` | Controles por tipo, selector de referencias y **editor de líneas** con totales |
| `componentes/Resultado.tsx` | Tabla o ficha; gráfico de barras en los informes |
| `componentes/Login.tsx` | Inicio de sesión con atajos a los usuarios de prueba |
| `lib/` | `navegacion`, `validacion`, `lineas`, `informe`, `sesion`, `peticion`, `api` (lógica pura, con pruebas) |

#### Otras carpetas

| Carpeta | Contenido |
|---|---|
| `config/` | `settings.py` (variables de entorno: LLM, Atlas, `omitir_arq`, `omitir_patrones`, `proyectos_dir`…), `llm_factory.py`, `logging_config.py` |
| `prompts/respaldo.json` | Copia de todas las versiones de los prompts de Atlas (se exporta con `scripts/exportar_prompts.py`) |
| `corpus/casos/` | Los casos de evaluación, una carpeta por caso con `texto.md` y `aceptacion.json`: `simple_tienda_barrio` y `tienda_mascotas` (simple), `facturacion_tienda` y `kardex_llantas` (medio), `inventario_proveedores` y `farmacia` (complejo); los de texto breve traen `aclaraciones.json` (preguntas del agente de requisitos con las respuestas del autor). `casos.json` aporta título, descripción y nivel. `scripts/sembrar_corpus.py` los carga en Atlas (`--actualizar` crea una versión nueva si el texto cambió) |
| `benchmarks/` | `mutaciones.py` (OE1: detección del Micro-QA), `arnes.py`, `finops.py`, `metricas.py` y `run_agent_eval.py` (OE2/OE3), `referencias/` (artefactos de referencia), `modelos.json` y `precios.json` |
| `scripts/` | Exportar e importar prompts, sembrar el corpus, congelar hojas de aceptación, generar tablas y diagramas |
| `docs/` | `decisiones/` (ADR-001 a ADR-061), `mda/`, `atam/`, `alcance.md`, `analisis-atam.md`, `diagramas/` |
| `tests/` | Una prueba por comportamiento; las de la app generada la ejecutan contra SQLite |

### 5.2 `mda_ui/` — la interfaz de control

| Ruta | Pantalla |
|---|---|
| `/` y `/runs` | Nueva ejecución (caso del corpus o texto libre, modelos, prompts, revisión humana) e historial |
| `/runs/[id]` | La ejecución en vivo: franja de capas, grafo, bitácora, cada artefacto en su vista de negocio, panel de revisión con **chat flotante**, explorador de código, informe Docker, «Nueva ejecución desde este CIM» y carpeta del proyecto |
| `/prompts` | Editar, versionar y publicar los prompts de cada agente, con diff y vista previa |
| `/corpus` | Casos de estudio versionados |
| `/referencias` | Referencias congeladas para la evaluación |

En `src/components/modelos/` están las vistas de negocio (requisitos, CIM con «Quién puede hacer qué», PIM con su
editor visual, PSM, arquitectura y patrones). En `src/lib/` está la lógica pura con pruebas (eventos, chat, CIM,
revisión).

### 5.3 `evaluacion/` — medir la arquitectura

| Archivo | Para qué |
|---|---|
| `herramientas/run_e2e.py` | Una corrida completa sin UI, escrita en la base aparte `mda_diagnostico` |
| `herramientas/regresion.sh` + `regresion.py` | Lote de verificación: los 6 casos de `corpus/casos` × 1 corrida y su tabla (tasa real, 5xx, permisos, aceptación…) |
| `regresion/<lote>/` | Artefactos de cada corrida (CIM, PIM, PSM, código e informe) |
| `oe2/`, `oe3/`, `oe4/` | Datos y análisis de cada objetivo; el detalle está en [evaluacion/README.md](evaluacion/README.md) |

**Medición oficial.** Solo `run_e2e.py` (y `regresion.sh`, que lo llama) mide contra la hoja
congelada: antes de correr verifica que `aceptacion.json` esté congelada y que su `sha256`
(criterios) y su `texto_sha256` (bytes de `texto.md`) coincidan con el archivo que entra al
pipeline; si no, no corre. Si el caso trae `aclaraciones.json`, también verifica su hash
(`aclaraciones_sha256`) y agrega las respuestas al texto, como hace el usuario en la inspección de
requisitos. Las corridas lanzadas desde la UI usan el texto normalizado del corpus en Atlas y no se
miden contra la hoja.

### 5.4 `mda_proyectos/` — la entrega

```
mda_proyectos/
└── facturacion-y-control-de-inventario-para-tienda-65c14e/
    ├── LEEME.md             cómo levantarlo y usuarios de prueba por rol
    ├── docker-compose.yml   autónomo: aplica el esquema y publica 8080 (web) y 8000 (API)
    ├── Dockerfile, Dockerfile.web, nginx.conf
    ├── app/                 el servicio FastAPI
    ├── sql/schema.sql
    └── frontend/            la app web y su modelo.json
```

Se crea al aprobarse el código de cada ejecución lanzada desde la UI o la API. Las corridas de evaluación no
escriben aquí.

---

## 6. Datos en MongoDB Atlas

```mermaid
erDiagram
    runs ||--o{ events : "bitácora (SSE)"
    runs {
        string run_id
        string status
        object artifacts "REQUISITOS..DOCKER"
        object artefactos_originales "antes de la edición humana"
        object conversaciones "chat por capa"
        object metrics "tokens, intentos, tiempos"
        object metadata "prompts, modelos, caso, cim_aprobado, proyecto_dir"
        object revision_pendiente
    }
    events { string run_id  string type  string layer  object detail }
    prompts ||--o{ prompts_versiones : versiona
    prompts { string agente  int version_activa }
    prompts_versiones { string agente  int version  string estado  object piezas  string hash }
    casos ||--o{ casos_versiones : versiona
    casos { string nombre  int version_vigente }
    casos_versiones { string nombre  int version  string texto  string hash }
    ensayos { string agente  string modelo  object resultado }
    checkpoints { string thread_id "estado del grafo para reanudar" }
```

---

## 7. Decisiones clave (ADR) por tema

| Tema | ADR |
|---|---|
| Prompts como datos versionados en Atlas | 018, 026 |
| Revisión humana entre capas | 019 |
| Estilos arquitectónicos y patrones | 020 |
| Frontend guiado por modelo | 021 |
| OCL en el PIM | 022 |
| Modelo por capa | 023 |
| CIM en dos pasos (requisitos → negocio) | 025, 027 |
| Reparación con la respuesta rechazada | 028 |
| PSM determinista, sin LLM | 029 |
| Cuerpos derivados del PIM | 030 |
| Validación semántica (oráculo OCL y aceptación del usuario) | 031 |
| Medición real (tasa real, trazabilidad, atribución) | 032 |
| Cabecera–detalle | 033 |
| Reparación del CODE con memoria | 034 |
| Chat y ejecución desde un CIM aprobado | 035 |
| Roles por plantilla | 036 |
| Contratos cumplibles, informes y carpeta de proyectos | 037 |

---

## 8. Cómo levantar todo

```bash
# Backend (desde mda_pipeline/, con su entorno virtual y el .env configurado)
uvicorn api.main:app --port 8000          # sin --reload: reiniciarlo tras cambiar el código

# Interfaz de control (desde mda_ui/)
pnpm dev                                   # http://localhost:3000

# Un proyecto generado (desde mda_proyectos/<carpeta>/)
docker compose up --build                  # app :8080 · API :8000/docs

# Pruebas
pytest                                     # mda_pipeline
pnpm test && pnpm typecheck && pnpm lint   # mda_ui y mda_pipeline/frontend_base
bash evaluacion/herramientas/regresion.sh R5   # lote de verificación: 6 casos × 1 corrida (CORRIDAS="c1 c2 c3" para 3)
```
