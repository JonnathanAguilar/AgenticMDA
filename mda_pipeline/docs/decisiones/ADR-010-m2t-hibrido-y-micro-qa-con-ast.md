# ADR-010 — Generación híbrida del código y Micro-QA por análisis sintáctico

**Estado:** Aceptado, parcialmente superseded
**Fecha:** 21 de septiembre de 2026
**Fase:** 5

> **Nota de reemplazo (R2-F3).** El [ADR-030](ADR-030-cuerpos-derivados-del-pim.md)
> deriva del PIM el cuerpo de las operaciones que sus condiciones OCL especifican; el
> modelo escribe solo los restantes. El resto de este documento (esqueleto por
> plantillas, Micro-QA con `ast`) sigue vigente.

---

## Contexto

La capa de código rompe, por primera vez, dos supuestos sobre los que se construyeron
las tres capas anteriores.

**El artefacto ya no es un modelo JSON.** Las capas CIM, PIM y PSM producen
estructuras de datos, y un esquema Pydantic puede afirmar cosas sustanciales sobre
ellas: que una clave ajena apunte a una columna existente, que ninguna historia quede
huérfana. Un archivo de código no tiene campos; tiene sintaxis y estructura. El
instrumento de Micro-QA de las tres primeras capas no es aplicable, y la Fase 4 dejó
la cuestión anotada como decisión pendiente.

**El artefacto no lo produce el modelo por completo.** El diseño del sistema
describe esta capa como «esqueleto inyectado en
plantillas base (Jinja2) + lógica algorítmica», y el
[ADR-001](ADR-001-stack-tecnologico.md) justificó Jinja2 precisamente para que la
generación «no se realice desde el lienzo en blanco». Hasta esta fase eso era una
intención declarada; aquí hay que implementarla y decidir dónde está exactamente la
frontera.

## Decisión

### Primera: el esqueleto es determinista y el modelo escribe solo los cuerpos

Todo lo que puede derivarse del PSM se genera con Jinja2, sin consumir tokens:
modelos del ORM, contratos de entrada y salida, routers, DDL, configuración,
dependencias y el arranque de la aplicación. El modelo interviene **exclusivamente**
en el cuerpo algorítmico de cada operación de dominio del PIM, que es lo único que
ninguna plantilla puede deducir: las precondiciones y postcondiciones del PIM
describen *qué* debe cumplirse, no *cómo*.

La frontera se traza donde está, y no en otro sitio, por una razón comprobable: los
elementos del esqueleto son **funciones del PSM**. Que exista un modelo por tabla, un
router por entidad propietaria y un contrato por ruta no es una decisión de diseño que
alguien deba tomar en cada ejecución; se sigue del artefacto. Y si se sigue del
artefacto, encargárselo a un modelo probabilístico solo introduce la posibilidad de
que falle: un módulo inventado, un router olvidado, un import inexistente. Son
exactamente las alucinaciones estructurales que el pipeline existe para mitigar, y en
el esqueleto no son improbables, son **imposibles**.

Consecuencia medida en una ejecución real del caso `facturacion_tienda`: de 44
archivos generados, 34 provienen solo de plantillas y 10 son mixtos —uno por
operación—. El modelo escribe una fracción del proyecto, y ninguna parte de su
arquitectura.

### Segunda: el modelo devuelve la función completa, no el interior del cuerpo

`CuerpoOperacion.codigo` contiene la definición íntegra, desde `def` en la columna
cero. Dos motivos prácticos:

1. `ast.parse` puede analizarla directamente. Un fragmento indentado exigiría
   reconstruir el contexto sintáctico antes de poder decir si es válido.
2. Permite comprobar que el **nombre y los parámetros** coinciden con lo que el PIM
   declara. Un cuerpo suelto no contiene esa información, de modo que el contrato de
   la operación quedaría sin verificar.

La firma la construye el motor con `firma_operacion()` y se entrega al modelo en el
prompt como texto a copiar literalmente.

### Tercera: el Micro-QA es análisis con `ast`, pero vive dentro de un esquema Pydantic

El artefacto se modela como `CodeArtifact`: una lista de archivos con su ruta, su
contenido y su procedencia. Las comprobaciones reales se implementan como
`model_validator(mode="after")` que internamente ejecutan `ast.parse` y recorren el
árbol sintáctico.

Es la decisión menos obvia de la fase y conviene explicar por qué no se sacó esta
validación del esquema. Manteniéndola dentro:

- `agents.base.validate_candidate`, `graph.nodes.make_qa_node` y
  `agents.base.format_validation_errors` se reutilizan **sin una línea de cambio**.
- El grafo conserva la misma forma en las cuatro capas: `<capa>_agente → <capa>_qa`
  con su arista cíclica. No hay un camino especial para esta capa.
- Los mensajes de rechazo conservan el formato de las capas anteriores, de modo que el
  bucle de autocorrección funciona por el mismo mecanismo.
- El contexto de validación de solo lectura —la garantía de unidireccionalidad del
  [ADR-008](ADR-008-unidireccionalidad-y-trazabilidad.md)— sigue siendo el vehículo
  para consultar el PSM y el PIM.

Lo que cambia es el contenido de la comprobación, no la arquitectura. Reglas
implementadas:

| Regla | Instrumento | Alcance |
|---|---|---|
| Rutas relativas, únicas, sin `..`, extensión conocida | inspección de cadenas | interna |
| Todo archivo `.py` compila | `ast.parse` | interna |
| Los imports `app.*` resuelven a un archivo del artefacto | `ast.Import` / `ast.ImportFrom` | interna |
| Toda tabla del PSM tiene su `ClassDef` | `ast.ClassDef` | **total** |
| Toda ruta del PSM tiene su función decorada con el método correcto | decoradores `ast.Call` | **total** |
| Toda operación del PIM tiene su función con **nombre y parámetros exactos** | `ast.FunctionDef` + `args` | **total** |

La tercera regla de totalidad es la más valiosa. Nada impide a un modelo simplificar
el contrato de una operación —omitir el parámetro que no sabe usar— y entregar código
que compila perfectamente. Comprobar la firma, y no solo la presencia de la función,
es lo que lo detecta.

### Cuarta: el esqueleto se renderiza antes de llamar al proveedor

El nodo de la capa ejecuta `render_esqueleto()` primero y solo después invoca al
modelo. Así, un defecto del motor determinista cuesta **cero tokens**.

### Quinta: un fallo determinista se clasifica aparte

`RunStatus.CONFIG_DEFECT` (`"defecto_configuracion"`) es el tercer diagnóstico
terminal, junto a `EXHAUSTED` y `SOURCE_DEFECT`. Se asigna cuando el fallo proviene
del motor de plantillas o de la configuración del prototipo, señalado con
`MARCA_DEFECTO_PLANTILLA`.

El argumento es de medición, no de cortesía con el modelo: **un renderizador
determinista falla siempre igual**. Reintentarlo tres veces no repara nada, y contar
esos tres rechazos como fallos de adherencia al esquema atribuiría al motor de
inferencia un defecto del prototipo, falseando la comparativa del Objetivo 3.

### Sexta: el código se escribe en disco solo tras aprobar el Micro-QA

`LayerSpec` gana un campo opcional `on_success`, que el nodo Micro-QA invoca después
de validar. Para esta capa escribe el proyecto en `generated/<run_id>/` y expone
`generated_files` en el estado. El disco nunca contiene código rechazado, y la Fase 6
heredará el mismo gancho para construir la imagen.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Módulo `qa_agent.py` con validador propio y nodo QA a medida** | Separación conceptual más honesta —un archivo de código no es un modelo de datos— y fue la alternativa seria. Se descartó porque duplica la fontanería del nodo Micro-QA y bifurca el grafo: habría dos clases de capa y la fábrica genérica de la Fase 3 dejaría de ser general. El costo conceptual de que `CodeArtifact` sea «un Pydantic que valida texto» es menor que el costo estructural de esa bifurcación. |
| **Generación enteramente determinista, con cuerpos `NotImplementedError`** | Reproducible al 100% y sin costo de tokens. Se descartó porque el contenedor de la Fase 6 no ejecutaría nada útil y la validación de integración quedaría vacía; además esta capa no aportaría dato alguno al Objetivo 1, al no haber inferencia que medir. |
| **Modelo generando archivos completos, Jinja2 solo como andamio de carpetas** | Contradice directamente la justificación de Jinja2 del ADR-001 y reintroduce la alucinación estructural. |
| **Validar con `mypy` o `ruff` en lugar de `ast`** | Detectarían más: tipos incompatibles, variables sin usar. Se descartó por dos razones. Añaden dependencias de herramientas externas cuya versión afectaría a los resultados de las Fases 8 y 9, y su salida es texto pensado para humanos, que habría que parsear para convertirlo en retroalimentación accionable. `ast` es biblioteca estándar y devuelve estructura. Queda como ampliación natural. |
| **Ejecutar el código generado para validarlo** | Es exactamente la Macro-QA de la Fase 6, sobre el contenedor. Hacerlo aquí mezclaría dos niveles de validación que conviene mantener distintos: el Micro-QA comprueba coherencia con el modelo; el Macro-QA, comportamiento. |
| **Pedir al modelo el proyecto completo y comparar contra el esqueleto** | Permitiría medir cuánto acierta el modelo sin plantillas, que es un dato interesante para el Objetivo 4. Pero duplica el costo de cada ejecución. Corresponde a la línea base de la Fase 9, no a la capa de producción. |

## Consecuencias

**Favorables.**
- La arquitectura del proyecto generado es correcta por construcción, no por acierto.
- El grafo mantiene una única forma para las cuatro capas: la topología sigue
  derivándose del registro.
- El Micro-QA de esta capa prolonga la cadena de trazabilidad un eslabón más, hasta la
  función que implementa cada historia de usuario.
- La proporción plantilla/modelo es medible y es evidencia directa para el Objetivo 4.
- El costo en tokens de la capa es el más bajo de las cuatro —10 455 frente a 17 581
  del PSM en la ejecución de referencia—, porque el modelo recibe contratos y no el
  árbol de archivos.

**Adversas y su mitigación.**
- *`ast` no dice nada sobre la corrección semántica del cuerpo.* Es la limitación
  central y es deliberada: esa verificación es la Macro-QA de la Fase 6. Lo que aquí se
  garantiza es que el código es coherente con el modelo, no que el negocio funcione.
- *Un defecto de las plantillas no es reparable por el bucle.* Se mitiga clasificándolo
  como `CONFIG_DEFECT` y renderizando antes de inferir, de modo que no consuma tokens.
  No se elimina: el motor determinista es código del prototipo y sus defectos se
  corrigen editándolo.
- *Interpolar texto libre del modelo en fuente de Python resultó frágil.* Se detectó en
  ejecución real y se resolvió saneando todo texto que llega a un docstring o a un
  comentario. La lección es general: cualquier texto que el modelo redacte y que acabe
  dentro de código debe pasar por un filtro, aunque parezca inocuo.
- *El validador conoce las convenciones del generador.* `CodeArtifact` importa
  `a_pascal` y `nombres_parametros` de `services.m2t_filtros`, lo que hace que el
  esquema dependa de un servicio. Es una inversión de capas incómoda, y se acepta a
  propósito: el nombre de clase que el generador escribe y el que el validador espera
  **deben** ser el mismo por construcción. Duplicar la regla sería admitir que puedan
  divergir sin que ninguna prueba lo advierta.

## Relación con los objetivos de la tesis

- **Objetivo 1** (consistencia iterativa): añade una cuarta capa de medición del bucle,
  con un instrumento de validación distinto de los anteriores. Que el mecanismo de
  autocorrección funcione igual con un validador sintáctico que con uno estructural es
  evidencia de que el diseño del bucle es independiente del tipo de artefacto.
- **Objetivo 2** (self-healing): la cuarta arista cíclica, sin cambios en la topología.
- **Objetivo 4** (contraste con generación directa): la proporción entre código de
  plantilla y código inferido es el argumento cuantitativo de que el MDA guiado por
  plantillas restringe el espacio de generación.
