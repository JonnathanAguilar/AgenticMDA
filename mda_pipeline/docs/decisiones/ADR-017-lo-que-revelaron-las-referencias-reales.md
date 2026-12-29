# ADR-017 — Colecciones en la salida, un módulo por tabla y las entradas como defecto de origen

**Estado:** Aceptado
**Fecha:** 22 de septiembre de 2026
**Fase:** 8b

---

## Contexto

La Fase 8a cerró los cuatro huecos que la Macro-QA había revelado y midió el contrato
con mutaciones. Todo lo hizo sobre los artefactos mínimos de las pruebas: tres
entidades, tres operaciones, una tabla por entidad.

Al redactar las referencias reales de los tres casos del corpus —8 a 13 rutas, entidades
con tabla de cabecera y de detalle, operaciones de listado— aparecieron defectos que
esos artefactos mínimos no podían producir. Tres exigen una decisión de contrato; los
otros dos eran errores del generador y se corrigieron sin más (ver la bitácora de la
fase).

| Qué ocurrió | Por qué importa |
|---|---|
| El PSM agotaba la cota declarando rutas de entrada para operaciones cuyo PIM no declaraba ninguna entrada | El PSM no puede añadir entradas al PIM: el pipeline es unidireccional |
| El PSM agotaba la cota intentando declarar «las franjas disponibles de un día» | El contrato no podía expresar que una ruta devuelve **varios** elementos |
| Un proyecto aprobado no arrancaba: `ImportError` de la clase del detalle | Dos tablas de una misma entidad se escribían en el mismo módulo, y la segunda pisaba a la primera |

## Decisión

**Primero: una operación sin entradas es un defecto del artefacto de entrada.** Cuando
una ruta declara campos de entrada y su operación de origen no declara ninguna, el
rechazo del PSM lleva `MARCA_DEFECTO_ORIGEN`. El grafo lo clasifica entonces como
`SOURCE_DEFECT` en lugar de agotar la cota reparando lo que esta capa no puede
arreglar. El prompt del PIM pide explícitamente enumerar las entradas de cada
operación.

**Segundo: el PIM declara si una operación devuelve una colección.** Campo
`salida_es_coleccion` en la operación de dominio.
- La firma del servicio pasa a `-> list[dict]`.
- La ruta responde con `list[EsquemaSalida]` y el router construye la lista.
- Los campos de `esquema_salida` siguen siendo los de **un** elemento: la marca dice
  cuántos se devuelven, no cambia el contrato del elemento.
- Las sondas de la Macro-QA capturan del primer elemento de la respuesta.

Se declara en el PIM y no en la ruta del PSM porque es una propiedad del
comportamiento —qué produce la operación—, no de su exposición HTTP, y porque la firma
del servicio, que es una sola aunque haya varias rutas, depende de ella.

**Tercero: un módulo y una clase del ORM por tabla, con un nombre derivado de forma
compartida.** `mapa_de_modelos(psm)` decide el nombre:
- la primera tabla de una entidad conserva el identificador de la entidad, que es
  singular y ya canónico desde el glosario;
- las siguientes toman el nombre de su propia tabla.

La usan el generador, el Micro-QA del código y el prompt de la capa de código, de modo
que los tres nombren lo mismo. Antes el Micro-QA esperaba un módulo por entidad y no
podía ver que faltara la clase de la segunda tabla.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Permitir que el PSM invente entradas** para las rutas | Rompe la unidireccionalidad: el PSM estaría corrigiendo el PIM sin que nadie lo revise. |
| **Exigir al PIM al menos una entrada por operación** | Una consulta sin parámetros no tiene entradas; la regla sería falsa y forzaría a inventar. |
| **Declarar la colección en la ruta del PSM** | La firma del servicio la fija el PIM y una operación puede exponerse en varias rutas: dos rutas podrían contradecirse sobre si devuelve una o varias. |
| **Un campo `esquema_salida` que admitiera listas anidadas** | Multiplica la complejidad del contrato y de las plantillas para expresar lo mismo que una marca booleana. |
| **Nombrar todas las clases por su tabla** (`Invoices`, `InvoiceItems`) | Uniforme, pero pluraliza todas las clases y cambia el código generado de los casos normales, que son la mayoría. |
| **Una clase por tabla en un único módulo por entidad** | Evita renombrar, pero deja un módulo con varias clases cuyo nombre no se puede derivar sin ambigüedad desde el PSM. |

## Consecuencias

**Favorables.**
- Los tres casos del corpus tienen ahora una cadena de referencia completa y válida; dos
  de ellos no eran expresables antes de esta decisión.
- El PSM deja de gastar la cota en defectos que no le corresponden, y el informe dice de
  quién es el defecto.
- Las tres referencias levantan un servicio real y llegan al nivel 3 de la Macro-QA.

**Adversas y su mitigación.**
- *El PIM tiene un campo más que el modelo puede olvidar.* Un listado marcado como
  elemento único produce una respuesta que no cuadra con lo que el negocio pide; es un
  defecto semántico, lo mide la mutación PIM-S02b y no lo detecta el contrato.
- *El nombre de la clase depende del orden de las tablas en el PSM.* Es determinista
  para un artefacto dado, pero dos PSM con las mismas tablas en otro orden generan
  nombres distintos. Se acepta: el artefacto es la fuente y su orden es parte de él.
- *Los artefactos de código anteriores a esta fase no validan* contra el contrato nuevo
  si una entidad tenía varias tablas. Solo afecta a reprocesarlos.

## Relación con los objetivos de la tesis

Refuerza el **OE1**: dos de los tres defectos eran artefactos que el Micro-QA aprobaba y
producían software que no arranca, es decir, exactamente lo que el objetivo promete
evitar. Es además condición del **OE3**: sin colecciones ni módulos por tabla, dos de
los tres casos del corpus no tendrían referencia con la que comparar a los seis modelos.
