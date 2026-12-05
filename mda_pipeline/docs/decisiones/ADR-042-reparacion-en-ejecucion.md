# ADR-042 — Reparación en ejecución: la Macro‑QA devuelve al CODE los cuerpos del LLM que fallan

**Estado:** Aceptado (implementado el 15 de octubre de 2026, fase M4)
**Fecha:** 15 de octubre de 2026
**Origen:** plan de mejora M0–M6 del 14‑oct, defecto D12. Enmienda [ADR-008](ADR-008-unidireccionalidad-y-trazabilidad.md)
(pipeline unidireccional) y [ADR-012](ADR-012-macro-qa-capa-terminal.md) (la Macro‑QA informa y no repara).

---

## Contexto

Desde M2, casi todo el comportamiento del código sale del PIM: plantillas y OCL compilada. Lo que queda para el LLM
son los cuerpos que el traductor no deriva, como los informes agrupados o anular una factura devolviendo el stock. Ahí
aparecían los 5xx y los 422 sin traza que la Macro‑QA veía. Hasta ahora, ese hallazgo se informaba y la ejecución
terminaba (D12): el error tenía una causa conocida y la capa que lo produjo podía corregirlo, pero no se le daba la
oportunidad.

ADR‑012 descartó esa reparación porque era «retroceder», y ADR‑008 prohíbe el retroceso para que **cada capa reciba
una entrada ya fijada**. Esa es la propiedad que este ADR conserva. Lo que se reabre es la **salida** del CODE, que no
es entrada de ninguna capa anterior.

## Decisión

1. **Qué se repara** (`services/reparacion_en_ejecucion.fallas_reparables`). Una sonda se repara solo si el cuerpo de
   su operación lo escribió el LLM y además pasa una de estas cosas:
   - responde 5xx, salvo que la traza lo atribuya a la plantilla o a lo derivado;
   - responde un 422 que no se traza a ninguna precondición ni invariante;
   - responde un código de éxito distinto al declarado;
   - responde con éxito, pero la base no cumple sus postcondiciones (el oráculo OCL).

   **No se repara:**
   - un cuerpo derivado del PIM o un archivo de plantilla, que son deterministas: repetirlos da lo mismo;
   - un rechazo trazado a una regla, que es el comportamiento correcto ante los datos de la sonda;
   - un 422 del esquema de entrada;
   - una sonda sin dependencia, que es consecuencia de otra falla.
2. **Cómo** (`graph/pipeline._tras_la_macro_qa`, arista `docker_qa → code_agente`).
   - Si hay fallas reparables y queda cota, el grafo vuelve al CODE con una retroalimentación marcada `[MACRO_QA]`.
     Por cada operación, lleva la petición enviada, la respuesta, la traza del servicio (solo los marcos del proyecto
     y la excepción) y la postcondición incumplida.
   - La memoria C3 lee los identificadores de esas operaciones y pide **solo esos cuerpos**. Los demás se conservan
     del código aprobado.
   - El nuevo código pasa por el Micro‑QA del CODE con su propia cota, y la Macro‑QA vuelve a correr.
3. **Cota:** `MAX_REPARACIONES_EN_EJECUCION=2`, es decir, a lo sumo tres ejecuciones de la Macro‑QA. El costo máximo
   sigue siendo calculable: capas × cota más 2 × (CODE + Macro‑QA).
4. **Mismo instrumento en cada ronda.** El plan de aceptación se pide una vez y las rondas siguientes lo reutilizan
   (`plan_aceptacion`). Regenerarlo gastaría tokens y cambiaría lo que se mide entre rondas.
5. **Registro.** Cada ronda queda en `rondas_en_ejecucion`, con rutas, conformes, tasa real y lo que se devolvió al
   CODE. Así se separa lo que aporta la reparación (OE2) de lo que da la primera ejecución. La reparación del CODE se
   registra como `intento_reparacion` con `origen: "ejecucion"`.

### Por qué no rompe la unidireccionalidad

- **Ninguna entrada se reabre.** El CODE sigue recibiendo el mismo PSM, y el CIM, el PIM y el PSM no cambian. La
  Macro‑QA no es una capa que transforme: es un segundo verificador, dinámico, de la salida del CODE. El primero es su
  Micro‑QA estático.
- **Solo cambia lo que el LLM decidió.** El esqueleto M2T y los cuerpos derivados se regeneran idénticos.
- **Es la única arista hacia atrás.** La prueba de topología (`test_el_grafo_es_unidireccional`) la exceptúa por
  nombre y sigue prohibiendo cualquier otra.
- **Lo que viene del contrato no se repara aquí.** Si la causa está en el PIM, por ejemplo un rechazo de regla ante
  datos que la sonda no podía evitar, sigue siendo un hallazgo del informe y no una reparación.

## Resultados

Regresión de 1 corrida por caso, repetida seis veces. El detalle está en `diagnostico/regresion.md`:

| Corrida | Simple | Medio | Complejo | Lo que se corrigió después |
|---|---|---|---|---|
| M3 (referencia) | 1,00 | 1,00 | 0,93 | |
| c1 | 1,00 | 0,90 | PIM agotado | Reglas del PIM juntas; zona horaria del negocio |
| c2 | 1,00 | 1,00 | PIM agotado | Reglas base también juntas |
| c3 | 1,00 | 0,90 | 0,89 | Traza con el detalle; `append` en el Micro‑QA del CODE; invariante que impide una operación |
| c4 | 1,00 | 0,90 (de 0,70) | 0,93 | |
| c5 | 1,00 | 1,00 (aceptación 5/28) | 0,92 | Totales de la cabecera desde la entrada |
| c6 (cierre) | **1,00** | **1,00** | **0,82** | (M5: sondas de salida sin existencia) |

- **La reparación en ejecución funciona.** En el medio c4, `issue_invoice` respondía 500. Una ronda la corrigió y la
  tasa pasó de 0,70 a 0,90 sin tocar ningún otro cuerpo.
- **Su eficacia depende de lo que recibe.** En el complejo c3 volvió dos veces sin éxito, porque la traza no decía qué
  campo faltaba. Ahora lo dice, y ese caso ya lo atrapa el Micro‑QA del CODE antes de Docker.
- **Las corridas sacaron a la luz seis defectos que M4 no repara**, porque están en lo determinista o en el PIM:
  - la validación por etapas del PIM y el conteo engañoso de errores;
  - la zona horaria;
  - una contradicción entre invariantes y operaciones (en 8 de 59 PIM grabados);
  - el subtotal de una cabecera calculado antes de sus líneas;
  - el `append` que no veía el Micro‑QA del CODE.

  Se corrigieron en la misma fase, cada uno con su prueba.
- **La salvedad del cierre.** Las 3 rutas que fallan en el complejo c6 son rechazos de regla verificados ante datos de
  sonda sin existencia, sin ningún defecto. Su corrección es lo primero de M5.

Costo con la tarifa «pico» de DeepSeek: $0,03 el simple, $0,08–0,12 el medio y $0,08–0,17 el complejo. Una ronda en
ejecución agrega entre 60 y 90 segundos.

## Consecuencias

- **Métricas del OE2.** Hay dos tasas por corrida: la de la primera ejecución y la final. Su diferencia mide la
  autocorrección en ejecución, y el número de rondas es una variable más del experimento, junto con la cota.
- **Revisión humana.** Con revisión activada, el código reparado vuelve a pasar por el revisor del CODE antes de la
  Macro‑QA siguiente.
- **Lo que no resuelve.** Un cuerpo que el LLM no logra corregir en 2 rondas queda como está, y el informe final lo
  muestra. Tampoco se elige la mejor ronda: el código final es el de la última, aunque las demás operaciones no
  cambian.
