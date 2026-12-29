# ADR-005 — Contenido del esquema CIM, idioma híbrido y reglas de coherencia

**Estado:** Aceptado
**Fecha:** 20 de septiembre de 2026
**Fase:** 2

---

## Contexto

El CIM es la primera capa del pipeline y la única cuya entrada es texto libre y
ambiguo. Su esquema determina tres cosas que condicionan todo lo que sigue:

1. **Qué información se extrae** de los requisitos, y por tanto de qué dispone
   la capa PIM para derivar el modelo de datos.
2. **Con qué nombres** se designa cada concepto, ya que esos nombres se propagan
   hasta las tablas, columnas y rutas del código generado.
3. **Qué se considera incoherente**, es decir, qué activa el bucle de
   autocorrección. Sin reglas que puedan fallar, no hay nada que medir en el
   Objetivo 2.

## Decisión

### Primero: cuatro secciones, ni más ni menos

`CIMArtifact` contiene glosario, actores, historias de usuario y reglas de
negocio. Es exactamente lo que el README define como salida del CIM, y el
criterio de inclusión fue la **utilidad para la capa siguiente**: cada sección
alimenta una parte concreta del PIM.

| Sección | Qué deriva el PIM de ella |
|---|---|
| Glosario | Entidades lógicas candidatas y sus nombres canónicos |
| Actores | Roles, permisos y frontera del sistema |
| Historias de usuario | Casos de uso y operaciones |
| Reglas de negocio | Restricciones de integridad y lógica de servicio |

Se rechazó añadir requisitos no funcionales y una sección de alcance y exclusiones: el PIM no las consume, de modo que serían superficie adicional donde
el modelo puede alucinar sin que ningún consumidor aproveche el resultado. Se
rechazó también omitir las reglas de negocio, porque son lo que después justifica
las restricciones del DDL en el PSM.

### Segundo: cardinalidades mínimas como detector de análisis superficial

`glosario ≥ 3`, `actores ≥ 1`, `historias_usuario ≥ 3`, `reglas_negocio ≥ 2`. No
son arbitrarias: un CIM con un solo término o sin reglas no aporta al PIM
información suficiente para derivar un modelo de datos, y en la práctica indica
que el modelo **resumió** los requisitos en lugar de analizarlos. La cardinalidad
mínima convierte esa insuficiencia en un fallo detectable.

### Tercero: criterio de idioma híbrido

Cada elemento lleva dos nombres:

```
termino: "Factura"          <- espanol, legible para la PYME
identificador: "invoice"    <- ingles snake_case, nombre tecnico definitivo
```

El razonamiento es que ambos nombres sirven a propósitos incompatibles. El
término en español preserva la **trazabilidad** hasta lo que el dueño del negocio
dijo, que es evidencia del valor del CIM como artefacto de análisis. El
identificador en inglés produce **código idiomático**, condición del criterio de
mantenibilidad estática de la tesis.

Lo decisivo es *dónde* se fija el identificador: en el CIM y no en el PSM. Si cada
capa derivara sus propios nombres técnicos, la nomenclatura divergiría entre
capas —justamente la pérdida de coherencia que el trabajo busca mitigar. Fijarlo
en la primera capa lo convierte en un dato heredado y verificable.

### Cuarto: validación en dos niveles, deliberadamente separados

| Nivel | Declaración | ¿Llega al proveedor? |
|---|---|---|
| Sintáctico | `Field(pattern=, min_length=)` | **Sí**, dentro del JSON Schema |
| Semántico cruzado | `model_validator(mode="after")` | **No** es expresable en JSON Schema |

Los patrones de identificador (`^[a-z][a-z0-9_]*$`, `^HU-\d{2}$`, `^RN-\d{2}$`) se
declaran en `Field` precisamente **para que el proveedor los reciba** y pueda
satisfacerlos por construcción. No tiene sentido reservar para el bucle de
reparación un fallo que el proveedor puede evitar de antemano.

Las cuatro reglas cruzadas, en cambio, no tienen representación en JSON Schema:

| Regla | Incoherencia que detecta |
|---|---|
| Identificadores únicos por sección | Duplicados por regeneración parcial |
| `historia.actor` ∈ `actores` | Referencia a un actor inventado |
| `regla.terminos_glosario` ⊆ glosario | Regla que opera sobre vocabulario no definido |
| Todo actor en ≥1 historia | Actor declarado y luego olvidado |

Esta separación es el núcleo del aporte de la fase: **lo que el proveedor no
puede garantizar es exactamente lo que el prototipo verifica**, y su recuento es
la medida de incoherencia relacional que persigue el Objetivo 1.

La cuarta regla merece justificación aparte, porque no es una violación de
integridad referencial sino de *completitud del razonamiento*: un actor sin
historias indica que el modelo lo enumeró por completitud aparente sin razonar
sobre su interacción con el sistema, y el PIM no tendría de dónde derivar sus
casos de uso. Se verificó empíricamente que esta regla detecta casos reales (el
actor `patient` en `reservas_consultorio`).

### Quinto: el mensaje de error es parte del contrato

Cada validador cruzado produce un mensaje que nombra tres cosas: el elemento
culpable, el valor incorrecto y las alternativas válidas disponibles. Por ejemplo:

> Estas historias referencian actores inexistentes: `['HU-01 -> warehouse_keeper']`.
> Actores declarados: `['store_clerk', 'store_owner']`. Corrige el campo 'actor'
> de cada historia o añade el actor a la sección 'actores'.

No es un detalle de presentación: ese texto es lo que se reinyecta al modelo como
retroalimentación de reparación. Un error detectado pero mal explicado no se
repara, de modo que la calidad del mensaje es funcionalmente equivalente a la
capacidad de autocorrección del sistema. Las pruebas verifican el contenido del
mensaje con el mismo rigor que el rechazo.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Todo en español**, incluidos los identificadores | Produce tablas `facturas` y columnas `fecha_emision`, que chocan con las convenciones de FastAPI y SQLAlchemy y degradan el criterio de mantenibilidad estática. |
| **Todo en inglés**, traduciendo desde el CIM | Se pierde la trazabilidad directa entre lo que dijo la PYME y el glosario, que es parte de la evidencia del valor del CIM. Además añade una traducción como fuente extra de error semántico. |
| **Validación solo estructural**, sin reglas cruzadas | El bucle de autocorrección apenas se activaría y el prototipo detectaría muchas menos alucinaciones. Se verificó empíricamente que las incoherencias que las reglas cruzadas capturan son reales y no hipotéticas. |
| **Errores y advertencias en dos niveles** | Daría datos más ricos, pero añade complejidad al Micro-QA antes de existir el grafo, y obliga a decidir qué incoherencia es tolerable sin evidencia todavía para fundamentarlo. Reconsiderable en la Fase 8. |
| **Identificadores asignados en el PSM** | Es donde naturalmente caerían los nombres técnicos, pero entonces el CIM y el PIM carecerían de nombres estables y cada capa inventaría los suyos. |

## Consecuencias

**Favorables.**
- Cada sección del CIM tiene un consumidor identificado en el PIM, de modo que el
  esquema es defendible como mínimo suficiente y no como enumeración arbitraria.
- Los nombres técnicos quedan fijados en la primera capa y son verificables en
  todas las siguientes.
- Las reglas cruzadas resultaron detectar incoherencias genuinas en ejecuciones
  reales, lo que valida el instrumento de medición del Objetivo 1.
- Los mensajes de error son suficientes para que el modelo repare: las
  reparaciones observadas tuvieron éxito al segundo intento.

**Adversas y su mitigación.**
- *El esquema es estricto y podría rechazar un CIM sustantivamente correcto* por
  un detalle de nomenclatura. Es el comportamiento buscado —la coherencia de
  nombres es un requisito, no una preferencia— y el bucle de reparación existe
  para resolverlo sin intervención humana.
- *Con el prompt completo, el modelo suele satisfacer las reglas al primer intento*,
  de modo que el bucle se ejercita poco en operación normal. Su comportamiento se
  verifica con un motor simulado, y el Objetivo 2 mide cuántas veces ocurre.
- *Los errores de los validadores cruzados se reportan con ruta `(raíz)`*, porque
  un `model_validator` no tiene campo asociado. El mensaje compensa nombrando el
  elemento culpable.
- *No hay cota superior de tamaño.* Un dominio extenso podría producir un CIM que
  sature el contexto de la capa PIM. Pendiente de evaluar en la Fase 4.

## Relación con los objetivos de la tesis

- **Objetivo 1** (contratos estrictos): este esquema es el primer contrato de capa
  y el patrón que replicarán PIM y PSM.
- **Objetivo 2** (autocorrección): las reglas cruzadas son la fuente de los
  fallos que el bucle debe reparar; sin ellas no habría nada que medir.
- **Objetivo 3** (comparativa de motores): el número de reglas cruzadas violadas
  por motor es una medida directa de adherencia al esquema.
- **Objetivo 4** (contraste con la línea base): el criterio de idioma híbrido es
  uno de los aspectos donde se espera que la generación directa sea inconsistente,
  al no disponer de un glosario fijado de antemano.
