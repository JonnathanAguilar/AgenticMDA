# Matriz de trazabilidad: objetivos específicos, resultados y conclusiones

> Estado al 1 de octubre de 2026. El OE1 está medido; el OE2 se mide en la corrida final
> (R1-F10), con los prompts y contratos de la reunión 01. El OE3 tiene su
> instrumento construido, sus precios registrados y un **piloto ejecutado** (Fase 9a);
> falta la corrida con repeticiones que permita seleccionar (Fase 9b). Todas las
> cifras provienen de archivos del repositorio, citados en la sección 2.

---

## 1. Matriz

| **Objetivo Específico** | **Resultado(s) asociado(s)** | **Figura/Tabla asociada** | **Conclusión derivada** |
|---|---|---|---|
| **OE1.** Diseñar la arquitectura multi-agente definiendo sus roles, flujos y contratos de datos intermedios; validando teóricamente su viabilidad y trazabilidad mediante el método formal de análisis arquitectónico ATAM. | - La evaluación ATAM identifica 9 enfoques arquitectónicos, 13 escenarios de calidad y expone 5 no-riesgos, 5 puntos de compromiso, 6 de sensibilidad y 7 riesgos<br>- Los contratos detectan el **100 % (47/47, 47/47, 45/45)** de las mutaciones estructurales, de coherencia y de ejecución, sin falsos negativos<br>- **0 de 8–11** mutaciones semánticas detectadas por caso<br>- La trazabilidad es obligatoria por contrato: una ruta sin origen resoluble es un rechazo, no una advertencia | Tabla 1 (mutaciones por capa y clase)<br>Tabla 2 (árbol de utilidad)<br>Tablas 3–6 (sensibilidad, compromisos, riesgos, no-riesgos)<br>Fig. 1 (grafo del pipeline) | La arquitectura es **viable y trazable por construcción**: ninguna transición ocurre sin validación y todo artefacto aprobado declara su procedencia. Su techo también queda establecido: la verificación es **estructural, no semántica**, de modo que el sistema garantiza software que se construye y arranca, no software que hace lo que el negocio pidió |
| **OE2.** Implementar el pipeline automatizado utilizando un orquestador de agentes, incorporando un mecanismo de autocorrección para asegurar transiciones válidas sintácticamente entre las capas del modelo. | *Pendiente de la corrida final (R1-F10).* Medidas previstas por agente:<br>- éxito al primer intento frente a éxito final, con IC 95 % de Wilson (ganancia del bucle)<br>- intentos consumidos y agotamiento de la cota<br>- taxonomía de los rechazos: forma frente a regla de coherencia<br>- tokens gastados en reparación | Tabla 7 (validez e IC de Wilson)<br>Tabla 8 (intentos y taxonomía)<br>Tabla 9 (tokens y latencia)<br>Tabla 10 (P/R/F1 por tipo de elemento) | *Pendiente.* La conclusión dirá cuánto de la validez final se debe al bucle de autocorrección y cuánto cuesta |
| **OE3.** Seleccionar el modelo LLM idóneo como motor de razonamiento del sistema mediante una evaluación comparativa, midiendo su capacidad para respetar esquemas estrictos de datos y su consistencia iterativa. | **Preliminar (piloto, n = 1 por celda; 72 ensayos, 6,57 USD).**<br>- Dos de los seis modelos previstos ya no existen y **`claude-opus-5-5`, el modelo actual de Anthropic, no es compatible con la arquitectura**: rechaza el `tool_choice` forzado que exige la salida estructurada<br>- **Cuatro de los seis no admiten `temperature`**: se pierde el control del determinismo salvo en DeepSeek<br>- Los seis levantan un servicio que arranca y responde (**Macro-QA 3/4**); ninguno alcanza 4/4<br>- **El costo no compra calidad**: `claude-opus-5` cuesta 76× lo que `deepseek-flash` y no le gana en calidad media; `deepseek-v4-pro` lidera PIM (0,620), PSM (0,804) y conformidad de rutas (0,299) con un CPAV 19× menor<br>- **Los 5 agotamientos se concentran en el PSM** | Tabla 11 (catálogo y compatibilidad)<br>Tabla 12 (validez, calidad y CPAV por modelo)<br>Tabla 13 (Macro-QA del CODE)<br>Tabla 14 (tarifas con fuente y fecha)<br>*Pendientes:* Fig. 3 (frontera de Pareto), selección por agente | *Sin selección todavía.* Con n = 1 no hay intervalos y la regla no puede aplicarse. Lo que el piloto **sí** sostiene: la restricción de salida estructurada que da la garantía del OE1 **excluye a los modelos más nuevos**, y la relación precio–calidad entre motores no es monótona, que es justamente lo que el OE3 debe cuantificar |

---

## 2. Evidencia por objetivo

### 2.1 OE1 — Arquitectura, contratos y trazabilidad

**Instrumento.** Dos piezas independientes. La **validación teórica** es el recorrido
completo de ATAM sobre la arquitectura de las fases 1 a 8b
([`docs/analisis-atam.md`](../analisis-atam.md)): impulsores del negocio, nueve enfoques
arquitectónicos atados cada uno a su ADR, árbol de utilidad con trece escenarios
priorizados por (importancia, dificultad), análisis de los prioritarios en las seis partes
canónicas y las cuatro tablas de hallazgos. La **validación empírica** son las pruebas de
mutación: un catálogo de 57 mutaciones que altera deliberadamente las referencias
congeladas y mide qué proporción detiene el contrato
([`benchmarks/mutaciones.py`](../../benchmarks/mutaciones.py)).

**Resultados.** El 100 % de las mutaciones detectables —estructurales, de coherencia y de
ejecución— es detectado en los tres casos, sin falsos negativos. Ninguna de las semánticas
lo es, y así estaba previsto: un contrato estructural verifica forma, no intención. Las
tres referencias congeladas levantan un servicio real hasta el **nivel 3 de 4** de la
Macro-QA y el proyecto de referencia del ADR-016 alcanza el **4 de 4**.

**Lo que sostiene la conclusión.** La viabilidad se apoya en cinco no-riesgos verificados
—entre ellos que ninguna transición ocurre sin validación y que un artefacto aprobado es
inmutable— y la trazabilidad, en que el contrato del PSM **obliga** a declarar el origen de
cada ruta y la procedencia de cada campo: la cobertura es del 100 % en todo artefacto
aprobado porque lo contrario no se aprueba. El precio está igualmente documentado: la
rigidez del contrato costó cinco defectos reales en la Fase 8b, recogidos en el compromiso
T-1.

**Fuentes:** `benchmarks/resultados/mutaciones_<caso>_v1.json`, producidos con
`python benchmarks/run_mutaciones.py --referencias benchmarks/referencias/<caso>/v1`;
`python scripts/verificar_referencias.py --macro-qa`.

### 2.2 OE2 — Autocorrección y validez de las transiciones

**Instrumento.** Experimento `oe2-v2` de la corrida final: los seis agentes con modelo
(CIM, PIM, ARQ, PSM, PATRONES, CODE) × los casos del corpus × 5 repeticiones, con
`deepseek-flash` como motor único. Cada agente recibe como entrada el artefacto **de
referencia** v2 de la capa anterior, congelado y sellado con SHA-256, de modo que la
validez que se mide es la del agente ensayado. Comparar el éxito al primer intento con el
éxito final atribuye la validez a su causa: lo que el modelo acierta solo o lo que el
Micro-QA le hace reparar.

**Fuentes (al ejecutarse):** `benchmarks/resultados/oe2-v2.json` y la colección `ensayos`
de Atlas (`experimento: "oe2-v2"`), producidos con
`python benchmarks/run_agent_eval.py --experimento oe2-v2 --modelos deepseek-flash --version v2 --repeticiones 5 --si`.
Las tablas 7, 8 y 9 se generan con `scripts/generar_tablas.py`.

### 2.3 OE3 — Selección del motor de inferencia

**Instrumento.** El mismo arnés del OE2, variando el modelo: seis modelos
(`gpt-6-sol`, `gpt-6-luna`, `claude-sonnet-5`, `claude-opus-5`, `deepseek-flash`,
`deepseek-v4-pro`) × 4 agentes × 3 casos × N repeticiones, entradas
congeladas y Macro-QA real en los ensayos del CODE. Precios oficiales con URL y fecha en
`benchmarks/precios.json`; DeepSeek se costea según la franja horaria del ensayo, porque
cobra el doble en hora pico.

**Lo ejecutado: el piloto** (`oe3-piloto`, N = 1, 72 ensayos, 6,57 USD, 1 h 20 min). Sus
datos están en `benchmarks/resultados/oe3-piloto.json`.

**Lo que el piloto sí sostiene.** Tres cosas que no dependen del tamaño de la muestra:

1. **La garantía del OE1 tiene un costo en compatibilidad.** El pipeline fuerza la llamada
   a herramienta para asegurar la forma del artefacto (ADR-006); `claude-opus-5-5` y
   `claude-fable-5-1`, los modelos actuales de Anthropic, la rechazan. La comparativa
   corre con un modelo heredado por necesidad arquitectónica, no por elección.
2. **El control experimental se degradó.** Cuatro de los seis modelos no admiten
   `temperature`, de modo que la reproducibilidad que la temperatura 0 sostenía ya solo
   existe en DeepSeek.

**Lo que el piloto corrigió.** La regla registrada —U = 0,90 sobre el límite inferior del
IC 95 %— resultó inalcanzable: incluso con el 100 % de éxito hacen falta 36 ensayos por
celda (N = 12, 864 ensayos). El umbral pasa a aplicarse a la **tasa observada** y el
intervalo se informa junto al dato; la enmienda se fechó y razonó antes de la
corrida que decide. Descubrirlo es lo que se le pide a un piloto, y es en sí un resultado
metodológico.

**Lo que falta.** La corrida `oe3-v1` con N repeticiones: ~33 USD con N = 5 y los seis
modelos. Solo entonces hay selección por agente y frontera de Pareto.

**Fuentes:** `benchmarks/resultados/oe3-piloto.json` y la colección `ensayos`
(`experimento: "oe3-piloto"`), producidos con
`python benchmarks/run_agent_eval.py --experimento oe3-piloto --repeticiones 1 --macro-qa --si`.


---

## 3. Tablas y figuras propuestas

### OE1

| # | Título | Origen |
|---|---|---|
| Tabla 1 | Detección de mutaciones del contrato por capa y clase (estructural, coherencia, ejecución, semántica), en los tres casos | `mutaciones_<caso>_v1.json` |
| Tabla 2 | Árbol de utilidad: atributo de calidad → refinamiento → escenario → prioridad (importancia, dificultad) | `analisis-atam.md` §5 |
| Tabla 3 | Puntos de sensibilidad | `analisis-atam.md` §9.1 |
| Tabla 4 | Puntos de compromiso | `analisis-atam.md` §9.2 |
| Tabla 5 | Riesgos y su objetivo amenazado | `analisis-atam.md` §9.3 |
| Tabla 6 | No-riesgos y la garantía que los sostiene | `analisis-atam.md` §9.4 |
| Figura 1 | Grafo del pipeline: 14 nodos, 22 aristas, 4 cíclicas, 0 hacia atrás | `docs/diagramas/` |

### OE2

| # | Título | Origen |
|---|---|---|
| Tabla 7 | Validez por agente, con éxito al primer intento, éxito final, IC 95 % de Wilson, ganancia del bucle y agotamiento | `oe2-v2.json` (pendiente) |
| Tabla 8 | Intentos hasta la validez y taxonomía de los rechazos (forma / regla) | `oe2-v2.json` (pendiente) |
| Tabla 9 | Tokens totales, tokens gastados en reparación y latencia p50/p95 | `oe2-v2.json` (pendiente) |
| Tabla 10 | P/R/F1 por tipo de elemento y capa, y desviación entre repeticiones | `ensayos` + `benchmarks/metricas.py` |
| Figura 2 | Distribución de intentos por agente (barras apiladas 1/2/3) | `oe2-v2.json` (pendiente) |

### OE3

| # | Título | Estado |
|---|---|---|
| Tabla 11 | Catálogo de modelos: compatibilidad con la salida estructurada y con `temperature` | `fase-09a` §3 |
| Tabla 12 | Validez, calidad (F1 por capa) y CPAV por modelo — **preliminar, n = 1** | `oe3-piloto.json` |
| Tabla 13 | Macro-QA del CODE: nivel, conformidad de rutas y 5xx del modelo | `oe3-piloto.json` |
| Tabla 14 | Tarifas por millón de tokens, con fuente y fecha de consulta | `precios.json` |
| Tabla 15 | Fiabilidad, calidad y CPAV con N repeticiones, y selección por agente | Pendiente (Fase 9b) |
| Figura 3 | Frontera de Pareto calidad–costo por agente, con el modelo elegido señalado | Pendiente (Fase 9b) |
