# Documentación del prototipo Agentic MDA

Registro técnico del prototipo. Las decisiones de arquitectura están en `decisiones/`
(formato ADR) y la evidencia de conformidad con MDA y de la evaluación de la arquitectura,
en `mda/` y `atam/`.

## Visión general

| Documento | Contenido |
|---|---|
| [00-vision-general.md](00-vision-general.md) | Problema, objetivos, alcance y mapa del pipeline |
| [alcance.md](alcance.md) | Alcance: sector, catálogo de patrones, exclusiones y estado de cada patrón |
| [mda/conformidad-omg.md](mda/conformidad-omg.md) | Conformidad con MDA y la pila de la OMG: concepto, implementación y evidencia; con [el subconjunto de OCL](mda/ocl.md) y [las transformaciones en QVT](mda/qvt-pim-psm.md) |
| [analisis-atam.md](analisis-atam.md) | Evaluación de la arquitectura con ATAM: árbol de utilidad, escenarios, riesgos y compromisos (OE1) |
| [atam/](atam/) | Protocolo, formulario y respuestas anonimizadas de la revisión experta del ATAM, con su análisis |
| [matriz_variantes.md](matriz_variantes.md) | Variantes de cada patrón del alcance cruzadas con los casos del corpus y sus criterios |
| [Matriz_Trazabilidad_Resultados_Conclusiones.md](Matriz_Trazabilidad_Resultados_Conclusiones.md) | Matriz objetivo, resultado, tabla y conclusión (preliminar, 6‑oct) |
| [oe3-umbrales-v2.md](oe3-umbrales-v2.md) | Umbrales de selección de modelos del OE3, registrados antes de la corrida |
| [resultados_preliminares/](resultados_preliminares/) | Tablas generadas desde los datos (`scripts/generar_tablas.py`) y análisis de apoyo |
| [diagramas/pipeline.mmd](diagramas/pipeline.mmd) | Grafo del pipeline exportado desde LangGraph (`scripts/export_graph.py`) |

## Decisiones arquitectónicas

Los ADR son inmutables: si una decisión se revierte, un ADR nuevo la reemplaza y el
reemplazo se anota en el original.

| ADR | Decisión |
|---|---|
| [ADR-001](decisiones/ADR-001-stack-tecnologico.md) | Selección del stack tecnológico |
| [ADR-002](decisiones/ADR-002-llm-agnostico-deepseek.md) | Abstracción agnóstica de proveedores de LLM y motor por defecto |
| [ADR-003](decisiones/ADR-003-persistencia-mongodb-atlas.md) | Persistencia de artefactos en MongoDB Atlas |
| [ADR-004](decisiones/ADR-004-contrato-de-estado.md) | Diseño del contrato de estado global del pipeline |
| [ADR-005](decisiones/ADR-005-esquema-cim.md) | Contenido del esquema CIM, idioma híbrido y reglas de coherencia |
| [ADR-006](decisiones/ADR-006-estrategia-salida-estructurada.md) | Estrategia de salida estructurada y formato de la retroalimentación |
| [ADR-007](decisiones/ADR-007-bucle-como-arista-ciclica.md) | El bucle de autocorrección como arista cíclica del grafo |
| [ADR-008](decisiones/ADR-008-unidireccionalidad-y-trazabilidad.md) | Pipeline unidireccional y trazabilidad entre capas |
| [ADR-009](decisiones/ADR-009-pila-cerrada-y-detalle-psm.md) | Pila tecnológica cerrada y nivel de detalle del PSM |
| [ADR-010](decisiones/ADR-010-m2t-hibrido-y-micro-qa-con-ast.md) | Generación híbrida del código y Micro-QA por análisis sintáctico |
| [ADR-011](decisiones/ADR-011-pila-y-estilo-como-parametros-de-entrada.md) | La pila y el estilo arquitectónico son parámetros de entrada, no decisiones del modelo |
| [ADR-012](decisiones/ADR-012-macro-qa-capa-terminal.md) | La Macro-QA es una capa terminal que informa, no una puerta que repara |
| [ADR-013](decisiones/ADR-013-api-de-ejecucion-y-streaming.md) | API de ejecución desacoplada, con Atlas como fuente del stream |
| [ADR-014](decisiones/ADR-014-pila-del-frontend.md) | Pila del frontend y transmisión de los logs de la Macro-QA |
| [ADR-015](decisiones/ADR-015-corpus-versionado-en-atlas.md) | El corpus en Atlas con versiones inmutables |
| [ADR-016](decisiones/ADR-016-cierre-de-huecos-del-contrato.md) | Cierre de los huecos del contrato que la Macro-QA reveló |
| [ADR-017](decisiones/ADR-017-lo-que-revelaron-las-referencias-reales.md) | Colecciones en la salida, un módulo por tabla y las entradas como defecto de origen |
| [ADR-018](decisiones/ADR-018-prompts-versionados-en-atlas.md) | Los prompts como paquetes versionados en Atlas |
| [ADR-019](decisiones/ADR-019-revision-humana-entre-fases.md) | Revisión humana entre fases con `interrupt` de LangGraph |
| [ADR-020](decisiones/ADR-020-arquitectura-y-patrones-recomendados.md) | Estilo arquitectónico y patrones de diseño recomendados por un agente |
| [ADR-021](decisiones/ADR-021-frontend-generado-con-plantillas.md) | Frontend de la aplicación generada con plantillas deterministas |
| [ADR-022](decisiones/ADR-022-subconjunto-ocl.md) | Restricciones del PIM en un subconjunto de OCL |
| [ADR-023](decisiones/ADR-023-seleccion-jerarquica-de-modelos.md) | Selección jerárquica de modelos: del más barato hacia arriba |
| [ADR-024](decisiones/ADR-024-eliminacion-de-la-ablacion.md) | Eliminación de la ablación |
| [ADR-025](decisiones/ADR-025-cim-con-requisitos-y-clarificador.md) | CIM con requisitos funcionales y no funcionales, y agente clarificador |
| [ADR-026](decisiones/ADR-026-atlas-unica-fuente-de-los-prompts.md) | Atlas como única fuente de los prompts |
| [ADR-027](decisiones/ADR-027-cim-en-dos-pasos.md) | El CIM en dos pasos: requisitos aprobados y modelo del negocio |
| [ADR-028](decisiones/ADR-028-reparacion-con-la-respuesta-rechazada.md) | La reparación corrige la respuesta rechazada en lugar de rehacerla |
| [ADR-029](decisiones/ADR-029-psm-determinista.md) | El PSM se deriva del PIM sin modelo de lenguaje |
| [ADR-030](decisiones/ADR-030-cuerpos-derivados-del-pim.md) | El cuerpo de las operaciones se deriva del PIM cuando este lo especifica |
| [ADR-031](decisiones/ADR-031-validacion-semantica.md) | Validación semántica: contratos del PIM y criterios de aceptación del usuario |
| [ADR-032](decisiones/ADR-032-medicion-real.md) | Medición real de la Macro-QA: rechazos trazables, atribución por cuerpo y tasa real |
| [ADR-033](decisiones/ADR-033-cabecera-detalle.md) | Cabecera–detalle: contrato de las líneas y cuerpo derivado del PIM |
| [ADR-034](decisiones/ADR-034-reparacion-del-code-con-memoria.md) | Reparación del CODE con memoria: se conserva lo válido y se pide solo lo que falló |
| [ADR-035](decisiones/ADR-035-chat-y-ejecucion-desde-cim.md) | Chat de refinamiento en REQUISITOS y CIM, y ejecución desde un CIM aprobado |
| [ADR-036](decisiones/ADR-036-roles-por-plantilla.md) | Roles por plantilla: permisos derivados de los actores del CIM |
| [ADR-037](decisiones/ADR-037-contratos-cumplibles-y-proyectos.md) | Contratos cumplibles, informes derivados y carpeta de proyectos |
| [ADR-038](decisiones/ADR-038-motor-multiproveedor.md) | Motor multi‑proveedor: salida estructurada por integración |
| [ADR-039](decisiones/ADR-039-mda-estricto.md) | MDA estricto: el código se genera solo desde el PSM |
| [ADR-040](decisiones/ADR-040-semantica-pim-y-cuerpos.md) | Más semántica en el PIM y menos cuerpos al LLM |
| [ADR-041](decisiones/ADR-041-pim-mejor-de-n.md) | PIM mejor de N con selección determinista y reparación con historial |
| [ADR-042](decisiones/ADR-042-reparacion-en-ejecucion.md) | Reparación en ejecución: la Macro‑QA devuelve al CODE los cuerpos del LLM que fallan |
| [ADR-043](decisiones/ADR-043-conformidad-omg.md) | Conformidad con la OMG como capa aditiva: Ecore, XMI y UML derivados de los esquemas |
| [ADR-044](decisiones/ADR-044-medicion-honesta.md) | Medición honesta: instrumento fijo, casos atados por hash y consistencia entre corridas |
| [ADR-045](decisiones/ADR-045-frontera-de-alcance.md) | Frontera de alcance e inspección de requisitos |
| [ADR-046](decisiones/ADR-046-reglas-del-gimnasio-y-alcance-del-negocio.md) | Reglas sacadas de la corrida del gimnasio y alcance del negocio |
| [ADR-047](decisiones/ADR-047-patrones-del-motor.md) | Patrones que el motor aprende a derivar sin LLM |
| [ADR-048](decisiones/ADR-048-rnf-a-tacticas.md) | Los requisitos no funcionales llegan al PSM como tácticas |
| [ADR-049](decisiones/ADR-049-cambios-incrementales-del-pim.md) | Cambios incrementales del PIM |
| [ADR-050](decisiones/ADR-050-chat-unico.md) | Un solo chat para todo el pipeline |
| [ADR-051](decisiones/ADR-051-dueno-de-la-instancia.md) | Dueño de la instancia (P4) |
| [ADR-052](decisiones/ADR-052-catalogo-cerrado-de-patrones.md) | Catálogo cerrado de patrones de diseño: criterio de admisión y los 22 patrones clásicos |
| [ADR-053](decisiones/ADR-053-responsable-implicito.md) | El responsable implícito: toda referencia obligatoria tiene origen |
| [ADR-054](decisiones/ADR-054-personas-y-cuentas.md) | Personas en el PIM, cuentas en la plataforma |
| [ADR-055](decisiones/ADR-055-referencias-coherentes-y-oraculo-sin-id.md) | Referencias que se contradicen y listados sin `id` en el oráculo |
| [ADR-056](decisiones/ADR-056-juez-llm-en-el-oe3.md) | Juez LLM como métrica de corrección del OE3 |
| [ADR-057](decisiones/ADR-057-operaciones-se-corrigen-por-chat.md) | Las operaciones del PIM se corrigen por el chat, no en el editor visual |
| [ADR-058](decisiones/ADR-058-glosario-sin-palabras-reservadas.md) | El glosario del CIM no admite palabras reservadas de Python |
| [ADR-059](decisiones/ADR-059-correcciones-tras-la-primera-corrida-del-oe4.md) | Correcciones de la plataforma tras la primera corrida del OE4 |
| [ADR-060](decisiones/ADR-060-seleccion-de-los-agentes-auxiliares.md) | Regla de selección por exactitud y su aplicación a todas las capas con LLM |
| [ADR-061](decisiones/ADR-061-semantica-del-pim-y-mutaciones.md) | Reglas semánticas del Micro-QA y del modelado tras el segundo caso del OE4 |

## Convención de los ADR

Contexto, decisión, alternativas consideradas, consecuencias y relación con los objetivos
de la tesis.
