# ADR-045 — Frontera de alcance e inspección de requisitos

**Estado:** Aceptado (implementado el 16 de octubre de 2026, durante M5)
**Fecha:** 16 de octubre de 2026
**Origen:** pedido del usuario al revisar dos casos nuevos (farmacia y kárdex de llantas) que piden «generar facturas
electrónicas» y «llevar la contabilidad». Amplía [ADR-027](ADR-027-cim-en-dos-pasos.md) (CIM en dos pasos) y
[ADR-043](ADR-043-conformidad-omg.md) (metamodelos derivados de Pydantic). El número 044 queda para el ADR de M5.

---

## Contexto

Los textos de las PYME piden cosas que el alcance de la tesis excluye ([alcance](../alcance.md)): enviar la factura al
SRI, cobrar con pasarela de pago o llevar la contabilidad. Hasta ahora nada en el pipeline lo decía. El agente de
requisitos convertía la petición en requisito o la ignoraba sin dejar constancia, y el dueño del negocio no sabía qué
iba a recibir y qué no. Además, una frontera que solo vive en un prompt no forma parte del modelo: no se traza, no se
valida y no llega al metamodelo.

## Decisión

1. **La frontera es parte del metamodelo.** `RequisitosArtifact.fuera_de_alcance` es una lista de `ExclusionAlcance`.
   Cada exclusión lleva la cita de las palabras del negocio, una `categoria`, el motivo y la alternativa (lo que el
   sistema sí hace en su lugar). El CIM la recibe tal cual en el ensamblado, y su validador impide cambiarla en el
   segundo paso (`_requisitos_aprobados_intactos`). `cim.ecore` se regenera con ambas metaclases.
2. **Un catálogo único.** `CategoriaExclusion` y su descripción (`CATALOGO_EXCLUSIONES`) viven en el esquema:
   integración externa, otra funcionalidad, otra plataforma, autenticación federada, estados complejos, tiempo real y
   analítica compleja. Al agente de requisitos le llega por el esquema de la salida estructurada. Al chat le llega
   por la variable opcional `alcance` del paquete EDITOR, porque el chat ve el artefacto como JSON libre. La UI solo
   repite las etiquetas.
3. **El LLM interpreta y un Micro-QA determinista valida.** Cada exclusión que genera el agente tiene que citar un
   fragmento del texto del negocio, con sus aclaraciones (`_citas_en_el_texto`): el agente no puede inventar
   fronteras. Las ediciones del usuario o del chat no se comprueban, porque quien las aprueba es el usuario.
4. **Inspección de requisitos.** La revisión de la capa REQUISITOS, con su chat, es el momento en que el dueño acuerda
   qué cubre el sistema (los RF), qué no cubre (`fuera_de_alcance`) y qué falta aclarar (las preguntas), antes de
   construir el CIM. Las versiones en Atlas: REQUISITOS v2, CIM v6 (no modela lo que está fuera) y EDITOR v2 (resume
   qué cubre y qué no, y registra lo que se pide fuera).
5. **Aclaraciones congeladas para medir.** En modo automático nadie responde las preguntas. Por eso un caso de texto
   breve trae `aclaraciones.json`, con las preguntas del agente de requisitos y las respuestas de su autor. La hoja
   de aceptación las congela con su SHA-256, y `run_e2e` las agrega al texto con la misma función que usa el flujo
   humano.

Junto con esto, `CategoriaCalidad` pasa a las 9 características de ISO/IEC 25010:2023. Es el borrador de REQUISITOS
del 2-oct del usuario. Los nombres de 2011 (rendimiento, usabilidad, portabilidad) se aceptan como alias, y el
metamodelo los anota para que el XMI de corridas anteriores siga exportándose.

## Consecuencias

- Las corridas desde la UI muestran la frontera en la revisión de REQUISITOS y en el CIM. Las corridas anteriores, sin
  frontera, cargan igual (lista vacía).
- La regresión de los tres casos de desarrollo corre con los prompts nuevos. Esa regresión es la línea base, y debe
  correr después de este cambio y antes del congelamiento del 1-nov.
- Lo que queda fuera no genera operaciones, rutas ni criterios de aceptación: ninguna capa posterior al CIM lo recibe.

## Enmienda (17 de octubre): preguntas trazadas a la lista

En 76 de 78 corridas guardadas, el agente de requisitos hizo exactamente 6 preguntas, el máximo que pedía el prompt
(«entre 0 y 6»). El modelo tomaba el tope como objetivo: rellenaba con dudas menores y aun así omitía las que deciden
un criterio, como si se puede vender más de lo que hay.

- `PreguntaAclaratoria.afecta` lista los RF o RNF que cambiarían según la respuesta. El Micro-QA rechaza una pregunta
  pendiente que no cita ninguno, o que cita uno que no existe; como las citas de las exclusiones, solo se exige a lo
  que genera el agente. Es opcional en el esquema para que carguen los artefactos y aclaraciones anteriores.
- REQUISITOS v4 ya no da un número: pide solo las dudas que cambian la lista y pone la regla de existencia como
  ejemplo de prioridad.
- Sobre los 6 casos, el número varía entre 6 y 8 y cada pregunta queda trazada. Dos límites: el número tiende ahora al
  tope del esquema (8), y la traza la declara el modelo, así que el Micro-QA comprueba que exista, no que sea cierta.
  En `tienda_mascotas`, el agente siguió sin preguntar por la existencia negativa; su `aclaraciones.json` la incluye
  como pregunta del analista.
