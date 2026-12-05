# ADR-046 — Reglas sacadas de la corrida del gimnasio y alcance del negocio

**Estado:** Aceptado (implementado el 19 de octubre de 2026, fase M6a)
**Fecha:** 19 de octubre de 2026
**Origen:** revisión manual de la corrida `run-20261019-020112-99009c` (un gimnasio) el 18‑oct. Amplía
[ADR-022](ADR-022-subconjunto-ocl.md) (subconjunto OCL), [ADR-029](ADR-029-psm-determinista.md) (PSM determinista) y
[ADR-045](ADR-045-frontera-de-alcance.md) (frontera de alcance).

---

## Contexto

La corrida del gimnasio se completó, pero al revisarla a mano aparecieron cinco defectos que nada detectó:

1. El listado de clientes tenía el filtro de estado **opcional**, pero su precondición exigía `status = 'activo' or
   status = 'inactivo'` y su postcondición `result->forAll(c | c.status = status)`: sin filtro, el listado se
   rechazaba y nunca se podía ver a todos los clientes.
2. «Clientes distintos que entraron» se escribió como `...->collect(c | c.client)->size()`. `collect` conserva los
   repetidos, así que eso cuenta visitas, no clientes. El cuerpo del LLM sí usó `DISTINCT`: el código era correcto y
   el modelo no.
3. La búsqueda «por nombre, o parte del nombre» se modeló con `c.full_name = full_name`, y solo encontraba el nombre
   completo y exacto.
4. `PUT /clients/{id}` desactivaba y `PATCH /clients/{id}` actualizaba los datos: dos operaciones distintas sobre la
   misma ruta, que solo el método distinguía.
5. El agente de requisitos usó una exclusión (`FA-01`, con la cita «que ideas mas me das?») para decir que el negocio
   entero quedaba fuera del alcance y, aun así, armó la lista. Nadie decidió continuar.

## Decisión

1. **Entradas opcionales (Micro-QA del PIM, `_entradas_opcionales`).** Se rechaza la condición que, con una entrada
   opcional en `null`, es falsa siempre, según la semántica de OclVoid de OCL 2.4: `null = null` es verdadero,
   `null = x` falso y `null <> x` verdadero, y una comparación de orden con `null` no vale. Solo se decide cuando el
   otro lado nunca es `null`: un literal, una cuenta o un atributo obligatorio. `self.x = x` no se juzga, porque el
   motor ya sigue esa convención (asigna solo si la entrada llega; en un alta, si no llega, toma el valor inicial).
   Sobre los 152 PIM guardados en `diagnostico/`, la regla rechaza 12, todos con el mismo defecto real
   (`discount_percentage <= 10` con el descuento opcional, que en Python lanza TypeError), y ninguno de M5 ni M5b.
2. **Conteos sin repetidos (`_conteos_sin_repetidos`).** Se rechaza `X->collect(...)->size()`, que siempre es igual a
   `X->size()`. Para contar valores distintos se recorre la entidad de esos valores
   (`client.allInstances()->select(cl | check_in.allInstances()->exists(...))->size()`), y el motor ya lo deriva
   sin LLM. Se descartó agregar `asSet()` al subconjunto: obligaba a tocar el traductor, el SQL, el satisfactor y el
   oráculo a cuatro días del congelamiento.
3. **Búsqueda por parte del texto (metamodelo).** `ParametroOperacion.coincidencia` ∈ {`exacta`, `contiene`}. OCL 2.4
   no tiene en el subconjunto una operación de cadena para «contiene», así que la intención se declara en el modelo y
   la plantilla del listado la materializa: `x is None or x.casefold() in (elemento.x or '').casefold()`. El Micro-QA
   (`_busquedas_por_texto`) exige que `contiene` esté en un listado, sobre una entrada de texto que se llama como el
   atributo que filtra, sin una igualdad OCL que la contradiga. También rechaza una entrada que su descripción
   presenta como «parte del…», «parcial» o «que contenga» y no declara `contiene`. Un listado cuyo filtro declaran
   sus entradas puede tener la postcondición `true`. `pim.ecore` se regenera; el PSM lo hereda por `modelo_logico`.
4. **Rutas de los cambios de estado (PIM → PSM).** Una actualización con clave cuya postcondición deja una
   enumeración de su entidad en un literal (`self.status = 'inactivo'`) es un cambio de estado. Lleva su verbo en la
   ruta: `PUT /clients/{id}/deactivate`, `PUT /clients/{id}/activate`. El verbo es el nombre de la operación sin el de
   su entidad.
5. **Alcance del negocio (REQUISITOS).** `RequisitosArtifact.alcance_del_negocio` = {`en_alcance`, `actividad`,
   `motivo`}, obligatorio en lo que genera el agente y con motivo si queda fuera. Las listas anteriores y las ediciones
   del usuario validan sin él. Aprobar una lista fuera del alcance exige `acepta_fuera_de_alcance`: la API responde
   409 sin ella, el nodo de revisión vuelve a esperar con el aviso y la UI muestra el motivo con una casilla de
   confirmación. La decisión queda en el registro de la revisión. Las corridas automáticas no pasan por la revisión y
   no cambian.

## Consecuencias

- El pipeline sigue la regla MDA + LLM: lo nuevo es vocabulario del metamodelo (`coincidencia`,
  `alcance_del_negocio`) o reglas deterministas del Micro-QA. El LLM solo interpreta el lenguaje natural.
- Los prompts de Atlas no cambian: las descripciones de los campos viajan en el esquema de la salida estructurada y
  los mensajes del Micro-QA guían la reparación.
- Más rechazos posibles del PIM en el caso medio viejo (el descuento opcional). Es un defecto real, y el mensaje dice
  cómo corregirlo.
- Las rutas de los cambios de estado cambian respecto de las corridas anteriores (`/{id}` → `/{id}/<verbo>`). Las
  sondas y el frontend leen la ruta del PSM, así que no hace falta adaptarlos.
