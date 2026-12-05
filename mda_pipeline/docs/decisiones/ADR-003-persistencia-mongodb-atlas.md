# ADR-003 — Persistencia de artefactos en MongoDB Atlas

**Estado:** Aceptado
**Fecha:** 20 de septiembre de 2026
**Fase:** 1

---

## Contexto

Las métricas de evaluación del prototipo no son observables durante la
ejecución: el número de reparaciones por capa, los tokens consumidos en bucles
fallidos y la correspondencia entre las entidades del PIM y las tablas del PSM
solo pueden analizarse **después** de concluida la ejecución, y comparándose
entre múltiples ejecuciones. Esto exige que cada ejecución deje un registro
persistente y consultable.

Se añaden dos condiciones derivadas del método:

- Los artefactos deben conservarse **con la forma exacta que produjo el
  modelo**. Si se normalizan al almacenarlos, se pierde precisamente la
  evidencia de cómo estructuró el modelo su salida.
- Debe ser posible **reconstruir la secuencia temporal** de un bucle de
  autocorrección, y no solo conocer su resultado final. Saber que una capa
  necesitó tres intentos es menos informativo que poder examinar qué falló en
  cada uno.

El diseño arquitectónico preliminar declaraba MongoDB en el
stack, pero no asignaba ningún módulo a la persistencia.

## Decisión

**Primero:** se adopta **MongoDB Atlas** (clúster gratuito M0) como almacén de
artefactos y bitácora.

**Segundo:** se crea el módulo **`services/state_repository.py`**, no previsto
en el árbol de directorios original, como único punto de acceso a la base de
datos.

**Tercero:** se adopta un modelo de **dos colecciones con propósitos
deliberadamente distintos**:

### Colección `runs` — estado consolidado

```
{
  run_id: "run-20260920-220540-fc717c",   // único, indexado
  nl_requirements: "...",                  // entrada original
  status: "completed",                     // RunStatus
  created_at, updated_at,                  // ISO-8601 UTC
  artifacts: { CIM: {...}, PIM: {...}, PSM: {...} },
  artifacts_saved_at: { CIM: "...", ... },
  metrics: { token_usage: {...}, timings: {...}, attempts: {...} },
  validation_errors: [ "..." ],
  metadata: { ... }                        // proveedor y modelo del experimento
}
```

Es un documento **mutable**: cada capa aprobada actualiza su entrada bajo
`artifacts`. Representa la fotografía final auditable de la ejecución.

### Colección `events` — bitácora append-only

```
{ run_id, type, layer, attempt, timestamp, detail }
```

Es **inmutable**: nunca se actualiza un evento, solo se insertan nuevos. Esta
restricción es lo que permite reconstruir con fidelidad la secuencia de un
bucle de autocorrección, algo imposible si el estado se sobrescribiera.

**Cuarto:** los índices se crean de forma idempotente al arrancar la API:
unicidad sobre `run_id` (impide ejecuciones duplicadas), orden descendente por
`created_at` (historial de la interfaz) e índice compuesto
`(run_id, timestamp)` para la consulta dominante: recuperar la bitácora
completa de una ejecución en orden cronológico.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **MongoDB local en Docker** | Añade una dependencia de arranque —el demonio de Docker debe estar activo— que ya se requiere para la Fase 6. Dado que el prototipo también se ejecutará desde distintas máquinas, un almacén en la nube evita fragmentar los datos experimentales entre entornos locales. |
| **Archivos JSON en disco** (`runs/<run_id>/cim.json`) | Suficiente para ejecutar el pipeline, pero inadecuado para analizarlo: responder «¿cuántos intentos promedio consumió la capa PIM con cada motor?» requeriría recorrer y agregar archivos manualmente, en lugar de una consulta de agregación. La analizabilidad es un requisito, no una comodidad. |
| **PostgreSQL con columnas JSONB** | Ofrece garantías transaccionales innecesarias aquí (no hay escrituras concurrentes sobre una misma ejecución) al costo de un esquema fijo que no acomoda la forma variable de los artefactos por capa. |
| **Una sola colección con los eventos embebidos en `runs`** | Simplifica el modelo, pero cada evento exigiría un `$push` sobre un documento que crece sin cota durante la ejecución y que no puede consultarse de forma independiente. Separar lo inmutable de lo mutable es lo que preserva la integridad de la bitácora. |

## Consecuencias

**Favorables.**
- Las métricas de la tesis se obtienen mediante consultas de agregación sobre
  datos ya estructurados, sin procesamiento manual.
- Los artefactos se conservan con su forma original, incluidos los que fueron
  rechazados por el validador: tienen valor analítico como evidencia directa de
  alucinación estructural.
- La separación entre estado consolidado y bitácora inmutable permite auditar
  no solo el resultado sino el proceso que lo produjo.
- El clúster en la nube hace los datos experimentales independientes de la
  máquina de desarrollo.

**Adversas y su mitigación.**
- *Dependencia de conectividad de red.* El pipeline no puede ejecutarse sin
  acceso a Atlas. Se mitiga con tiempos de espera explícitos
  (`MONGODB_TIMEOUT_MS`), con el endpoint `/health/db` que diagnostica el fallo
  de forma inequívoca, y con pruebas que se omiten automáticamente en ausencia
  de conexión en lugar de fallar de modo engañoso.
- *La lista de IP autorizadas de Atlas debe mantenerse.* Al cambiar de red, la
  conexión se rechaza. Es la causa más probable de fallo al reproducir los
  experimentos y está documentada en la bitácora de la Fase 1.
- *Límite de 512 MB del nivel gratuito.* Holgado para los artefactos JSON de un
  prototipo; si los experimentos masivos del Objetivo 3 lo aproximaran, los
  eventos antiguos pueden archivarse, ya que las métricas consolidadas residen
  en `runs`.
- *MongoDB no impone esquema*, por lo que un documento malformado podría
  almacenarse. Aceptable y en parte deseable: la validación ocurre aguas
  arriba, en la frontera del agente, y conservar lo rechazado es útil.

## Relación con los objetivos de la tesis

- **Objetivo 1** (consistencia iterativa): `metrics.attempts` y
  `metrics.token_usage` son la fuente cuantitativa directa.
- **Objetivo 2** (autocorrección): la bitácora `events` es la evidencia de que
  los bucles se ejecutaron y de cómo se resolvieron.
- **Objetivo 3** (comparativa de motores): `metadata` registra el proveedor y
  modelo de cada ejecución, permitiendo agrupar resultados por motor.
- **Objetivo 4** (contraste con la línea base): ambas estrategias de
  generación escriben en el mismo almacén con el mismo modelo de datos, de
  modo que la comparación no depende de instrumentación distinta para cada una.
