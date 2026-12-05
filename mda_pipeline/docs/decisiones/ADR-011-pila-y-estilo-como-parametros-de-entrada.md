# ADR-011 — La pila y el estilo arquitectónico son parámetros de entrada, no decisiones del modelo

**Estado:** Aceptado, parcialmente superseded
**Fecha:** 21 de septiembre de 2026
**Fase:** 5

> **Nota de reemplazo (R2-F2).** El [ADR-029](ADR-029-psm-determinista.md) retira el
> agente de la capa PSM: el PSM ya no lo escribe un modelo, se deriva del PIM de forma
> determinista. Lo que este documento decide sobre la pila y el estilo como parámetros sigue vigente como contrato del
> artefacto; lo que supone un modelo que lo genera queda reemplazado.

> **Nota de reemplazo (reunión 01).** El [ADR-020](ADR-020-arquitectura-y-patrones-recomendados.md)
> reemplaza la parte de este documento relativa al **estilo arquitectónico**: deja de
> ser un parámetro de configuración y pasa a recomendarlo un agente arquitecto y a
> elegirlo el usuario. La pila sigue siendo un parámetro de entrada, como aquí se
> decidió.

> **Supersede parcialmente al [ADR-009](ADR-009-pila-cerrada-y-detalle-psm.md).** Aquel
> decidió que la pila fuera una enumeración cerrada *entre la que el modelo elige*, con
> `justificacion_pila` como justificación de esa elección. Este registro conserva la
> enumeración cerrada pero **retira al modelo la decisión**. El ADR-009 permanece sin
> modificar, conforme a la convención de inmutabilidad de [docs/README.md](../README.md).

---

## Contexto

El ADR-009 cerró la enumeración de pilas con un argumento correcto pero incompleto:
evitar que el PSM eligiera una plataforma sin plantillas. El razonamiento era que, si
el modelo escogía algo inexistente, el fallo aparecería dos capas más adelante, con
tres inferencias ya pagadas. Cerrar la enumeración resolvía ese problema concreto.

Al implementar la capa de generación de código apareció una consideración de otro
orden, que la Fase 4 no podía ver porque ninguna capa consumía todavía el valor de
`pila`. El problema no es solo que el modelo pueda elegir *mal*: es que pueda elegir.

**Los Objetivos 3 y 4 de la tesis son comparaciones.** El Objetivo 3 compara motores
de inferencia sobre el mismo corpus; el Objetivo 4 compara el pipeline MDA contra la
generación directa. Ambos exigen que las variables no controladas se mantengan fijas.
Si la plataforma es una salida del modelo:

- Dos motores distintos pueden elegir plataformas distintas para el mismo caso, y
  entonces la comparativa del Objetivo 3 deja de medir adherencia al esquema para
  medir, en parte, qué plataforma eligió cada uno.
- Dos ejecuciones del **mismo** motor pueden diferir, porque la Fase 4 documentó que
  la temperatura 0 reduce el no determinismo del proveedor pero no lo elimina.
- La línea base del Objetivo 4 tendría que replicar la elección del pipeline para ser
  comparable, lo que convierte una variable independiente en una dependiente.

Hay además un argumento de método, previo al de medición: **la elección de plataforma
no es una transformación de modelo a modelo**. En MDA, el paso PIM → PSM es la
aplicación de un *mapeo* a una plataforma dada; la plataforma es un parámetro de la
transformación, no algo que se derive del modelo de entrada. Dejar que el LLM la
eligiera era, en rigor, una desviación del marco que el trabajo dice aplicar.

## Decisión

**Primero:** la pila tecnológica y el estilo arquitectónico se fijan por
configuración antes de ejecutar el pipeline, mediante `target_stack` y
`target_architecture` en [config/settings.py](../../config/settings.py). El prompt de
la capa PSM los recibe como dato en la petición y enuncia explícitamente que no son
del modelo.

**Segundo:** el validador lo comprueba. `PSMArtifact` gana la regla cruzada
`_respeta_la_plataforma_objetivo`, que rechaza un artefacto cuya `pila` o
`estilo_arquitectonico` difieran del objetivo recibido en el contexto de validación.
Como todas las reglas cruzadas del pipeline, es no-op si el contexto no la trae, de
modo que un artefacto puede seguir validándose de forma aislada.

**Tercero:** el estilo arquitectónico se declara como un eje **separado** de la pila,
en la enumeración `EstiloArquitectonico`, con un único valor habilitado
(`por_capas`). El registro de plantillas se indexa por la tupla `(pila, estilo)`.

**Cuarto:** la disponibilidad real la determina el **registro de plantillas** de
[services/m2t_service.py](../../services/m2t_service.py) y no la enumeración del
esquema. `_PILAS`, el fragmento que el prompt del PSM inyecta, se deriva de
`pilas_soportadas()`. `EXPRESS_POSTGRESQL` permanece declarada como ampliación
prevista pero deja de ser elegible.

**Quinto:** `justificacion_pila` se conserva con el mismo nombre y la misma
restricción —para no invalidar los artefactos ya persistidos en Atlas— pero se
reencuadra: no justifica la elección de la pila, que no es del modelo, sino las
decisiones de **mapeo físico** que sí lo son.

### Alcance del prototipo

La combinación habilitada es **FastAPI + PostgreSQL con arquitectura por capas**, y
es la única sobre la que se ejecuta la evaluación frente a generación directa. Dos
extensiones quedan documentadas y **fuera del prototipo**, condicionadas a que la
evaluación principal esté completa:

| Extensión | Prioridad | Motivo |
|---|---|---|
| Segunda variante arquitectónica (hexagonal) sobre la misma pila Python | **Primera** | Reutiliza íntegramente el Micro-QA basado en `ast` y demuestra igualmente que un mismo PIM produce PSM distintos, que es la propiedad interesante |
| Segunda pila (Express/Node) | Segunda | Exigiría un analizador de JavaScript además de `ast`, duplicando el instrumento de validación para obtener la misma conclusión |
| Comparativa de pilas en la Fase 8 | Descartada del prototipo | La Fase 8 compara **motores**, no plataformas |

La indexación del registro por tupla es lo único que se implementa hoy en previsión
de la primera: una variante hexagonal se añade como una clave más con su directorio
de plantillas, sin cambiar ninguna firma.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Mantener la elección en el modelo y registrar cuál eligió** | Permitiría analizar *a posteriori* qué plataforma prefiere cada motor, que es un dato de cierto interés. Pero convierte una variable de control en una variable observada y obliga a estratificar todas las métricas por plataforma, multiplicando el número de ejecuciones necesarias para obtener significancia. El interés del dato no compensa el costo metodológico. |
| **Eliminar `express_postgresql` de la enumeración** | Enumeración de un solo valor, sin ambigüedad posible. Se descartó porque el esquema es el registro documental de lo que el prototipo contempla, y borrar la ampliación prevista haría perder esa información. La distinción entre *declarado* y *disponible* es más informativa que un enum mínimo. |
| **Dejar el estilo como valores adicionales de `PilaTecnologica`** | `fastapi_postgresql_por_capas`, `fastapi_postgresql_hexagonal`. Funciona, pero hace crecer la enumeración por producto cartesiano y mezcla dos ejes independientes: la pila determina las dependencias y los tipos, el estilo determina la organización. Separarlos permite que una plantilla de modelo ORM se comparta entre estilos. |
| **Que el PSM no declare la pila en absoluto** | Si viene de configuración, el campo es redundante. Se conserva porque el artefacto debe ser autodescriptivo: un PSM recuperado de Atlas meses después tiene que decir con qué plataforma se generó, sin depender de qué decía el `.env` ese día. La redundancia es deliberada y el validador la mantiene consistente. |

## Consecuencias

**Favorables.**
- Las corridas de evaluación de las Fases 8 y 9 son comparables por construcción: la
  plataforma deja de ser una fuente de varianza.
- El paso PIM → PSM queda alineado con el marco MDA: un mapeo a una plataforma dada.
- Una plataforma mal configurada se detecta al arrancar `run_pipeline`, mediante
  `verificar_plataforma()`, con **cero tokens** consumidos.
- El espacio de decisión del modelo se reduce una vez más, que es la tesis central del
  trabajo aplicada a esta capa.

**Adversas y su mitigación.**
- *Se pierde la capacidad de observar qué plataforma elegiría cada motor.* Se asume:
  es un dato secundario frente a la comparabilidad, y nada impide recuperarlo en un
  experimento aparte fuera del pipeline.
- *El prototipo demuestra la independencia de plataforma del PIM con una sola
  plataforma.* Es la limitación más importante de esta decisión, y conviene no
  disimularla: que el PIM sea independiente de la plataforma queda sostenido por su
  esquema —`TipoLogico` no admite tipos SQL— y no por haberlo materializado en dos
  plataformas distintas. La ampliación hexagonal es la que aportaría esa evidencia.
- *`justificacion_pila` conserva un nombre que ya no describe su contenido.* Se acepta
  para no invalidar artefactos persistidos; el campo se renombraría en una migración
  de esquema si alguna fase posterior la requiere.

## Relación con los objetivos de la tesis

- **Objetivo 3** (selección del motor): fija la plataforma como variable de control,
  condición necesaria para que la comparativa mida el motor.
- **Objetivo 4** (contraste con generación directa): permite que la línea base reciba
  exactamente la misma plataforma objetivo, de modo que la diferencia observada sea
  atribuible al método y no a la tecnología.
- **Objetivo 1** (consistencia iterativa): una decisión menos del modelo es un motivo
  menos de rechazo del validador, y por tanto una medición más limpia del bucle.
