# ADR-060: Regla de selección por exactitud y su aplicación a todas las capas con LLM

**Estado:** Aceptado (10 de noviembre de 2026). La parte de los agentes auxiliares se registra **antes** de generar
cualquier ensayo; la parte del OE3 es un reanálisis declarado de datos ya vistos.
**Fecha:** 10 de noviembre de 2026
**Origen:** reunión 04 con el tutor y decisión del autor del 10-nov: la regla del OE3
priorizaba al candidato más barato que cumplía umbrales; debía priorizar al que mejor resultado da.
**Relacionado:** [ADR-056](ADR-056-juez-llm-en-el-oe3.md), `benchmarks/umbrales_v3.json`,
[ADR-052](ADR-052-catalogo-cerrado-de-patrones.md), `diagnostico/oe3_regla_r4.py`.

---

## Contexto

La regla registrada del OE3 (`umbrales_v3`, cerrada el 5-nov) era una escalera por costo: se elegía el candidato más
barato que cumplía todos los umbrales. Con ella salieron CIM `deepseek-flash`, PIM `deepseek-flash` y CODE
`gpt-6-luna`, este último solo por el orden de la escalera aunque `deepseek-flash` lo igualaba o superaba en todo.
Además, cinco capas con LLM (REQUISITOS, ARQ, PATRONES, DOCKER y EDITOR) no tenían comparación.

## Decisión

### Regla de selección (lexicográfica)

1. **Viabilidad.** Un candidato es viable si su validez es ≥ 0,90 y su costo por artefacto válido es **≤ 5 veces** el
   del candidato más barato de esa capa (tope A). Justificación: la pila completa debe ser sostenible para una pyme y
   una ventaja de exactitud en un artefacto intermedio no garantiza una mejor aplicación final.
2. **Exactitud.** Entre los viables gana el de mayor exactitud observada. La exactitud es la métrica principal que
   cada capa ya tenía: CIM y PIM, F1 del juez `claude-opus-5-5` (oficial, con sus defectos conocidos declarados:
   el juez del CIM exigía RNF que el agente no escribe; el del PIM no recibió los permisos por rol); CODE, aceptación
   relativa (min(1, aceptación / ancla del caso)), determinista.
3. **Empate.** Dos candidatos empatan si la diferencia de exactitud con el mejor no es concluyente: el IC95 por
   bootstrap pareado sobre casos (10 000 remuestreos) incluye 0, o la diferencia absoluta es < 0,02.
4. **Desempate:** menor costo por artefacto válido; luego menor latencia mediana.
5. **Incertidumbre:** se informan el IC95 de cada exactitud y de cada diferencia, y se advierte cuando no permiten
   una conclusión sólida.

### Reanálisis del OE3 (declarado)

Aplicada a los 216 ensayos de `oe3-v3` sin nuevas llamadas (`diagnostico/oe3/regla_r4.md`):

| Capa | Viables (tope A) | Mayor exactitud | Resultado |
|---|---|---|---|
| CIM | luna, flash, v4-pro (sol 20,3×) | flash 0,919; frente a luna +0,020, IC95 [0,007; 0,034] | **deepseek-flash** |
| PIM | flash (luna y v4-pro con validez 0,83; sol 9,8×) | flash 0,909 | **deepseek-flash** |
| CODE | luna, flash, v4-pro (sol 17,6×) | flash 1,000; empata con luna (+0,011, IC95 [0; 0,032]) y v4-pro | **deepseek-flash** (menor costo y latencia) |

Respecto de la selección registrada, solo cambia CODE (`gpt-6-luna` → `deepseek-flash`). Esta selección es la que usa
la plataforma desde ahora; la de `umbrales_v3` se conserva y se informa. Verificación de desarrollo en el caso
tienda_rural (`run-20261110-202647-3aa61a`, CIM luna, PIM sol, CODE flash): 13/22 criterios de la hoja congelada frente
a 20/22 de la corrida 1 (flash, flash, luna), con 12 cuerpos escritos por el LLM frente a 5; una sola corrida con tres
cambios a la vez, por lo que no se atribuye a una capa.

### Agentes auxiliares (registro previo a los datos)

- **Candidatos:** `gpt-6-luna`, `deepseek-flash`, `deepseek-v4-pro`, `gpt-6.1-sol`. Anthropic solo juzga.
- **Casos y entradas:** los seis de `CASOS_OE3`, entradas congeladas **v5** (`benchmarks/referencias/<caso>/v5`).
  REQUISITOS recibe `requisitos.txt`; ARQ, CIM y PIM; PATRONES, CIM, PIM y el estilo del PSM.
- **Repeticiones:** 3 por modelo y caso (72 ensayos por agente; 216 en total). Experimento `oe3-aux`.
- **Regla:** la de arriba, con estas exactitudes:

| Capa | Exactitud | Notas |
|---|---|---|
| REQUISITOS | F1 del juez Opus | El texto del dueño se segmenta de forma determinista en oraciones numeradas (`T-01`…). Cobertura: cada oración `cubierto` (por un RF, RNF, pregunta abierta o fuera de alcance), `parcial`, `ausente` o `contexto` (no pide nada; no cuenta). Fidelidad: cada RF y RNF `trazado`, `inventado` o `contradice`. Prompt `benchmarks/juez_prompts/requisitos.md`. Control: `claude-sonnet-5-5` sobre una muestra estratificada del 20 %; si la kappa ponderada Opus–Sonnet es < 0,60, el juez pasa a informativo y la exactitud es la estabilidad (1 − coeficiente de variación del n.º de RF entre repeticiones). |
| ARQ | Estabilidad: fracción de casos en que las 3 repeticiones recomiendan el mismo estilo | No hay verdad de referencia del estilo (la recomendación de `prueba_arq.py` también sale del LLM) y el usuario elige en la revisión. Informativo: acuerdo con el estilo mayoritario de los 12 ensayos del caso. |
| PATRONES | Estabilidad: Jaccard medio entre repeticiones del conjunto de reglas encapsuladas como Strategy | Validez incluye el catálogo cerrado de ADR-052. |

### Capas que quedan fijas en `deepseek-flash`

- **DOCKER:** el arranque es determinista; el LLM solo traduce los criterios de aceptación a escenarios HTTP. Es parte
  del instrumento (Macro-QA); cambiarlo cambia la medida de todos los candidatos, por eso el OE3 también lo fijó.
- **EDITOR (chat):** su calidad depende de una conversación con una persona y no tiene medición automática.

## Consecuencias

- `MODELOS_POR_CAPA` pasa a CIM, PIM y CODE `deepseek-flash`, más los ganadores auxiliares, antes del congelamiento
  `plataforma-oe4-final`; todas las corridas oficiales del OE4 los usan.
- El Cap. 6 presenta la regla, el reanálisis con la selección registrada al lado y la advertencia de que se adoptó
  después de ver los datos del OE3.
- Limitaciones: jueces de la misma familia; ARQ y PATRONES se eligen por estabilidad, no por acierto; el tope se fijó
  después de ver los costos del OE3.

## Resultado de los auxiliares (10 de noviembre de 2026)

Experimento `oe3-aux`: 216 ensayos, todos válidos (`diagnostico/oe3/seleccion_aux.json`). Generación ≈ 1,5 USD; juez
Opus sobre REQUISITOS (72 ensayos y 6 anclas) y Sonnet sobre la muestra del 20 % (16 ensayos y 6 anclas).

Incidente: OpenAI se quedó sin crédito dos veces durante PATRONES (error 429 `credit_balance_exhausted`); 15 y luego 3
ensayos de luna y sol quedaron registrados como agotados con 0 tokens, sin llegar al modelo. Se respaldaron
(`benchmarks/resultados/oe3-aux-patrones-sin-credito{,-2}.json`), se borraron del registro y se repitieron tras la
recarga, igual que el incidente de DeepSeek del OE3.

**Juez:** kappa ponderada Opus–Sonnet 0,825 (675 pares, 22 artefactos) ≥ 0,60: el juez entra en la regla de REQUISITOS.
Acuerdo en las oraciones de contexto: 0,839.

| Capa | Exactitud del elegido (IC95) | Comparación con el siguiente viable | Elegido |
|---|---|---|---|
| REQUISITOS | F1 0,972 [0,938; 0,993] | +0,047 frente a flash, IC95 [0,013; 0,081]; +0,027 frente a v4-pro, IC95 [0,005; 0,049]; sol (0,970) no viable por costo (17,8×) | **gpt-6-luna** |
| ARQ | estabilidad 1,000 | flash 0,833, diferencia no concluyente (IC95 [0; 0,5]); luna es además el más barato; v4-pro (5,2×) y sol (20,3×) no viables | **gpt-6-luna** |
| PATRONES | estabilidad 0,889 [0,667; 1,0] | luna y v4-pro 1,000, diferencia no concluyente (IC95 [0; 0,333]): empate y decide el costo; sol no viable (21,3×) | **deepseek-flash** |

Advertencia: en ARQ y PATRONES la estabilidad se mide sobre 6 casos y las diferencias no son concluyentes; en PATRONES
luna y flash son equivalentes en la práctica.

`MODELOS_POR_CAPA` queda: REQUISITOS y ARQ `gpt-6-luna`; CIM, PIM, PATRONES y CODE `deepseek-flash`; DOCKER y EDITOR
`deepseek-flash` por defecto.
