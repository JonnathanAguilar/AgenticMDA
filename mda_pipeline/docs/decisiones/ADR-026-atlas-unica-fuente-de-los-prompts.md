# ADR-026 — Atlas como única fuente de los prompts

**Estado:** Aceptado (implementado el 1 de octubre de 2026)
**Fecha:** 1 de octubre de 2026
**Reemplaza:** la semilla del repositorio del ADR-018

---

## Contexto

Desde el ADR-018, los prompts viven en Atlas como paquetes versionados y el pipeline
solo los lee de ahí. Pero el texto existía en dos lugares: en Atlas y en
`prompts/semilla/<AGENTE>/<pieza>.md`. La copia iba solo de la semilla hacia Atlas, de
modo que una edición desde la interfaz dejaba ambas copias distintas.

Además, parte de la petición del agente CODE seguía escrita en el código
(`_describir_modelos`, `_describir_punto`, `_describir_politica`): frases como «Firma
obligatoria (copiala literalmente)» no se podían cambiar sin tocar Python.

## Decisión

- **Se elimina `prompts/semilla/`.** Los prompts se editan en la pestaña Prompts y viven
  solo en Atlas.
- **Respaldo:** `scripts/exportar_prompts.py` escribe todas las versiones, con sus números,
  hashes e historial de activaciones, en `prompts/respaldo.json`.
  `scripts/importar_prompts.py` lo restaura: solo sobre una base sin prompts, o con
  `--reemplazar`. Se exporta después de publicar una versión y antes de cada corrida.
- **Sin Atlas no hay prompts.** Las pruebas y el dibujo del grafo usan un **paquete
  genérico** (`agents.prompts.piezas_genericas`): piezas mínimas que cumplen el contrato
  de variables y nunca llegan a un modelo real.
- **La petición del CODE es una plantilla.** El código entrega datos y la plantilla
  `user` del CODE (v2 en Atlas) escribe el texto. El resultado de la v2 es idéntico,
  carácter por carácter, al que armaba el código. Variables:
  - `cantidad`: número de operaciones.
  - `clases`: lista con `clase`, `tabla`, `importable` (ruta de importación),
    `repositorio` (`uow.<tabla>` en la hexagonal, vacío por capas) y `columnas`
    (`nombre`, `tipo_sql`).
  - `puntos`: lista con `tipo` (`operacion` o `politica`), `identificador`, `nombre`,
    `descripcion`, `firma`, `entidad`, `tabla`, `tablas` (las que lee o escribe),
    `precondiciones`, `postcondiciones` y `politicas` (módulos que debe usar).
- **Se quedan en el código** los mensajes de los validadores, el formato de los errores
  de reparación (`format_validation_errors`) y las descripciones de los campos de
  Pydantic. Son el contrato: cada mensaje describe la regla exacta que el validador
  comprueba, y separarlos permitiría que dijeran algo distinto de lo que se valida.

## Consecuencias

- Un solo lugar para cambiar un prompt, sin tocar código ni hacer un commit.
- El historial de los prompts ya no está en git sino en Atlas y en su respaldo. Si Atlas
  se pierde y no hay respaldo reciente, se pierden las versiones posteriores.
- Las pruebas ya no comprueban el texto de los prompts, porque ese texto es un dato.
  Comprueban los datos que el código entrega a cada plantilla.
- La v1 del CODE en Atlas usa las variables anteriores (`modelos`, `operaciones`): si se
  reactivara, la ejecución fallaría con un error explícito y no con un prompt roto.
