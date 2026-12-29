# Evaluación

Esta carpeta contiene las corridas y los análisis citados en el manuscrito, y las herramientas que los
producen. Solo están las corridas que sostienen una tabla, una figura o una afirmación del texto. Las
del desarrollo, las pruebas de humo y las repeticiones descartadas quedaron fuera.

Algunos datos se guardan en `mda_pipeline/benchmarks/resultados/`, porque el instrumento del OE3 los
escribe ahí y la interfaz lee `resultados.json`. Las tablas de abajo los citan con su ruta completa.

## Estructura

```
evaluacion/
├── herramientas/   scripts que ejecutan los lotes y calculan las tablas de los Cap. 5 y 6
├── regresion/      lotes de verificación: una corrida por caso (dos en R4), con todos sus artefactos
├── oe2/            análisis del bucle de autocorrección y del Micro-QA (Cap. 5)
├── oe3/            los 432 ensayos de la selección de modelos y sus análisis (Cap. 6)
└── oe4/            caso de estudio frente a la generación directa (Cap. 7)
```

Cada corrida de `regresion/<lote>/<caso>/cN/` guarda:
- los artefactos de cada capa (`requisitos.json`, `cim.json`, `pim.json`, `psm.json`, `code.json`) y sus exportaciones XMI y Mermaid;
- el informe de la Macro-QA (`docker_report.json`);
- el estado final del grafo (`estado_final.json`), con los intentos, los rechazos y los tokens;
- el resumen de la corrida (`resumen.json`) y su bitácora (`pipeline.log`).

El código generado de cada corrida no se incluye: se reconstruye desde `code.json`.

Los casos tienen dos nombres: la carpeta de la corrida usa el nivel y el corpus, el nombre del caso.

| Carpeta | Caso |
|---|---|
| `simple` | `simple_tienda_barrio` |
| `medio` | `facturacion_tienda` |
| `complejo` | `inventario_proveedores` |

`tienda_mascotas`, `kardex_llantas` y `farmacia` usan el mismo nombre en los dos lados.

## Relación con el manuscrito

### Capítulo 4. Diseño de la arquitectura (OE1)

| Elemento | Datos |
|---|---|
| Plataforma descrita en el capítulo | Lote de verificación `regresion/R3d/` y su tabla `regresion/R3d.tabla.md` |
| Figura 4.6, trazabilidad de un requisito y una regla | `regresion/R3c/medio/c1/` (`run-20261102-234510-2da889`) |
| Sección 4.8 y Anexo A, evaluación con ATAM | `mda_pipeline/docs/analisis-atam.md` |
| Subsección 4.8.1 y Tabla 4.5, revisión de los cuatro ingenieros | `mda_pipeline/docs/atam/`: el formulario, las respuestas (`respuestas/respuestas-revision-experta.csv`) y su análisis (`respuestas/analisis.md`), que calcula `respuestas/analizar.py`. Las prioridades comparadas son las finales, y el análisis indica los cuatro valores que se ajustaron tras la revisión |

### Capítulo 5. Implementación del pipeline (OE2)

| Elemento | Datos | Herramienta |
|---|---|---|
| Figura 5.1, diseño experimental | Sección «Versiones del código» de este archivo | |
| Tabla 5.2, caracterización de los seis casos | `mda_pipeline/benchmarks/referencias/<caso>/v5/pim.json` y `mda_pipeline/corpus/casos/<caso>/aceptacion.json` | |
| Figura 5.2, procedencia de las líneas del backend | `regresion/R3d/*/c1/code.json` | `mda_pipeline/scripts/procedencia.py` |
| Figura 5.3, intentos hasta la validez | `mda_pipeline/benchmarks/resultados/oe2-v2.json` | `herramientas/oe2_desde_lote.py R3d` |
| Tabla 5.3, reglas del Micro-QA que rechazaron candidatos | `oe2/microqa_por_regla.json` | `herramientas/oe2_microqa_por_regla.py R3d` |
| Tabla 5.4, mutaciones detectadas sobre las entradas congeladas | `oe2/mutaciones_v5.json` | `herramientas/oe2_mutaciones_v5.py` |
| Subsección 5.5.2, primera medición de las mutaciones semánticas (19 de 49, sin contar mascotas) | `oe2/mutaciones_v5_primera.json`, del 2 de noviembre | La misma, con el código de esa fecha |
| Subsección 5.5.2, revisión semántica de 37 CIM (3 con una marca indebida) | `oe2/revision_cim_semantica.json`: cada CIM sin alterar y con dos mutaciones. De los 37 CIM, 25 están en esta entrega; los demás son de lotes del desarrollo que no se incluyen | |
| Tabla 5.5, Macro-QA por caso en el lote de verificación | `regresion/R3d.tabla.md`, `regresion/R3d/*/c1/docker_report*.json` (los `oe2/macroqa_lote/*.json` son las anclas de CODE de la selección de modelos, no este lote) | `herramientas/regresion.sh R3d` y `herramientas/regresion.py` |
| Contraste del plan de aceptación con el estilo hexagonal | `regresion/R3dhex/`, `regresion/R3dhex.tabla.md` | `regresion.sh` con `TARGET_ARCHITECTURE=hexagonal` |
| Sección 5.7, lote posterior con la regla del glosario | `regresion/R3e/`, `regresion/R3e.tabla.md` | `herramientas/regresion.sh R3e` |
| Sección 5.7, los artefactos de ese lote frente a las reglas finales | `regresion/R3e/` | `herramientas/revalidar_micro_qa.py R3e` |
| Sección 5.7, dos ejecuciones por caso con la versión final | `regresion/R4/`, `regresion/R4.tabla.md` | `regresion.sh R4` con `CORRIDAS="c1 c2"` y `herramientas/regresion.py R4` |

En R4, `farmacia/c2` y `kardex_llantas/c1` agotaron sus intentos antes de llegar al código, y por eso guardan menos archivos. Lo mismo pasó con `tienda_mascotas/c1` en R3d.

El lote R3d repitió sin volver a llamar al modelo dos informes de la Macro-QA, y los repetidos quedan junto al original:
- complejo, por una falla de red al descargar la imagen: `docker_report.sin-red.json`;
- farmacia, con una operación derivada por el compilador final: `docker_report.sin-carga.json` y `code.sin-carga.json`.

### Capítulo 6. Selección del modelo de lenguaje (OE3)

Las entradas congeladas del experimento están en `mda_pipeline/benchmarks/referencias/<caso>/v5/`. Cada `origen.json` nombra la corrida de la que salen. Esas corridas son `regresion/R3b/{simple,tienda_mascotas,kardex_llantas}/c1/` y `regresion/R3c/{medio,complejo,farmacia}/c1/`, y sus `docker_report.json` son las anclas del agente de código (`mda_pipeline/benchmarks/umbrales_v3.json`).

Los ensayos están en `oe3/ensayos/<experimento>/<agente>/<modelo>/<caso>-<repetición>.json`: 216 de `oe3-v3` (CIM, PIM y CODE) y 216 de `oe3-aux` (REQUISITOS, ARQ y PATRONES). Cada archivo trae el artefacto que produjo el modelo, el desenlace de cada intento, los tokens, el tiempo, el costo y la huella SHA-256 de la entrada y de las instrucciones. En CODE incluye además el informe de la Macro-QA. Se copiaron de la base MongoDB donde se guardaron durante el experimento, y `oe3/ensayos/indice.json` registra la huella de cada archivo.

| Elemento | Datos (`R` = `mda_pipeline/benchmarks/resultados`) |
|---|---|
| Tabla 6.1, modelos y tarifas | `mda_pipeline/benchmarks/modelos.json`, `mda_pipeline/benchmarks/precios.json` |
| Tabla 6.2, calibración del juez | `R/calibracion-juez-v4.json`, `R/juicios/calibracion-v4--principal.json` |
| Tabla 6.3, umbrales de la selección | `mda_pipeline/benchmarks/umbrales_v3.json` |
| Tabla 6.4, acuerdo del juez con el autor y entre jueces | `R/acuerdo-juez-oe3-v3.json`, `R/acuerdo-juez-oe3-v3-CODE.json`, `oe3/acuerdo_detalle.json`, `R/juicios/` |
| Tablas 6.5 a 6.10 y 6.12, resultados por agente y selección | `R/oe3-v3.json`, calculado desde `oe3/ensayos/oe3-v3/` y `R/juicios/`; registros en `R/oe3-v3-*.log` |
| Subsección 6.2.1 y Sección 6.6, consistencia de relaciones, cardinalidades y reglas, y del glosario con términos equivalentes | `oe3/consistencia_relacional.json` y `.md` |
| Figura 6.1, dispersión por caso | `oe3/por_caso.json` |
| Tabla 6.11, fallos del agente de código por causa | `oe3/code_por_causa.json` y `.md` |
| Tabla 6.13, exactitud al primer intento | `oe3/reproceso.json` y `.md` |
| Tabla 6.14, selección con la regla por exactitud | `oe3/regla_r4.json` y `.md` |
| Figura 6.2, costo y calidad por agente (piloto) | `R/oe3-piloto.json` |
| Tabla 6.15, agentes auxiliares | `oe3/seleccion_aux.json`, `R/oe3-aux-*`, `R/juicios/oe3-aux--*.json`, `R/juicios/muestra-oe3-aux.json` |
| Tabla 6.16, configuración final por capa | `R/oe3-v3.json` y `oe3/seleccion_aux.json` |

Herramientas:
- La generación, la medición y los juicios los ejecuta `mda_pipeline/benchmarks/run_oe3.py`, con `oe3.py`, `juez.py`, `medir_code.py` y `congelar_entradas.py`.
- Los análisis posteriores los calculan `herramientas/oe3_por_caso.py`, `oe3_code_por_causa.py`, `oe3_reproceso.py`, `oe3_regla_r4.py`, `oe3_consistencia_relacional.py` y `oe3_aux_seleccion.py`. Leen los ensayos de `oe3/ensayos/`, sin base de datos.
- `herramientas/oe3_verificar_seleccion.py` aplica de nuevo la regla registrada y compara el resultado con `R/oe3-v3.json`.
- `herramientas/oe3_ensayos.py` cuenta los ensayos y revisa sus huellas.

### Capítulo 7. Evaluación con el caso de estudio (OE4)

Los casos son `oe4/caso/tienda_rural/` (Reina del Cisne, 22 criterios) y `oe4/caso/ferreteria/` (21 criterios). Cada caso trae:
- el texto del dueño (`texto.md`);
- la hoja de aceptación congelada (`aceptacion.json`);
- en `fuente/`, el material original de la elicitación.

| Elemento | Corridas en `oe4/resultados/<caso>/` |
|---|---|
| Subsección 7.2.4 y Tabla 7.2, primera ronda del sistema y defectos observados | `tienda_rural/pipeline-{8138b0,f1f993,f23ea1}` y `ferreteria/pipeline-{0febf8,b0a7f6,8ac078,640c40}`, con su medición en `pipeline-medir-<id>/medicion.json`; causas, criterio por criterio, en `oe4/fallos_por_causa.md` |
| Subsección 7.2.4, criterios que fallaban también por el descuento obligatorio | `ferreteria/pipeline-sens-0febf8/medicion.json` |
| Tabla 7.3 y Figura 7.3, sistema frente a la generación directa | Sistema: `tienda_rural/pipeline-{b61824,01f702,d93496}` y `ferreteria/pipeline-{07c384,353320,f7b065}`. Codex: `<caso>/codex-{1,2,3}`. OpenCode: `<caso>/opencode-{1,2,3}`. Consolidado en `oe4/oe4_consolidado.json` y `.md` |
| Tabla 7.4, cobertura original y revisada | `oe4/oe4_consolidado.json`. Los 14 criterios reclasificados y el motivo de cada uno están en `ERRORES_DEL_PLAN`, dentro de `oe4/consolidar_oe4.py` |
| Subsección 7.4.3, índice de mantenibilidad ponderado por líneas | Los mismos proyectos de la Tabla 7.3, con `oe4/mantenibilidad_ponderada.py` |
| Sección 7.4.5, consistencia estructural y trazabilidad | `oe4/resultados/trazabilidad/`: `existencia.json` y `.md`, con el conteo automático de vínculos. La revisión manual del autor se resume en la tesis y no se publica ficha por ficha |
| Anexo D, Tablas D.1 y D.2, criterios de aceptación | `oe4/caso/tienda_rural/aceptacion.json`, `oe4/caso/ferreteria/aceptacion.json` |

En la primera ronda, `640c40` no arrancó por un defecto de plantilla y se repitió como `0febf8`. Sin contar
`640c40`, la cobertura (`aceptacion` en `medicion.json`) fue de 0,23, 0,95 y 1,00 en la tienda, con media de
0,73, y de 0,33, 0,43 y 0,38 en la ferretería, con media de 0,38.

`pipeline-sens-<id>/` repite la medición de una aplicación con el dato que la hacía fallar ya corregido en el
plan, para ver si detrás había otra causa. En `0febf8`, con una cédula de 10 dígitos, 8 de los 12 criterios
afectados siguen fallando por el descuento obligatorio. En `8138b0`, con la categoría «abarrote», se cumplen
los 22.

Cada corrida del sistema ocupa dos carpetas:
- `pipeline-<id>/medir-<id>/` guarda los artefactos de cada capa exportados desde la API (`REQUISITOS.json` a `DOCKER.json`) y los metadatos de la ejecución (`run.json`). En la primera ronda también están las capturas de la interfaz, en `capturas/`.
- `pipeline-medir-<id>/` guarda la medición: `medicion.json`, el plan de aceptación ejecutado (`plan.json`) y el OpenAPI de la aplicación.

Las corridas de Codex y OpenCode guardan en una sola carpeta el prompt, la bitácora de eventos de la herramienta, el plan y la medición.

Herramientas y protocolo:

| Archivo | Qué hace |
|---|---|
| `oe4/protocolo-ui.md` | Protocolo de las corridas oficiales |
| `oe4/plataforma.md` | Requisitos de plataforma comunes a los tres enfoques |
| `oe4/conducir_ui.py` | Conduce el sistema por la API de la interfaz |
| `oe4/codex_directo.py` | Ejecuta la línea base con Codex CLI |
| `oe4/opencode_directo.py` y `lote_opencode.sh` | Ejecutan la línea base con OpenCode (`opencode-deepseek.json` es su configuración, con la clave tomada del entorno) |
| `oe4/medir.py` | Reconstruye cada aplicación en Docker y la mide con el mismo instrumento |
| `oe4/consolidar_oe4.py` | Produce el consolidado |
| `oe4/trazabilidad.py` | Cuenta los vínculos y genera la página con que el autor los revisó |
| `oe4/mantenibilidad_ponderada.py` | Calcula el índice de mantenibilidad por archivo y ponderado por líneas |
| `codex-oficiales.log`, `opencode-oficiales.log`, `medir-oficiales*.log` | Bitácoras de las corridas oficiales |

El código que generaron Codex y OpenCode está en `<caso>/codex-N/proyecto/` y `<caso>/opencode-N/proyecto/`: es el código evaluado. Las aplicaciones del sistema no se incluyen, porque `medir.py` las reconstruye desde `CODE.json` en `pipeline-medir-<id>/proyecto/`.

## Versiones del código

La plataforma cambió entre los experimentos, y la rama `main` tiene la versión final. Cada etiqueta
guarda una copia del código del pipeline con que se hizo un experimento, sin datos ni documentación.
Las copias salen del historial de desarrollo y se publicaron en diciembre de 2026. El mensaje de cada
etiqueta indica la fecha del código original.

| Etiqueta | Fecha del código | Experimento | Corridas |
|---|---|---|---|
| `verificacion` | 4 de noviembre | Lote de verificación (Cap. 5) y medición de la aceptación del código en la selección de modelos | `regresion/R3d/`, `regresion/R3dhex/` |
| `verificacion-posterior` | 9 de noviembre | Lote posterior, con la regla del glosario en el CIM | `regresion/R3e/` |
| `seleccion-modelos` | 4 de noviembre | 216 ensayos principales (Cap. 6) | `oe3-v3` |
| `seleccion-auxiliares` | 10 de noviembre | 216 ensayos de los agentes auxiliares (Cap. 6) | `oe3-aux` |
| `evaluacion-primera-ronda` | 14 de noviembre | Primera ronda del sistema (Subsección 7.2.4) | Las siete corridas de esa subsección |
| `evaluacion-final` | 21 de noviembre | Comparación final (Tabla 7.3) y lote de dos ejecuciones por caso del 24 de noviembre (Sección 5.7) | Las seis corridas del sistema y `regresion/R4/` |

Diferencias que conviene conocer:
- Los ensayos del CIM y del PIM se generaron el 3 de noviembre. Los cambios hasta `seleccion-modelos` afectan solo a la medición del código, no a esos agentes.
- Las corridas de Codex se hicieron el 14 de noviembre y las de OpenCode el 29. No dependen de la versión del pipeline.
- `main` tiene dos correcciones posteriores a `evaluacion-final` que no se volvieron a medir: un alta no recibe como opcional un dato obligatorio sin valor inicial, y toda alta devuelve completa la fila que creó.
- Cada corrida registra la versión y la huella SHA-256 de las instrucciones de sus agentes. El texto de todas las versiones está en `mda_pipeline/prompts/respaldo.json` de `main`, más completo que el de las etiquetas.

`herramientas/verificar_version.py` comprueba que una etiqueta corresponde a una corrida. Vuelve a
generar los archivos que no escribe el modelo de lenguaje y los compara con los guardados:

```bash
git worktree add ../version evaluacion-final
python evaluacion/herramientas/verificar_version.py ../version/mda_pipeline "evaluacion/oe4/resultados/*/pipeline-07c384/medir-*"
```

Las corridas de verificación y de evaluación coinciden en todos los archivos comparados. Los ensayos de
la selección de modelos no guardan un proyecto completo, y su versión se estableció por la fecha de sus
registros. En los principales hay una comprobación más:

```bash
git worktree add ../version-seleccion seleccion-modelos
python evaluacion/herramientas/oe3_verificar_seleccion.py ../version-seleccion/mda_pipeline
```

Con el código de esa etiqueta, el resultado es idéntico a `oe3-v3.json`. Con el de `main` cambia la fracción
de operaciones derivadas sin modelo en dos modelos del PIM (de 0,840 a 0,845 y de 0,498 a 0,502), porque el
compilador final deriva más operaciones. Esa fracción no entra en la regla, y la selección es la misma.
Los umbrales registrados y los planes de aceptación que se usaron son los de `main`.

## Reproducir

Todo se ejecuta desde la raíz del repositorio, con el entorno del backend activo (ver el README principal).
Para `medir.py` además hace falta `pip install -r evaluacion/requirements.txt`.

```bash
# Tablas que solo leen los datos incluidos (sin modelos ni base de datos)
python evaluacion/herramientas/oe2_microqa_por_regla.py R3d
python evaluacion/oe4/consolidar_oe4.py
python evaluacion/oe4/mantenibilidad_ponderada.py
python evaluacion/herramientas/regresion.py R4
python evaluacion/herramientas/revalidar_micro_qa.py R3e

# Selección de modelos, desde los ensayos guardados
python evaluacion/herramientas/oe3_ensayos.py
python evaluacion/herramientas/oe3_por_caso.py
python evaluacion/herramientas/oe3_code_por_causa.py
python evaluacion/herramientas/oe3_aux_seleccion.py seleccionar
python evaluacion/herramientas/oe3_regla_r4.py
python evaluacion/herramientas/oe3_consistencia_relacional.py

# Tabla 5.4 (desde mda_pipeline/, para que lea el .env del backend)
cd mda_pipeline && python ../evaluacion/herramientas/oe2_mutaciones_v5.py && cd ..

# Un lote de verificación nuevo (llama a los modelos y usa Docker; escribe en evaluacion/regresion/<lote>/)
bash evaluacion/herramientas/regresion.sh R5
```

En la Tabla 5.4, el modelo configurado en el `.env` revisa el CIM frente a los requisitos aprobados, y esa revisión es la que detecta las mutaciones semánticas del CIM. Sin clave de API la revisión no se hace, y esas mutaciones salen como no detectadas. Como responde un modelo, la cifra del CIM puede cambiar entre ejecuciones. La herramienta sobrescribe `oe2/mutaciones_v5.json`.

Los análisis del OE3 escriben sus resultados en `oe3/`. Al repetirlos salen iguales a los publicados, salvo
la fecha y la descripción que `code_por_causa.json` lleva en su encabezado.

## Notas sobre los datos

- Los datos se conservan tal como los escribió cada herramienta.
- Algunas rutas registradas dentro de ellos empiezan por `diagnostico/`, el nombre que tenía esta carpeta durante el desarrollo. Equivalen a `evaluacion/`, y las herramientas incluidas las traducen al leerlas.
- Las rutas absolutas del equipo donde se ejecutaron las corridas también se conservan, porque `oe3/reproceso.json` registra el SHA-256 de varias fuentes.
- La única excepción es `mda_pipeline/benchmarks/resultados/oe3-v3-generar-cim-pim.log`. En 17 trazas de error, la ruta de la copia de trabajo temporal desde la que se ejecutó se reemplazó por `<copia-de-trabajo>`. Por ese cambio su SHA-256 ya no coincide con el registrado en `oe3/reproceso.json`, y el contenido del registro no cambió en nada más.
