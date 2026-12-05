# ADR-031 — Validación semántica: contratos del PIM y criterios de aceptación del usuario

**Estado:** Aceptado (implementado el 10 de octubre de 2026, fase R2-F3b)
**Fecha:** 10 de octubre de 2026
**Origen:** pregunta del usuario (10-oct): «necesito validar que lo que pide el usuario se
cumpla, a nivel de estructura, coherencia, ejecución y semántica; ¿eso es lo de rutas
conformes?». Reunión 02, punto 8: investigar los resultados de las pruebas.
**Sustituye en parte a:** ADR-012 (la capa DOCKER «no infiere nada»: ahora tiene un agente
que traduce criterios a escenarios) y ADR-020 (criterio para aplicar Strategy).

---

## Contexto

Hasta R2-F3, la validación del pipeline cubría tres niveles:

| Nivel | Instrumento |
|---|---|
| Estructura | Micro-QA (Pydantic, `ast`) |
| Coherencia entre capas | Trazabilidad historia → operación → ruta → función |
| Ejecución | Macro-QA: cada ruta responde su código de éxito («conforme») |

Una ruta «conforme» solo dice que respondió 200 o 201 con datos sintéticos. Un total mal
calculado, un permiso que no se aplica o una cita que reserva 1 minuto en vez de 30
cuentan como conformes. Faltaban dos niveles semánticos: **el código frente al PIM** y
**el sistema frente a lo que pidió el usuario**.

Además, en las ejecuciones del 10-oct el patrón Strategy se aplicaba a reglas que no lo
justifican («la duración depende del tipo de tratamiento» es un dato, no un algoritmo) y
arrastraba hasta 7 operaciones al agente de código; los 500 de esas ejecuciones estaban
en cuerpos con Strategy.

## Decisión

1. **Oráculo OCL (código frente al PIM)** — `services/oraculo.py`. Las postcondiciones de
   cada operación se traducen a Python con el mismo traductor que deriva los cuerpos
   (ADR-030) y se evalúan **en la base** del sistema en ejecución: el valor `@pre` antes
   de la sonda y la postcondición después. Corre como un programa dentro del contenedor
   de la app (tiene el ORM y la conexión), sin agregarse al proyecto generado. Cada sonda
   conforme registra sus postcondiciones (`cumple`: sí, no o no evaluable con su motivo);
   las métricas cuentan las cumplidas y las **conformes que incumplen**. La clasificación
   de la sonda sigue siendo la del código HTTP: ejecución y semántica se informan aparte.
2. **Criterios de aceptación (sistema frente al usuario)** — `schemas/layers/aceptacion.py`
   y `agents/aceptacion_agent.py`. Los criterios que el usuario aprobó en sus historias son
   la especificación de lo que pidió.
   - *Punto de decisión:* el agente de la capa DOCKER (paquete `DOCKER` en Atlas) traduce
     cada criterio a un escenario Dado/Cuando/Entonces con pasos sobre las operaciones del
     PIM (entradas, referencias a pasos anteriores, «éxito» o «rechazo» y campos esperados),
     o lo declara no verificable con su motivo. El Micro-QA exige que cada criterio aparezca
     una vez y que operaciones, entradas, referencias y campos existan.
   - *Determinista:* cada escenario se ejecuta contra la app con la base limpia (TRUNCATE
     y siembra de las entidades sin alta), y el resultado por criterio es **cumple**, **no
     cumple** (con el paso y la diferencia) o **no verificable**. Un rechazo por regla o por
     validación de la petición cuenta como «el sistema se negó».
   - Métrica para la tesis: **criterios cumplidos sobre comprobados**, por caso.
3. **Strategy restringido** (PATRONES v2 y Micro-QA): solo con al menos dos `variantes` y
   una `evidencia` — cita literal del CIM, fuera del enunciado de la regla — de que la regla
   cambia; y solo en operaciones que tocan los términos de la regla (por su entidad,
   entradas, resultado u OCL; si ningún término aparece en ninguna operación, no se exige).
   Por defecto, descartar: una fórmula fija o una tabla de valores por tipo no es una
   estrategia.
4. **El informe de la Macro-QA** muestra los tres niveles en este orden: lo que pidió el
   usuario, los contratos del PIM y la ejecución.

## Alternativas consideradas

- **Juzgar la semántica con un LLM** leyendo el código. No es reproducible ni ejecuta nada;
  el veredicto sería otra inferencia sin oráculo.
- **Escenarios escritos a mano por caso del corpus.** Son el oro para la evaluación, pero
  las operaciones cambian de nombre entre ejecuciones; los criterios (fijos desde los
  requisitos aprobados) son lo comparable, y el escenario se regenera.
- **Quitar Strategy.** Los tutores pidieron patrones entre el PSM y el código (reunión 01);
  restringirlo a donde el negocio declara variantes conserva el pedido sin su costo.

## Consecuencias

- La Macro-QA separa *responde* (conforme), *cumple el PIM* (oráculo) y *cumple lo pedido*
  (criterios). Una caída de los criterios con PIM intacto señala un error de
  implementación; un criterio que el PIM no refleja, un error de interpretación aguas
  arriba.
- La capa DOCKER consume tokens (el plan de aceptación) y unos segundos por escenario.
- Los escenarios los escribe un agente: un escenario mal planteado puede dar un «no cumple»
  falso. El detalle por paso permite revisarlo; en R2-F5/F6 el usuario podrá corregirlos.

## Relación con los objetivos de la tesis

Da al OE1 (coherencia y corrección) su medida semántica: la conformidad con el PIM y el
cumplimiento de los criterios de aceptación del usuario, además de la ejecución.
