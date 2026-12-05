# ADR-027 — El CIM en dos pasos: requisitos aprobados y modelo del negocio

**Estado:** Aceptado (implementado el 2 de octubre de 2026)
**Fecha:** 2 de octubre de 2026
**Fase:** E1 de la estrategia «del lenguaje natural a un sistema que cumple lo pedido»
**Reemplaza:** la capa ACLARACIONES del ADR-025
**Complementa:** ADR-005 (esquema del CIM), ADR-019 (revisión humana) y ADR-025

---

## Contexto

Con el ADR-025, el agente CIM generaba todo de una vez: dominio, glosario, actores,
historias, reglas y, además, los requisitos funcionales y no funcionales. El usuario
revisaba el resultado completo. Eso tenía tres problemas:

- **La lista de requisitos no era un contrato.** Salía junto con el resto del modelo y
  podía cambiar en cada regeneración del CIM. Las capas siguientes no tenían una lista
  fija contra la cual comprobar lo que hacían.
- **Los requisitos no decían cómo comprobarlos.** Un RF tenía un enunciado y las
  historias que cubría, pero ningún criterio de aceptación. Sin criterios, no se puede
  medir si el sistema generado cumple lo pedido, que es lo que el OE4 llama «cobertura
  de pruebas funcionales».
- **Las dudas iban en una capa aparte.** El agente clarificador preguntaba antes del
  CIM y solo con revisión humana, de modo que el registro de capas cambiaba según el
  modo.

Los tutores validaron el 2 de octubre de 2026 el primer punto de la estrategia: dividir
el CIM en «requisitos aprobados» y «modelo de negocio», con las aclaraciones integradas
en el primer paso.

## Decisión

### 1. Primer paso: la capa REQUISITOS

Es la primera capa del pipeline, también en modo automático. Su artefacto
(`schemas/layers/requisitos.py`) tiene tres listas:

- **`requisitos_funcionales[RF-NN]`**: enunciado y `criterios_aceptacion` (al menos
  uno, ninguno en blanco). Cada criterio describe una situación y lo que se observa
  desde fuera del sistema, para que después se pueda convertir en una prueba.
- **`requisitos_no_funcionales[RNF-NN]`**: como en el ADR-025 (categoría ISO/IEC 25010,
  enunciado y `criterio_medible` opcional, sin cifras inventadas).
- **`preguntas[PA-NN]`**: las dudas que el texto no permitió resolver, con el esquema
  de las aclaraciones del ADR-025. Son de 0 a 8: si el texto es claro, no hay preguntas.
  Mientras no se respondan, el agente resuelve la duda con la interpretación más simple.

En la revisión el usuario añade, edita o borra requisitos y criterios, responde las
dudas y aprueba. Si sus respuestas cambian la lista, puede pedir que el agente la
regenere con ellas («Regenerar la lista con mis respuestas»): la edición viaja como
punto de partida, igual que cualquier regeneración del ADR-019.

### 2. Segundo paso: el modelo del negocio

El agente CIM recibe el texto del negocio (con el bloque de respuestas, si las hay) y
la lista aprobada en una variable nueva del prompt, `aprobados`. Genera un
`ModeloNegocio`: dominio, resumen, glosario, actores, historias y reglas. Cada historia
cita en `requisitos` los RF que realiza.

El Micro-QA de este paso recibe la lista aprobada como contexto y comprueba:

- que cada historia cita al menos un RF, y solo RF aprobados;
- que cada RF aprobado tiene al menos una historia que lo realiza;
- las reglas de coherencia de siempre (actores, glosario, unicidad).

### 3. El CIM que se guarda es el ensamblado

`ensamblar_cim` une el modelo del negocio con la lista: cada RF recibe en `historias`
las historias que lo citan, y los RNF pasan tal cual. El resultado es un `CIMArtifact`
con la misma forma que antes, más los criterios de cada RF. Por eso el PIM, el
arquitecto, las métricas y las referencias no cambian.

Para esto `LayerSpec` admite tres campos nuevos: `esquema_aprobado` (el contrato del
artefacto guardado, si no es el que genera el modelo), `ensamblar` (la transformación
tras el Micro-QA) y `desensamblar` (la inversa, para que una regeneración parta de la
forma que el agente genera). Una edición humana del CIM se valida contra el `CIMArtifact` con la
lista aprobada como contexto: **los requisitos no se pueden cambiar en el segundo
paso**. Solo se puede elegir qué historias realizan cada uno.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Mantener la capa ACLARACIONES y añadir REQUISITOS después** | Tres pasos de revisión antes de modelar nada. Las dudas tienen sentido junto a la lista que modifican, y así el usuario las responde viendo lo que el agente supuso. |
| **Guardar el CIM sin RF/RNF y que las capas siguientes lean la lista aparte** | Cambiaría el PIM, el arquitecto, las métricas F1 y las referencias, sin aportar nada: el CIM de la OMG incluye los requisitos. |
| **Que el CIM repita la lista y validar que no cambió** | El modelo tendría que copiar texto sin alterarlo, que es justo lo que suele fallar. Generar solo el enlace historia → RF y ensamblar después es determinista. |
| **Criterios de aceptación en formato Gherkin (Dado/Cuando/Entonces)** | Más estructura de la que el dueño del negocio puede revisar con comodidad. La fase de pruebas de aceptación puede derivar esa forma desde texto libre verificable. |

## Consecuencias

- La lista aprobada es el contrato del resto del pipeline y la base de las pruebas de
  aceptación (fase 2 de la estrategia).
- El pipeline automático tiene una capa más (REQUISITOS) y su topología ya no depende
  del modo: con o sin revisión humana, las capas son las mismas.
- Nuevas versiones de prompts en Atlas: **REQUISITOS v1** y **CIM v2** (variable
  `aprobados`). La CIM v1 usa solo `requisitos`: si se reactivara, la ejecución fallaría
  con un error explícito de variables.
- Los prompts de ACLARACIONES siguen en Atlas porque las ejecuciones anteriores citan
  sus versiones, pero ya no se listan ni se resuelven.
- El arnés del OE3 suma el agente REQUISITOS. El agente CIM toma la lista aprobada de
  la referencia del CIM (`requisitos_de_cim`): con las referencias v1, que no tienen
  RF, falla con un error explícito hasta tener las referencias v2.
- Las ejecuciones anteriores a esta decisión tienen un artefacto ACLARACIONES que la
  interfaz ya no muestra en su propia pestaña; el CIM de esas ejecuciones se sigue
  viendo, con sus RF sin criterios.

## Relación con los objetivos

- **OE1:** la trazabilidad pasa a ser RF (con criterios) → HU → OP → ruta, y el
  contrato RF queda fijo desde la aprobación.
- **OE4:** los criterios de aceptación son la entrada de la medida principal, la tasa de
  requisitos satisfechos.
