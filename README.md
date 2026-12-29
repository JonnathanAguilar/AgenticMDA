# AgenticMDA

Prototipo de un sistema multiagente que aplica la Arquitectura Dirigida por Modelos (MDA) para generar
aplicaciones web de gestión comercial para pequeñas empresas a partir de requisitos escritos en
español. El pipeline transforma el texto del negocio en un modelo independiente de la computación
(CIM), un modelo independiente de la plataforma (PIM), un modelo específico de la plataforma (PSM) y
el código fuente. Después ejecuta el sistema generado en Docker para verificarlo.

Los modelos de lenguaje intervienen solo en los puntos de decisión: entender el negocio, modelarlo y
escribir el código que el modelo no permite derivar. El PSM y la mayor parte del código se obtienen
con transformaciones deterministas y plantillas. Cada artefacto pasa por un validador estructural
(Micro-QA) antes de avanzar a la capa siguiente, y el sistema en ejecución se evalúa con sondas
HTTP y criterios de aceptación (Macro-QA).

El sistema generado es un proyecto FastAPI con PostgreSQL. Incluye un frontend web, inicio de sesión
por roles y su propio `docker-compose.yml`.

## Arquitectura

### Las capas

| Capa | Artefacto | Quién lo produce | Contrato (Micro-QA) |
|---|---|---|---|
| Requisitos | Requisitos funcionales y no funcionales (ISO/IEC 25010), criterios de aceptación y dudas | Agente de requisitos (LLM) | `schemas/layers/requisitos.py` |
| CIM | Glosario, actores, historias de usuario y reglas de negocio | Agente CIM (LLM) | `schemas/layers/cim.py` |
| PIM | Entidades, relaciones, invariantes y operaciones con pre y postcondiciones en OCL | Agente PIM (LLM) | `schemas/layers/pim.py` |
| PSM | Tablas, claves, restricciones, rutas REST y estructura del proyecto | Transformación determinista PIM → PSM | `schemas/layers/psm.py` |
| Código | Proyecto FastAPI completo | Plantillas Jinja2, cuerpos derivados del OCL y agente de código (LLM) solo para lo que el PIM no especifica | `schemas/layers/code.py` |

Dos capas opcionales recomiendan decisiones de diseño que el usuario confirma:
- **ARQ** propone el estilo arquitectónico (por capas o hexagonal).
- **PATRONES** propone dónde aplicar Strategy.

La capa terminal **DOCKER** ejecuta la Macro-QA:
- construye la imagen, levanta el servicio con PostgreSQL y aplica el esquema;
- sondea cada ruta del PSM con cada rol;
- verifica las postcondiciones del PIM en la base (oráculo OCL);
- ejecuta los criterios de aceptación del usuario como escenarios.

La Macro-QA no modifica los modelos aprobados. Si una ruta falla por un cuerpo escrito por el LLM, devuelve el error al agente de código para una reparación en ejecución (hasta dos rondas, `max_reparaciones_en_ejecucion`). Su resultado es un nivel de 0 a 4 y la tasa de rutas conformes.

### Los agentes

| Agente | Archivo | Función |
|---|---|---|
| Requisitos | `agents/requisitos_agent.py` | Extrae los requisitos del texto y plantea las dudas que el usuario responde |
| CIM | `agents/cim_agent.py` | Modela el negocio desde los requisitos aprobados |
| PIM | `agents/pim_agent.py` | Construye el modelo de clases con restricciones OCL |
| ARQ | `agents/arq_agent.py` | Recomienda el estilo arquitectónico |
| Patrones | `agents/patrones_agent.py` | Recomienda dónde aplicar Strategy |
| Código | `agents/code_agent.py` | Escribe solo los cuerpos de operación que no se derivan del PIM |
| Aceptación | `agents/aceptacion_agent.py` | Traduce los criterios de aceptación a escenarios HTTP |
| Macro-QA | `agents/qa_agent.py` | Ejecuta y clasifica las sondas sobre el sistema en marcha (sin LLM) |
| Editor | `agents/editor_agent.py` | Chat de cada capa revisada (Requisitos a Código); reescribe el artefacto en Requisitos, CIM y PIM |

### El bucle de autocorrección

El grafo de LangGraph se encarga de cada capa con LLM:
- Cuando el Micro-QA rechaza un candidato, el grafo devuelve al agente su respuesta rechazada y el error.
- El agente la repara, hasta tres intentos por capa.
- En la capa de código solo se vuelven a pedir los cuerpos que fallaron.

Opcionalmente, la ejecución se detiene después de cada capa para una revisión humana: aprobar, editar o regenerar.

### Componentes

| Componente | Tecnología | Función |
|---|---|---|
| `mda_pipeline/` | Python 3.12, FastAPI, LangGraph, Pydantic, Jinja2 | Pipeline, API REST y transmisión de eventos por SSE |
| `mda_ui/` | Next.js, React, TanStack Query | Lanzar y seguir ejecuciones, revisar y editar cada capa, gestionar prompts, corpus y referencias |
| MongoDB | Atlas o servidor propio | Ejecuciones, eventos, prompts versionados, corpus y estado del grafo |
| Proveedores de LLM | DeepSeek, OpenAI, Anthropic | Motor de cada agente, configurable por capa |
| Docker | Docker Engine con Compose | Construcción y verificación de los sistemas generados |

[ARQUITECTURA.md](ARQUITECTURA.md) tiene el detalle de cada componente y los diagramas de flujo. Las
decisiones de diseño están en [mda_pipeline/docs/decisiones/](mda_pipeline/docs/decisiones/).

## Requisitos

- Python 3.12
- Node.js 20 o superior y pnpm 11 (`corepack enable` lo activa con la versión declarada en `package.json`)
- Docker con Compose v2, en ejecución, para la capa DOCKER y para levantar los sistemas generados
- Una base MongoDB: un clúster de MongoDB Atlas (el nivel gratuito basta) o un servidor propio
- Una clave de API de al menos un proveedor de LLM: DeepSeek, OpenAI o Anthropic

## Instalación

```bash
# Backend
cd mda_pipeline
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Interfaz
cd ../mda_ui
pnpm install
```

El entorno virtual se crea en `mda_pipeline/venv/`, porque ahí lo buscan los guiones de evaluación.

## Configuración

### Backend

Copiar el archivo de ejemplo y completarlo:

```bash
cd mda_pipeline
cp .env.example .env
```

| Variable | Qué indicar |
|---|---|
| `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | La clave del proveedor que se vaya a usar; las demás pueden quedar vacías |
| `LLM_PROVIDER`, `LLM_MODEL` | El motor por defecto (`deepseek` / `deepseek-flash`). Los modelos admitidos están en `benchmarks/modelos.json` |
| `MODELOS_POR_CAPA` | Opcional. Un modelo distinto por capa, en JSON |
| `MONGODB_URI` | La URI de Atlas (`mongodb+srv://...`) con los marcadores `<db_username>` y `<db_password>`, o la de un servidor propio (`mongodb://localhost:27017/`) |
| `MONGODB_USERNAME`, `MONGODB_PASSWORD` | Las credenciales que reemplazan esos marcadores |
| `MONGODB_DB` | El nombre de la base (`agentic_mda`) |
| `ENABLE_MACRO_QA` | `true` para ejecutar la capa DOCKER; requiere Docker en marcha |

Las demás variables tienen valores por defecto y están comentadas en `.env.example`.

### Prompts y corpus

Los prompts de los agentes y los casos del corpus se guardan versionados en MongoDB. En una base
nueva se cargan una sola vez:

```bash
cd mda_pipeline
python scripts/importar_prompts.py --si     # prompts/respaldo.json -> MongoDB
python scripts/sembrar_corpus.py            # corpus/casos/*/texto.md -> MongoDB
```

Sin prompts en la base, la API rechaza las ejecuciones e indica este paso.

### Interfaz

```bash
cd mda_ui
cp .env.local.example .env.local            # NEXT_PUBLIC_API_URL, por defecto http://localhost:8000
```

## Ejecución

Docker debe estar en marcha antes de lanzar una ejecución, porque la capa DOCKER lo usa para
construir y probar cada sistema generado. La API y la interfaz se ejecutan en el equipo, sin
contenedor: la Macro-QA controla Docker desde la API y sondea los servicios que publica en
`127.0.0.1`.

```bash
# Terminal 1: API (http://localhost:8000, documentación en /docs)
cd mda_pipeline
uvicorn api.main:app --port 8000

# Terminal 2: interfaz (http://localhost:3000)
cd mda_ui
pnpm dev
```

`GET /health` y `GET /health/db` comprueban la API y la conexión con MongoDB.

En la interfaz, **Nueva ejecución** acepta un caso del corpus o un texto libre. La ejecución se
sigue capa a capa en tiempo real. Al aprobarse el código, cada proyecto queda en
`mda_proyectos/<dominio>-<id>/`, con su `LEEME.md` y su propio `docker-compose.yml`. Para levantar
un sistema generado:

```bash
cd mda_proyectos/<carpeta-del-proyecto>
docker compose up --build                   # aplicación en :8080, API en :8000/docs
```

## Pruebas

```bash
# Backend
cd mda_pipeline
pytest
```

Las pruebas no llaman a ningún modelo de lenguaje, pero las de `test_motor_multiproveedor.py` construyen los clientes y fallan si el `.env` no tiene ninguna clave de API.
- Las que necesitan MongoDB se omiten si la base no responde.
- Las de la aplicación generada se ejecutan contra SQLite.
- Dos grupos se activan aparte:
  - `RUN_DOCKER_TESTS=1` construye un proyecto generado en Docker;
  - `RUN_LLM_TESTS=1` hace llamadas reales al proveedor configurado.

```bash
# Interfaz
cd mda_ui
pnpm test
pnpm typecheck
pnpm lint

# Frontend base de los sistemas generados (opcional)
cd mda_pipeline/frontend_base
pnpm install && pnpm test
```

`mda_pipeline/templates/frontend/dist/` contiene el frontend base ya compilado, que el motor copia a
cada proyecto. Solo hace falta recompilarlo (`pnpm build` en `frontend_base/`) si se modifica su
código.

## Estructura de carpetas

```
agentic-mda/
├── README.md
├── ARQUITECTURA.md                 componentes, flujos y diagramas
├── mda_pipeline/                   backend
│   ├── api/                        FastAPI: REST y SSE
│   ├── graph/                      grafo LangGraph, enrutamiento y revisión humana
│   ├── agents/                     agentes de cada capa y Macro-QA
│   ├── schemas/                    contratos Pydantic de cada capa (Micro-QA)
│   ├── services/                   transformaciones, OCL, M2T, Docker y persistencia
│   ├── config/                     configuración y fábrica de modelos
│   ├── templates/                  plantillas Jinja2 del código generado
│   ├── frontend_base/              fuente del frontend de los sistemas generados
│   ├── metamodelos/                metamodelos CIM, PIM y PSM en Ecore
│   ├── prompts/                    respaldo de los prompts de los agentes
│   ├── corpus/casos/               casos de evaluación con sus hojas de aceptación
│   ├── benchmarks/                 catálogo de modelos e instrumento del OE3
│   ├── scripts/                    carga de prompts y corpus, tablas y diagramas
│   ├── tests/                      pruebas (pytest)
│   └── docs/                       decisiones (ADR), conformidad con MDA y ATAM
├── mda_ui/                         interfaz web (Next.js)
└── evaluacion/                     corridas citadas en el manuscrito y herramientas
```

Las carpetas `mda_generated/` y `mda_proyectos/` se crean al ejecutar el pipeline y no se versionan.

## Evaluación

[evaluacion/README.md](evaluacion/README.md) relaciona cada corrida y cada análisis con la tabla o
la figura del manuscrito que lo usa, y explica cómo reproducirlos. Contiene:
- los lotes de verificación del pipeline;
- los análisis del bucle de autocorrección;
- la selección de modelos por agente;
- el caso de estudio Reina del Cisne (`tienda_rural`) y el caso ferretería frente a la generación directa con Codex y OpenCode.

Los casos del corpus están en `mda_pipeline/corpus/casos/`, cada uno con su texto (`texto.md`) y su
hoja de aceptación congelada (`aceptacion.json`):

| Nivel | Casos |
|---|---|
| Simple | `simple_tienda_barrio`, `tienda_mascotas` |
| Medio | `facturacion_tienda`, `kardex_llantas` |
| Complejo | `inventario_proveedores`, `farmacia` |

Los dos casos del caso de estudio están en `evaluacion/oe4/caso/`.
