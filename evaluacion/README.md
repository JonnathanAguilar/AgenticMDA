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
├── regresion/      lotes de verificación: una corrida por caso, con todos sus artefactos
├── oe2/            análisis del bucle de autocorrección y del Micro-QA (Cap. 5)
├── oe3/            análisis posteriores de la selección de modelos (Cap. 6)
└── oe4/            caso de estudio frente a la generación directa (Cap. 7)
```

Cada corrida de `regresion/<lote>/<caso>/c1/` guarda:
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

### Capítulo 5. Implementación del pipeline (OE2)

| Elemento | Datos | Herramienta |
|---|---|---|
| Figura 5.1, procedencia de las líneas del backend | `regresion/R3d/*/c1/code.json` | `mda_pipeline/scripts/procedencia.py` |
| Figura 5.2, intentos hasta la validez | `mda_pipeline/benchmarks/resultados/oe2-v2.json` | `herramientas/oe2_desde_lote.py R3d` |
| Tabla 5.2, reglas del Micro-QA que rechazaron candidatos | `oe2/microqa_por_regla.json` | `herramientas/oe2_microqa_por_regla.py R3d` |
| Tabla 5.3, mutaciones detectadas sobre las entradas congeladas | `oe2/mutaciones_v5.json` | `herramientas/oe2_mutaciones_v5.py` |
| Tabla 5.4, Macro-QA por caso en el lote de verificación | `regresion/R3d.tabla.md`, `regresion/R3d/*/c1/docker_report*.json` (los `oe2/macroqa_lote/*.json` son las anclas de CODE de la selección de modelos, no este lote) | `herramientas/regresion.sh R3d` y `herramientas/regresion.py` |
| Contraste del plan de aceptación con el estilo hexagonal | `regresion/R3dhex/`, `regresion/R3dhex.tabla.md` | `regresion.sh` con `TARGET_ARCHITECTURE=hexagonal` |
| Regla del glosario y variación entre corridas | `regresion/R3e/`, `regresion/R3e.tabla.md` | `herramientas/regresion.sh R3e` |

El lote R3d repitió sin volver a llamar al modelo dos informes de la Macro-QA, y los repetidos quedan junto al original:
- complejo, por una falla de red al descargar la imagen: `docker_report.sin-red.json`;
- farmacia, con una operación derivada por el compilador final: `docker_report.sin-carga.json` y `code.sin-carga.json`.

### Capítulo 6. Selección del modelo de lenguaje (OE3)

Las entradas congeladas del experimento están en `mda_pipeline/benchmarks/referencias/<caso>/v5/`. Cada `origen.json` nombra la corrida de la que salen. Esas corridas son `regresion/R3b/{simple,tienda_mascotas,kardex_llantas}/c1/` y `regresion/R3c/{medio,complejo,farmacia}/c1/`, y sus `docker_report.json` son las anclas del agente de código (`mda_pipeline/benchmarks/umbrales_v3.json`).

| Elemento | Datos (`R` = `mda_pipeline/benchmarks/resultados`) |
|---|---|
| Tabla 6.1, modelos y tarifas | `mda_pipeline/benchmarks/modelos.json`, `mda_pipeline/benchmarks/precios.json` |
| Tabla 6.2, calibración del juez | `R/calibracion-juez-v4.json`, `R/juicios/calibracion-v4--principal.json` |
| Tabla 6.3, umbrales de la selección | `mda_pipeline/benchmarks/umbrales_v3.json` |
| Tabla 6.4, acuerdo del juez con el autor y entre jueces | `R/acuerdo-juez-oe3-v3.json`, `R/acuerdo-juez-oe3-v3-CODE.json`, `oe3/acuerdo_detalle.json`, `R/juicios/` |
| Tablas 6.5 a 6.10 y 6.12, resultados por agente y selección | `R/oe3-v3.json` y los registros `R/oe3-v3-*.log` |
| Figura 6.1, dispersión por caso | `oe3/por_caso.json` |
| Tabla 6.11, fallos del agente de código por causa | `oe3/code_por_causa.json` y `.md` |
| Tabla 6.13, exactitud al primer intento | `oe3/reproceso.json` y `.md` |
| Tabla 6.14, selección con la regla por exactitud | `oe3/regla_r4.json` y `.md` |
| Figura 6.2, costo y calidad por agente (piloto) | `R/oe3-piloto.json` |
| Tabla 6.15, agentes auxiliares | `oe3/seleccion_aux.json`, `R/oe3-aux-*`, `R/juicios/oe3-aux--*.json`, `R/juicios/muestra-oe3-aux.json` |
| Tabla 6.16, configuración final por capa | `R/oe3-v3.json` y `oe3/seleccion_aux.json` |

Herramientas:
- La generación, la medición y los juicios los ejecuta `mda_pipeline/benchmarks/run_oe3.py`, con `oe3.py`, `juez.py`, `medir_code.py` y `congelar_entradas.py`.
- Los análisis posteriores los calculan `herramientas/oe3_por_caso.py`, `oe3_code_por_causa.py`, `oe3_reproceso.py`, `oe3_regla_r4.py` y `oe3_aux_seleccion.py`.

### Capítulo 7. Evaluación con el caso de estudio (OE4)

Los casos son `oe4/caso/tienda_rural/` (Reina del Cisne, 22 criterios) y `oe4/caso/ferreteria/` (21 criterios). Cada caso trae:
- el texto del dueño (`texto.md`);
- la hoja de aceptación congelada (`aceptacion.json`);
- en `fuente/`, el material original de la elicitación.

| Elemento | Corridas en `oe4/resultados/<caso>/` |
|---|---|
| Tabla 7.2, defectos observados y capa donde se corrigieron | Primera ronda del sistema: `tienda_rural/pipeline-{8138b0,f1f993,f23ea1}` y `ferreteria/pipeline-{0febf8,b0a7f6,8ac078,640c40}`; causas en `oe4/fallos_por_causa.md` |
| Tabla 7.3 y Figura 7.2, sistema frente a la generación directa | Sistema: `tienda_rural/pipeline-{b61824,01f702,d93496}` y `ferreteria/pipeline-{07c384,353320,f7b065}`. Codex: `<caso>/codex-{1,2,3}`. OpenCode: `<caso>/opencode-{1,2,3}`. Consolidado en `oe4/oe4_consolidado.json` y `.md` |
| Anexo D, Tablas D.1 y D.2, criterios de aceptación | `oe4/caso/tienda_rural/aceptacion.json`, `oe4/caso/ferreteria/aceptacion.json` |

En la primera ronda, `640c40` no arrancó por un defecto de plantilla y se repitió como `0febf8`.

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
| `codex-oficiales.log`, `opencode-oficiales.log`, `medir-oficiales*.log` | Bitácoras de las corridas oficiales |

El código que generaron Codex y OpenCode está en `<caso>/codex-N/proyecto/` y `<caso>/opencode-N/proyecto/`: es el código evaluado. Las aplicaciones del sistema no se incluyen, porque `medir.py` las reconstruye desde `CODE.json` en `pipeline-medir-<id>/proyecto/`.

## Reproducir

Todo se ejecuta desde la raíz del repositorio, con el entorno del backend activo (ver el README principal).
Para `medir.py` además hace falta `pip install -r evaluacion/requirements.txt`.

```bash
# Tablas que solo leen los datos incluidos (sin modelos ni base de datos)
python evaluacion/herramientas/oe2_microqa_por_regla.py R3d
python evaluacion/oe4/consolidar_oe4.py

# Tabla 5.3 (desde mda_pipeline/, para que lea el .env del backend)
cd mda_pipeline && python ../evaluacion/herramientas/oe2_mutaciones_v5.py && cd ..

# Un lote de verificación nuevo (llama a los modelos y usa Docker; escribe en evaluacion/regresion/<lote>/)
bash evaluacion/herramientas/regresion.sh R5
```

En la Tabla 5.3, el modelo configurado en el `.env` revisa el CIM frente a los requisitos aprobados, y esa revisión es la que detecta las mutaciones semánticas del CIM. Sin clave de API la revisión no se hace, y esas mutaciones salen como no detectadas. Como responde un modelo, la cifra del CIM puede cambiar entre ejecuciones. La herramienta sobrescribe `oe2/mutaciones_v5.json`.

Algunos análisis del OE3 leen los ensayos guardados en MongoDB (`oe3_por_caso.py`, `oe3_code_por_causa.py`,
`oe3_aux_seleccion.py`), y esa base no forma parte de esta entrega. Sus resultados están en `oe3/`.

## Notas sobre los datos

- Los datos se conservan tal como los escribió cada herramienta.
- Algunas rutas registradas dentro de ellos empiezan por `diagnostico/`, el nombre que tenía esta carpeta durante el desarrollo. Equivalen a `evaluacion/`, y las herramientas incluidas las traducen al leerlas.
- Las rutas absolutas del equipo donde se ejecutaron las corridas también se conservan, porque `oe3/reproceso.json` registra el SHA-256 de varias fuentes.
- La única excepción es `mda_pipeline/benchmarks/resultados/oe3-v3-generar-cim-pim.log`. En 17 trazas de error, la ruta de la copia de trabajo temporal desde la que se ejecutó se reemplazó por `<copia-de-trabajo>`. Por ese cambio su SHA-256 ya no coincide con el registrado en `oe3/reproceso.json`, y el contenido del registro no cambió en nada más.
