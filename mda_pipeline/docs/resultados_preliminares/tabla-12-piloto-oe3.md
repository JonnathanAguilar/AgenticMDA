# Tabla 12 · Comparativa de motores: fiabilidad, calidad y costo (piloto del OE3)

> **OE3, resultado preliminar.** Experimento `oe3-piloto`: 6 modelos × 4 agentes × 3 casos
> × **1 repetición** = **72 ensayos**, variante de producción, referencias `v1` congeladas
> como entrada de cada agente y Macro-QA real con Docker en los ensayos del CODE.
> Duración 1 h 20 min, **6,57 USD**, 1 183 872 tokens. n = 3 por celda (agente × modelo).
>
> **Fuente:** [`benchmarks/resultados/oe3-piloto.json`](../../benchmarks/resultados/oe3-piloto.json).
> Reproducción:
> `python benchmarks/run_agent_eval.py --experimento oe3-piloto --repeticiones 1 --macro-qa --si`.
> Tarifas: [`benchmarks/precios.json`](../../benchmarks/precios.json) (oficiales, con URL y
> fecha de consulta).

---

## Tabla 12

Una fila por modelo, con sus 12 ensayos. **Válidos** es la adherencia al contrato: ensayos
que superaron el Micro-QA dentro de la cota de tres intentos. **F1** compara el artefacto
generado con la referencia congelada, emparejando por nombre canónico; el CODE no se mide
así, sino por la proporción de **rutas conformes** que responden con su código de éxito
sobre el servicio levantado en Docker. **CPAV** es el costo por artefacto válido: incluye
lo gastado en reintentos y en los ensayos que fracasaron. Filas ordenadas por CPAV.

> Las tablas de este documento las genera `scripts/generar_tablas.py` desde el JSON
> (ADR-023): ninguna cifra se escribe a mano. Cada celda agente × modelo tiene n = 3.

<!-- generado:inicio tabla-12 -->
| **Modelo** | **Válidos** | **Ensayos fallidos por capa** | **F1 CIM** | **F1 PIM** | **F1 PSM** | **Rutas conformes (CODE)** | **5xx del modelo** | **Latencia p50*** | **Tokens** | **Costo** | **CPAV** |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `gpt-6-luna` | 10 / 12 | PSM (2 de 3) | 0,483 | 0,582 | 0,480 (1 de 3)† | 0,262 | 0 | 51 s | 111 118 | 0,04 USD | 0,0037 USD |
| `deepseek-flash` | 12 / 12 | — | 0,442 | 0,568 | 0,712 | 0,185 | 7 | 20 s | 196 511 | 0,05 USD | 0,0044 USD |
| `deepseek-v4-pro` | 11 / 12 | PIM (1 de 3) | 0,516 | 0,620 (2 de 3)† | 0,804 | 0,299 | 1 | 42 s | 185 359 | 0,20 USD | 0,0181 USD |
| `gpt-6-sol` | 11 / 12 | PSM (1 de 3) | 0,471 | 0,482 | 0,638 (2 de 3)† | 0,037 | 1 | 52 s | 120 915 | 0,70 USD | 0,0636 USD |
| `claude-sonnet-5` | 11 / 12 | PSM (1 de 3) | 0,559 | 0,595 | 0,669 (2 de 3)† | 0,262 | 4 | 61 s | 292 613 | 1,56 USD | 0,1414 USD |
| `claude-opus-5` | 12 / 12 | — | 0,466 | 0,458 | 0,783 | 0,262 | 7 | 98 s | 277 356 | 4,03 USD | 0,3355 USD |

† F1 promediada solo sobre los ensayos válidos indicados: refleja las mejores salidas del modelo, no su rendimiento medio.
\* Mediana de las latencias p50 de sus cuatro agentes.
<!-- generado:fin -->

### Cocientes de costo

Cuántas veces cuesta cada modelo lo que cuesta otro, en **costo total** y en **costo por
artefacto válido** (CPAV). Son las cifras que citan las notas de lectura; difieren cuando
los modelos no entregan el mismo número de artefactos válidos.

<!-- generado:inicio tabla-12-cocientes -->
| **Modelo** | **Costo / `deepseek-flash`** | **CPAV / `deepseek-flash`** | **Costo / `gpt-6-luna`** | **CPAV / `gpt-6-luna`** | **Costo / `deepseek-v4-pro`** | **CPAV / `deepseek-v4-pro`** |
|---|---|---|---|---|---|---|
| `gpt-6-luna` | 0,7× | 0,8× | 1,0× | 1,0× | 0,2× | 0,2× |
| `deepseek-flash` | 1,0× | 1,0× | 1,4× | 1,2× | 0,3× | 0,2× |
| `deepseek-v4-pro` | 3,7× | 4,1× | 5,4× | 4,9× | 1,0× | 1,0× |
| `gpt-6-sol` | 13× | 14× | 19× | 17× | 3,5× | 3,5× |
| `claude-sonnet-5` | 29× | 32× | 42× | 38× | 7,8× | 7,8× |
| `claude-opus-5` | 76× | 76× | 109× | 91× | 20× | 19× |
<!-- generado:fin -->

*Los seis modelos alcanzan el **nivel 3 de 4** en la Macro-QA: el servicio construye,
arranca, aplica el DDL y responde. Ninguno llega al 4, que exige que **todas** las rutas
sean conformes. Ningún ensayo terminó en error de infraestructura.*

---

## Notas de lectura

**Esto no es la selección del OE3.** Con una repetición por caso, cada celda tiene n = 3 y
cualquier diferencia cabe dentro del azar. La tabla sirve para tres cosas: comprobar que
los seis motores entran al pipeline, medir cuánto cuesta realmente un ensayo de cada uno y
detectar fragilidades que merezcan investigarse con repeticiones. La elección de modelo por
agente exige la corrida con N repeticiones (Fase 9b).

**El precio no compra calidad.** `claude-opus-5` cuesta **76 veces** lo que
`deepseek-flash` (en costo total y por artefacto válido, porque ambos validan 12 de 12) y
**91 veces** lo que `gpt-6-luna` por artefacto válido (109 veces en costo total: `gpt-6-luna`
entrega dos artefactos menos). A cambio gana en el PSM (0,783 frente
a 0,712), pierde en el PIM (0,458 frente a 0,568), empata en el CIM y produce los mismos 7
errores 5xx que el modelo más barato de DeepSeek. Si la corrida definitiva confirma este
patrón, la conclusión del OE3 no será «el mejor modelo», sino que **en un pipeline que
restringe la salida con un contrato estricto, la capacidad del motor deja de ser el factor
dominante**: el contrato ya hace buena parte del trabajo que se le pediría al modelo.

**El PSM es el que separa a los motores.** Cuatro de los cinco fallos se concentran ahí, y
la F1 de esa capa es la que más se abre entre modelos (0,480 a 0,804). Coincide con lo que
el OE2 midió con un solo motor: es la capa donde el contrato exige procedencia de cada
campo, clave primaria generable y valores por defecto estructurados. El CIM y el CODE no
fallaron con ningún modelo.

**El más barato es también el más frágil.** `gpt-6-luna` tiene el mejor CPAV y no produjo
ni un error 5xx, pero **agotó la cota en 2 de 3 ensayos del PSM**. Es el ejemplo de por qué
la regla de selección mira primero la fiabilidad y solo después el costo: un modelo que no
entrega no es barato, es inútil, y además cobra los tres intentos fallidos.

**Cuidado al leer la F1 de quien falla.** La calidad se promedia solo sobre los ensayos
válidos. La F1 de `gpt-6-luna` en el PSM sale de **un** ensayo de tres, y la de
`deepseek-v4-pro` en el PIM, de dos: sus cifras reflejan sus mejores salidas, no su
rendimiento medio. La comparación está sesgada **a favor de los modelos menos fiables**.

**La latencia varía por un factor de cinco.** De 20 s (`deepseek-flash`) a 98 s
(`claude-opus-5`) por ensayo, como mediana de las p50 de sus agentes. No entra en la regla de selección salvo como desempate, pero
condiciona el uso interactivo del prototipo: una ejecución completa encadena cuatro capas.

**Lo que el piloto ya dejó cerrado.** Dos de los seis modelos previstos en el diseño
original habían dejado de existir, y `claude-opus-5-5` —el modelo actual de Anthropic—
**no puede entrar al pipeline**: rechaza la llamada a herramienta forzada con la que el
sistema garantiza la forma del artefacto. La comparativa corre con un modelo heredado por
necesidad arquitectónica. Además, **cuatro de los seis no admiten `temperature`**, de modo
que el determinismo que sostenía la reproducibilidad solo sobrevive en DeepSeek; la
consistencia iterativa de los demás se medirá con la dispersión entre repeticiones.

**El instrumento está validado.** `deepseek-flash` había corrido en el OE2 con el mismo
*prompt* y las mismas entradas: el piloto reprodujo su validez y su número medio de
intentos capa por capa, doce horas después. Lo que se mida entre modelos será diferencia
entre modelos, no ruido del arnés.
