# ADR-014 — Pila del frontend y transmisión de los logs de la Macro-QA

**Estado:** Aceptado
**Fecha:** 22 de septiembre de 2026
**Fase:** 7b

---

## Contexto

El [ADR-001](ADR-001-stack-tecnologico.md) fijó Next.js con TailwindCSS para la
interfaz, sin detallar más. Con la API de la Fase 7 disponible
([ADR-013](ADR-013-api-de-ejecucion-y-streaming.md)), la interfaz se construye en un
proyecto aparte, `mda_ui`. Hay que decidir cómo consume el stream, cómo mantiene sus
tipos alineados con el backend y cómo muestra la salida de Docker, que hasta ahora
solo llegaba recortada al terminar cada etapa de la Macro-QA.

La interfaz es un panel local de un único usuario: no necesita SEO, ni representación
en el servidor, ni autenticación.

## Decisión

**Primero: Next.js 16 (App Router) + TypeScript, del lado del cliente.** Se respeta el
ADR-001. Las páginas con datos vivos son componentes de cliente; el único componente
de servidor con lógica es la página dinámica `/runs/[id]`, que resuelve `params` (una
promesa desde Next 16) y monta la vista con `key={id}`, de modo que cambiar de
ejecución la reinicia desde cero.

**Segundo: shadcn/ui sobre Base UI, TanStack Query para lo REST.** shadcn aporta
pestañas, tablas y tarjetas accesibles sin dependencia de un kit cerrado: el código de
los componentes queda en el proyecto. TanStack Query cachea el historial, el resumen y
los artefactos; cada pestaña de capa pide su artefacto cuando el stream anuncia que se
aprobó.

**Tercero: `EventSource` directo a FastAPI.** El navegador abre el stream contra la
API, no contra una ruta o un *rewrite* de Next, porque un proxy intermedio o la
compresión pueden acumular el SSE en búfer y destruir la experiencia en vivo. El CORS
del backend ya lo permite.

**Cuarto: el estado de la vista es un reductor puro.** Toda la lógica de interpretación
de la bitácora —qué capa está generando, validando o reparando, cuántos tokens lleva,
qué nodo resaltar en el grafo— vive en `src/lib/eventos.ts`, sin React ni red, y se
prueba aislada. El reductor ignora eventos ya aplicados comparando identificadores
(ObjectId, hexadecimales crecientes), de modo que una reconexión no duplica nada.

**Quinto: los tipos de la API se generan del OpenAPI.** Los endpoints REST declaran
modelos de respuesta Pydantic y `openapi-typescript` produce `api-schema.d.ts`. Un
cambio de contrato en el backend se convierte en un error de compilación de la
interfaz. Los artefactos de capa viajan como JSON libre y se tipan a mano, solo en lo
que la interfaz muestra.

**Sexto: la salida de Docker se transmite en vivo, pero fuera del estado.** El ejecutor
de comandos pasa de `subprocess.run` a `Popen` con dos hilos lectores —salida y error
por separado, para no bloquear el proceso ni mezclar la salida que `compose port`
necesita interpretar— y un oyente por línea. El nodo DOCKER agrupa las líneas en lotes
(cada segundo o cada 50 líneas, 500 caracteres por línea, 2 000 líneas por etapa) y los
registra como eventos `log_macro_qa` **solo en la bitácora de Atlas**. No se
incorporan a `events` del estado: son observabilidad transitoria, no métrica, y la
salida de `pip install` no debe inflar el estado que alimenta la evaluación. Es una
diferencia deliberada entre el estado y la bitácora, y la única.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Vite + React (SPA)** | Suficiente para un panel local y algo más ligero. Obligaría a superar el ADR-001 sin una ganancia que lo justifique. |
| **Proxy del SSE a través de Next** | Evitaría CORS, pero introduce un intermediario que puede acumular el stream en búfer. |
| **Tipos TS escritos a mano para toda la API** | Divergirían del backend en silencio. |
| **Monaco como visor de código** | Pesado para un visor de solo lectura; Shiki resalta con los mismos temas y se carga bajo demanda. |
| **Logs de Docker dentro de `events` del estado** | Uniformidad total entre estado y bitácora, a costa de cientos de líneas de construcción mezcladas con los datos de evaluación. |
| **Un evento por línea de log** | Una construcción produce cientos de líneas por minuto: inundaría la bitácora y el stream. |

## Consecuencias

**Favorables.**
- La interfaz muestra en vivo cada capa, cada reparación, cada etapa de la Macro-QA y su
  salida de Docker, y reproduce cualquier ejecución pasada con la misma vista.
- La lógica de la vista está probada sin navegador, y el contrato con la API está
  comprobado por el compilador.
- La verificación de extremo a extremo se hizo en un navegador real (Edge headless),
  sin errores de consola.

**Adversas y su mitigación.**
- *Dos proyectos, dos cadenas de herramientas* (Python y Node). Se asume: la interfaz es
  opcional para ejecutar el pipeline y sus experimentos.
- *La bitácora de Atlas ya no es idéntica a `events` del estado*: la primera contiene
  además los lotes de log. Quien analice la bitácora debe filtrar `log_macro_qa`.
- *Los logs llegan con hasta un segundo de retraso* por el agrupado, más la latencia del
  sondeo del stream.

## Relación con los objetivos de la tesis

La interfaz no aporta evidencia a los Objetivos 1–4: es la capa expositiva prevista por
el diseño. Su valor para la tesis es instrumental: hace observable el bucle de
autocorrección mientras ocurre y facilita inspeccionar las ejecuciones de la evaluación
empírica que sigue.
