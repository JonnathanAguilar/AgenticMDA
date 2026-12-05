# ADR-041 — PIM mejor de N con selección determinista y reparación con historial

**Estado:** Aceptado (implementado el 15 de octubre de 2026, fase M3)
**Fecha:** 15 de octubre de 2026
**Origen:** plan de mejora M0–M6 del 14‑oct, defecto D13 y la varianza del PIM. Amplía
[ADR-028](ADR-028-reparacion-con-la-respuesta-rechazada.md) (la reparación adjunta la respuesta rechazada).

---

## Contexto

La varianza de los resultados nace en el PIM, la capa que concentra la semántica. Con el mismo código y el mismo
modelo, el complejo osciló entre 0,41 y 0,94 desde C2. En M0 y M1 se perdieron corridas porque el PIM agotó su cota
oscilando: el intento 2 corregía el error B reintroduciendo el A, que el intento 1 ya había corregido. Había dos
causas:

- **D13. La reparación solo llevaba el error vigente** (`build_repair_prompt`). El modelo no sabía qué había
  corregido antes.
- **Una sola muestra por intento.** Con temperatura 0, un PIM que nace mal se repara a partir de ese PIM. Y entre
  dos PIM válidos no hay preferencia, aunque uno deje el doble de cuerpos para el LLM, que es donde aparecen los
  4xx y 5xx de la Macro‑QA (D11).

La literatura reciente respalda generar varias candidatas y elegir con verificadores: la autoconsistencia
multi‑perspectiva (MPSC, ACL 2024) sube entre 6 y 16 puntos en código. Con el Micro‑QA determinista, el pipeline puede
elegir sin otro LLM como juez.

## Decisión

1. **Mejor de N en cada ronda del PIM** (`agents/seleccion.py`, `CANDIDATOS_PIM=3`).
   - Cada intento genera K candidatos en paralelo. En una reparación, los K corrigen al rechazado elegido.
   - El candidato 0 usa la temperatura configurada. Los demás usan `TEMPERATURA_CANDIDATOS=0.7` si el motor fija una
     menor; DeepSeek fija 0. Los motores sin temperatura, los de razonamiento, ya muestrean y se usan tal cual. Con
     K=1 el comportamiento es exactamente el anterior.
   - Una regeneración pedida por el revisor humano pide un solo candidato: el humano ya dijo qué cambiar.
2. **Selección determinista.** Cada candidato pasa por el mismo Micro‑QA que luego aprueba (`graph/nodes._validar`).
   Se elige con esta regla, en orden:
   1. válido antes que rechazado;
   2. entre los válidos, el puntaje del PIM (`agents/pim_agent.PuntajePIM`):
      - que la transformación PIM→PSM lo acepte;
      - menos operaciones cuyo cuerpo escribiría el LLM, con las mismas transformaciones del pipeline
        (`pim_a_psm` y `derivar_cuerpos`);
      - más reglas del CIM formalizadas como invariantes;
   3. entre los rechazados, uno con candidato antes que uno truncado, y este antes que un fallo de transporte; luego
      el de menos errores;
   4. a igualdad, el de menor índice.

   La selección es código. La transformación sigue siendo CIM→PIM, y el Micro‑QA, el mismo.
3. **Reparación con historial** (`agents/base.con_historial`, estado `historial_rechazos`).
   - La reparación lleva el error vigente y, después, los rechazos anteriores de la capa (hasta 3, de 1.500
     caracteres cada uno), con la instrucción de no reintroducirlos.
   - El historial se vacía al aprobarse la capa.
   - Aplica a todas las capas generadas por un LLM. En el CODE el historial viaja aparte: el C3 lee del error
     vigente qué operaciones volver a pedir, y los anteriores no deben ampliarlas.
4. **Defecto del traductor encontrado en la regresión** (`cuerpos._persistir_alta_antes_de_leerla`).
   - En un alta, `E.allInstances()` en una postcondición habla del estado posterior, que incluye la fila nueva.
   - El cuerpo derivado escribía la fila al final, así que el costo promedio «de todas las entradas del material» no
     la contaba. Con la primera entrada, la suma de cantidades daba 0 y la API respondía 500.
   - La fila se persiste justo antes de la primera asignación que consulta su tabla. No se persiste antes, porque las
     asignaciones previas pueden dar valor a columnas obligatorias de la propia fila. Aplica en los dos estilos.

## Costo

Un PIM cuesta K veces más por ronda, en tokens. En tiempo no, porque los candidatos van en paralelo. En la regresión
con DeepSeek, el PIM pasó de alrededor de $0,005 a $0,008–0,04 por caso, y la corrida completa costó entre $0,013 y
$0,07.

## Resultados

Regresión de 1 corrida por caso, deepseek‑flash, con la tasa real por corrida:

| Corrida | Qué se probó | Simple | Medio | Complejo |
|---|---|---|---|---|
| M2 c2 (referencia) | | 1,00 | 0,90 | 0,86 |
| M3 c1 | N candidatos solo en el primer intento | 1,00 | 0,78 | 0,92 |
| M3 c2 | N candidatos en cada ronda | 1,00 | 0,92 | 0,64 |
| M3 c3 | Más el arreglo del traductor (cierre) | **1,00** | **1,00** | **0,93** |

- **c1.** Ni el medio ni el complejo tuvieron un candidato válido en la primera ronda, así que el puntaje no llegó a
  aplicarse. El medio reparó un PIM con 5 cuerpos para el LLM, y sus 2 fallas vinieron de ellos. Por eso la selección
  pasó a cada ronda.
- **c2.** El complejo cayó por un cuerpo **derivado**, no del LLM: el alta que consulta su propia tabla (decisión 4).
  Su 500 arrastró además la consulta de entradas.
- **c3.** La única falla del complejo es la sonda de una merma sin existencia, que la regla rechaza con razón (se
  trata en M5). En el simple, el plan de aceptación agotó sus intentos por una caída de conexión durante una
  suspensión del equipo; no afecta a la tasa.

Lo que hizo la selección en las 9 corridas:

- **5 de las 9 corridas tuvieron candidatos con resultados distintos en la primera ronda:** al menos uno fue rechazado,
  o los válidos puntuaron distinto.
- **Sin el mejor de N habrían necesitado reparación** el simple c2 y el medio c2, cuyo candidato 0 fue rechazado.
- **En el simple c1 eligió el PIM con 0 cuerpos para el LLM** frente a dos con 2.
- **En el complejo c3 los 3 candidatos de la segunda ronda fallaron la misma regla:** `report_month` no se usaba en
  ninguna condición. Es un defecto sistemático del prompt, no de varianza.

Costo de cierre por corrida: $0,016 el simple, $0,033 el medio y $0,087 el complejo. El PIM es entre el 50 y el 72 %
del total.

## Consecuencias

- **Lo que muestra cada ronda.** El evento `generacion_terminada` del PIM trae `seleccion`: el puntaje, los errores y
  la retroalimentación de cada candidato, y cuál se eligió. Es la evidencia para la tesis de que la selección cambia
  el resultado.
- **Parámetros del experimento.** `CANDIDATOS_PIM` es una variable del OE2, junto con la cota de reparación (Kiecker
  et al., 2026). El arnés del OE3 usa la misma ronda (`generate_pim`), de modo que mide lo mismo que el pipeline.
- **Lo que no resuelve.** Si los K candidatos fallan la misma regla, el defecto es sistemático: hay que corregir el
  prompt, no muestrear más. Un PIM válido pero no transformable sigue aprobándose si no hay otro mejor; rechazarlo en
  el Micro‑QA del PIM queda abierto.
