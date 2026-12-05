# mda_ui — Interfaz del pipeline Agentic MDA

Interfaz web del pipeline de `../mda_pipeline`: lanza ejecuciones, las sigue en vivo
por SSE capa a capa y muestra sus artefactos (CIM, PIM, PSM, código generado e informe
de la Macro-QA). Las decisiones de diseño están en
[ADR-014](../mda_pipeline/docs/decisiones/ADR-014-pila-del-frontend.md).

## Requisitos

- Node.js 20+ (verificado con 24) y **pnpm**.
- La API del pipeline corriendo: `uvicorn api.main:app --port 8000` desde `mda_pipeline`.
- Docker Desktop abierto si se quiere que la capa DOCKER ejecute la Macro-QA.

## Arranque

```bash
pnpm install
cp .env.local.example .env.local   # NEXT_PUBLIC_API_URL, por defecto http://localhost:8000
pnpm dev                           # http://localhost:3000
```

## Scripts

| Script | Qué hace |
|---|---|
| `pnpm dev` / `pnpm build` / `pnpm start` | Desarrollo, compilación y servidor de producción |
| `pnpm lint` | ESLint |
| `pnpm typecheck` | Genera los tipos de rutas de Next y ejecuta `tsc --noEmit` |
| `pnpm test` | Pruebas del reductor de eventos y de las reglas del corpus (Vitest) |
| `pnpm gen:api` | Regenera `src/lib/api-schema.d.ts` desde el OpenAPI de la API en marcha |

Después de cambiar un endpoint del backend, `pnpm gen:api` y luego `pnpm typecheck`:
un cambio de contrato aparece como error de compilación.

## Estructura

```
src/app/                  páginas: / (nueva ejecución), /runs (historial), /runs/[id] (en vivo), /corpus
src/lib/eventos.ts        reductor puro: eventos SSE -> estado por capa (probado)
src/lib/useRunStream.ts   EventSource directo al backend, cierre al evento terminal
src/lib/api.ts            cliente tipado con los tipos generados del OpenAPI
src/components/pipeline/  franja de capas, bitácora, grafo, visores de artefactos, informe Docker
src/components/corpus/    lista, editor con versiones, alta y borrado de casos del corpus
src/lib/corpus.ts         normalización del texto: avisa si ya no es el de la versión (probado)
```

## Notas

- El navegador se conecta **directamente** a FastAPI, también para el stream: pasar el
  SSE por rewrites o rutas de Next puede acumularlo en búfer. El CORS del backend ya
  admite `http://localhost:3000`.
- Next.js 16: `params` de las páginas es una promesa (ver `src/app/runs/[id]/page.tsx`).
- El corpus vive en MongoDB Atlas con versiones inmutables
  ([ADR-015](../mda_pipeline/docs/decisiones/ADR-015-corpus-versionado-en-atlas.md)).
  En una base vacía, cárgalo con `python scripts/sembrar_corpus.py` desde `mda_pipeline`.
