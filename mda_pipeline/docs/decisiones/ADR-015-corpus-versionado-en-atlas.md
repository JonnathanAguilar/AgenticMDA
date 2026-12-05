# ADR-015 — El corpus en Atlas con versiones inmutables

**Estado:** Aceptado
**Fecha:** 22 de septiembre de 2026
**Fase:** 7c

---

## Contexto

Desde la Fase 2, el corpus de casos de estudio eran tres archivos Markdown en
`tests/fixtures/`, con la lista de casos escrita a mano en el código. La API de la
Fase 7 los servía importando un módulo de pruebas, dependencia que la bitácora de esa
fase ya registró como impropia. La interfaz de la Fase 7b solo podía elegirlos, no
modificarlos.

Se requiere que los casos vivan en MongoDB Atlas, que se elijan desde allí y que se
puedan crear, editar y borrar desde la interfaz.

La Fase 2 fijó un invariante: **el corpus es fijo**, porque las Fases 8 (comparativa
de motores) y 9 (contraste con generación directa) exigen comparar sobre entradas
idénticas. Un corpus editable lo contradice si una edición reescribe el texto con que
ya se corrieron experimentos.

Había además un defecto en la interfaz: si se elegía un caso y se retocaba el texto
en el formulario, la ejecución quedaba etiquetada con ese caso aunque hubiera corrido
con otro texto.

## Decisión

**Primero: el invariante «corpus fijo» se precisa como «versiones inmutables».**
Editar un caso nunca reescribe un texto: guarda la versión N+1. Una ejecución registra
el caso, la versión y el hash SHA-256 del texto normalizado, y un experimento fija
`(caso, versión)`. Dos ejecuciones con la misma pareja corrieron sobre la misma entrada
exacta, sin importar lo que se haya editado entre ellas.

**Segundo: dos colecciones.**
- `casos`: un documento por caso, con nombre, título, descripción y versión vigente.
  El nombre es la clave estable (`^[a-z0-9_]{3,64}$`) y no se puede renombrar.
- `casos_versiones`: una fila por versión, append-only, con el texto, su hash, una
  nota y la fecha.

El título y la descripción se editan en el lugar: no son entrada del pipeline y no
alteran la comparabilidad.

**Tercero: el índice único `(caso, versión)` es el control de concurrencia.**
- Un guardado declara la versión sobre la que se editó (`version_base`). Si ya no es
  la vigente, la API responde 409.
- Dos guardados simultáneos sobre la misma base compiten por insertar la misma
  versión N+1, y Mongo acepta solo uno.
- La versión vigente es la mayor existente, no el valor que guarda `casos`. Así, un
  guardado interrumpido entre sus dos escrituras no deja el caso inconsistente.
- Guardar un texto con el mismo hash que la vigente no crea versión.

**Cuarto: la ejecución se liga al corpus solo si el texto coincide.**
- `POST /runs` recibe `caso` y `version`, y el servidor compara el hash del texto
  recibido con el de esa versión.
- Si coinciden, la metadata lleva `caso`, `version_corpus` y `hash_requisitos`.
- Si no coinciden, lleva `caso_base`, `version_base` y `editado: true`, sin `caso`. El
  historial y la evaluación ya no confunden un texto retocado con el caso del corpus.
- La interfaz aplica la misma normalización (saltos de línea Unix, sin blancos en los
  extremos) para advertir antes de lanzar.

**Quinto: los archivos originales quedan como semilla, y la siembra es manual.**
- Los tres Markdown pasan a `corpus/semilla/`, junto a un manifiesto con nombre,
  título y descripción.
- `scripts/sembrar_corpus.py` inserta los casos que falten y nunca sobrescribe.
- La API no siembra al arrancar: un caso borrado a propósito no debe volver con un
  reinicio.
- Las pruebas leen la semilla y no Atlas: no dependen de la red ni cambian si alguien
  edita un caso desde la interfaz.

**Sexto: borrar es definitivo.** Eliminar un caso borra sus versiones. Las ejecuciones
pasadas no pierden su entrada, porque `runs.nl_requirements` guarda el texto exacto
con el que corrieron.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Sobrescribir el texto en el lugar** | Más simple, pero una ejecución antigua deja de poder asociarse al texto del corpus con que corrió, y el invariante de comparabilidad se rompe en silencio. |
| **Versiones embebidas en el documento del caso** | Un solo documento y escrituras atómicas sin índice adicional. A cambio, cada listado arrastra todos los textos o necesita proyecciones sobre arreglos, y la inmutabilidad de una versión dejaría de ser estructural: bastaría un `$set` sobre un elemento del arreglo para reescribirla. |
| **Transacción multidocumento para crear y guardar** | Atlas la admite. El índice único ya da atomicidad donde importa, que es la versión N+1, y además se puede probar con un doble en memoria sin un conjunto de réplicas. |
| **Sembrar al arrancar la API si falta un caso** | Cómodo en una instalación nueva, pero resucitaría casos borrados a propósito. |
| **Archivar en vez de borrar** | Se prefirió un CRUD completo. La trazabilidad de las ejecuciones pasadas no depende del caso, porque guardan su propio texto. |

## Consecuencias

**Favorables.**
- El corpus se edita y amplía sin tocar código, y cada ejecución identifica su entrada
  exacta por versión y hash.
- La API deja de depender de un módulo de pruebas.
- El defecto de la interfaz queda corregido: un texto retocado se registra como
  `editado`.

**Adversas y su mitigación.**
- *La vigente puede cambiar entre experimentos.* Los experimentos de la evaluación
  empírica y de las Fases 8 y 9 deben fijar la versión (`--version` en los guiones) y
  registrarla. Una ejecución sin versión corrió sobre la vigente de ese momento, y su
  `hash_requisitos` la identifica igualmente.
- *Dos fuentes del texto inicial* (la semilla y Atlas). Solo coinciden en la versión 1.
  Las pruebas usan la semilla a propósito, y la verificación comprueba que el hash de
  la v1 en Atlas es el de la semilla.
- *Las ejecuciones anteriores a esta fase* tienen `caso` sin versión. Se contrastó en
  Atlas el hash de su `nl_requirements` con el de la semilla:
  - 10 de 11 corrieron sobre el texto exacto, equivalente a la versión 1;
  - la restante recibió el texto con la codificación corrompida (ver la bitácora de la
    Fase 7c, hallazgo 1), y no debe contarse como ese caso.

## Relación con los objetivos de la tesis

No aporta evidencia directa a ningún objetivo. Es una condición de validez para los
que miden: las comparaciones de los Objetivos 1 y 2 (evaluación empírica), 3
(comparativa de motores) y 4 (línea base) solo son legítimas si cada ejecución se
puede atribuir a una entrada exacta, y ahora esa entrada es un dato registrado y no
una suposición.
