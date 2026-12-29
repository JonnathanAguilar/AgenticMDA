# ADR-038 — Motor multi‑proveedor: salida estructurada por integración

**Estado:** Aceptado (implementado el 15 de octubre de 2026, fase M0)
**Fecha:** 15 de octubre de 2026
**Origen:** plan de mejora M0–M6 del 14‑oct, defectos D1–D4 encontrados en la revisión del código.
Modifica [ADR-006](ADR-006-estrategia-salida-estructurada.md).

---

## Contexto

`invoke_once()` llamaba a `with_structured_output(schema)` sin indicar el método. En DeepSeek y Anthropic, el método
por defecto es *tool calling* con `tool_choice` forzado. Esto traía dos problemas:

- **Los modelos actuales de Claude quedaban fuera.** Opus 5.5, Sonnet 5.5 y Haiku 5.5 rechazan el `tool_choice`
  forzado con un 400, así que el catálogo del OE3 tuvo que conservar claude‑sonnet‑5 y claude‑opus‑5, de la
  generación anterior.
- **OpenAI validaba dentro de la llamada.** Con la clase Pydantic, el SDK de OpenAI valida la respuesta con los
  validadores del Micro‑QA, pero sin su contexto, y lanza una excepción. El pipeline la trataba como fallo de
  transporte: el modelo nunca recibía la retroalimentación del Micro‑QA.

La revisión encontró además tres defectos menores:

- **D2:** con salida nativa o con razonamiento, `content` llega como lista de bloques y el candidato se perdía.
- **D3:** tras un fallo de transporte, el Micro‑QA inyectaba «salida no interpretable» y se perdía el rechazo
  anterior.
- **D4:** el grafo descartaba los tokens de caché.

La prueba de humo con los esquemas reales de cada capa (`scripts/humo_modelos.py --esquemas`) mostró dos límites
de la salida nativa:

- **Anthropic** no compila la gramática del `PIMArtifact`: «compiled grammar is too large».
- **El modo estricto de OpenAI** no admite los diccionarios libres (`dict[str, Any]`) de `PlanAceptacion` y
  `PropuestaEditor`.

## Decisión

1. **El método depende de la integración** (`agents/base.py`, `metodo_de_salida` e `invocar_estructurado`):

   | Proveedor | Método | Si el proveedor rechaza el esquema (400, no se cobra) |
   |---|---|---|
   | OpenAI | `response_format` estricto, construido con `to_strict_json_schema` y pasado como diccionario con `bind()` | Repite sin modo estricto |
   | Anthropic | `output_config.format` (salida nativa) | Repite por *tool calling*, con `thinking` adaptativo declarado para que la integración no fuerce la herramienta |
   | DeepSeek | *tool calling*, sin cambios | — |

   El rechazo de un esquema se recuerda durante el proceso. El método usado queda en `AttemptResult.metodo` y en el
   evento `generacion_terminada`.

   **Diccionarios libres.** Un esquema con un objeto de claves libres (`tiene_diccionarios_libres`) no usa la
   salida estricta en ningún proveedor: en Anthropic va por *tool calling* y en OpenAI va sin modo estricto. Eso
   aplica hoy a `PlanAceptacion` y `PropuestaEditor`.

   Anthropic no rechaza esos esquemas, los cierra en silencio (`properties: {}`, `additionalProperties: false`):
   el modelo solo puede devolver el objeto vacío. Así falló el plan de aceptación del caso simple con Haiku 5.5,
   tres veces igual, por las `entradas` de cada paso.
2. **El candidato sigue saliendo de la respuesta cruda** y lo valida el Micro‑QA, como en ADR‑006. Con OpenAI ya no
   hay validación dentro de la llamada.
3. **Excepciones que en realidad son respuestas del modelo:**
   - `LengthFinishReasonError` se diagnostica como respuesta truncada;
   - `OutputParserException` (Claude respondió sin usar la herramienta) se diagnostica como respuesta sin objeto.

   Ninguna de las dos cuenta como fallo de transporte. El truncamiento se reconoce también por el `stop_reason`
   de Anthropic y por `incomplete_details` de la Responses API.
4. **El catálogo manda cómo se invoca cada modelo.** `get_llm()` toma de `benchmarks/modelos.json` la temperatura y
   los argumentos del modelo pedido, salvo que el llamador los fije. Con `LLM_MODEL=claude-sonnet-5-5`, el modelo
   ya no hereda la temperatura 0, que Anthropic rechaza.
5. **Catálogo v5**, ordenado de más barato a más caro: gpt‑6‑luna, claude‑haiku‑5‑5, deepseek‑flash,
   deepseek‑v4‑pro, gpt‑6.1‑sol, claude‑sonnet‑5‑5 y claude‑opus‑5‑5.
   - OpenAI usa la Responses API.
   - Anthropic fija `effort: medium` y `thinking: adaptive`.
   - Los modelos que razonan tienen `timeout` de 300 a 600 s.
   - `precios.json` v2 añade los nuevos y conserva los del piloto, para poder costearlo.
6. **Transporte (D3):** el intento se cuenta, para que una caída persistente agote la cota. Se conservan el candidato
   y la retroalimentación del rechazo anterior, y el Micro‑QA no valida nada.
7. **Caché (D4):** `token_usage` por capa conserva `cache_read` y `cache_creation`.

**No se activa el `fallbacks` del servidor de Anthropic.** Responde con otro modelo cuando hay una negativa, y el
OE3 mide modelos: una respuesta de otro modelo contaminaría la celda. Una negativa se ve como respuesta sin objeto
y la registra el intento.

## Consecuencias

- **Los siete modelos del catálogo responden** con salida estructurada en la prueba mínima.
- **Los tres proveedores aceptan los 8 esquemas de capa:**
  - OpenAI: estricto en 6 y no estricto en 2;
  - Anthropic: salida nativa en 5, y el PIM, el plan de aceptación y el editor por *tool calling*;
  - DeepSeek: *tool calling* en los 8.
- **Las cifras del piloto OE3 de OpenAI no son comparables con las nuevas.** En el piloto, una respuesta que no
  pasaba un validador sin contexto contaba como fallo de transporte, y eso pudo bajar la fiabilidad de gpt‑6‑luna
  en el PSM. El OE3 definitivo (M6) usa el catálogo v5.
- **DeepSeek no cambia:** mismo método y mismas peticiones. La regresión de M0 mide solo los efectos de D3 y D4.
  Resultado: simple 1,00, medio 0,91, complejo 0,93, 0 5xx (regresion.md).
- **Prueba de extremo a extremo en el caso simple:**
  - Haiku 5.5: 1,00, aceptación 13/13, $0,022;
  - gpt‑6‑luna: agota el PIM oscilando entre dos nombres de campo, el defecto D13 que ataca M3.
