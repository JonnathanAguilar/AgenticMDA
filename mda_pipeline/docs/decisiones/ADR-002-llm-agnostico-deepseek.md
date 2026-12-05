# ADR-002 — Abstracción agnóstica de proveedores de LLM y motor por defecto

**Estado:** Aceptado
**Fecha:** 20 de septiembre de 2026
**Fase:** 1

> **Nota de actualización (Fase 4).** La decisión tercera de este documento fija
> temperatura 0 «para que los experimentos sean reproducibles». Se comprobó
> empíricamente que **eso no basta**: con temperatura 0 y la misma entrada,
> ejecuciones sucesivas del pipeline producen artefactos distintos (15 entidades en
> una, 10 en otra) y fallan de forma intermitente. La temperatura elimina el muestreo
> pero no el no determinismo del proveedor.
>
> La decisión se mantiene —temperatura 0 sigue siendo lo correcto—, pero su
> justificación se corrige: reduce la variabilidad, no la elimina. Consecuencia
> metodológica registrada en la Fase 4: las Fases 8 y 9
> deben promediar varias ejecuciones por configuración en lugar de medir una sola.
>
> Se añadió además `llm_max_output_tokens` (32 768) explícito en los tres
> proveedores: sin él se aplicaba el default no documentado del proveedor y la capa
> PSM se truncaba a mitad de la llamada a herramienta.

> **Nota de actualización (Fase 2).** Una corrección factual que no altera la
> decisión de adoptar DeepSeek como motor por defecto:
>
> 1. Los modelos V4 traen el **modo de razonamiento activado por defecto**, que es
>    incompatible con la salida estructurada nativa (rechaza el `tool_choice`
>    forzado) y además **ignora `temperature`**, lo que anularía el determinismo
>    fijado en la decisión tercera de este documento. Se desactiva en
>    `config/llm_factory.py` mediante
>    `extra_body={"thinking": {"type": "disabled"}}`. Véase
>    [ADR-006](ADR-006-estrategia-salida-estructurada.md).

---

## Contexto

El Objetivo 3 de la tesis requiere determinar empíricamente qué motor de
inferencia ofrece la mejor relación entre adherencia al esquema y costo. Esto
impone una condición metodológica: para que la comparación sea válida, **el
motor debe ser la única variable que cambie entre ejecuciones**. Si al
intercambiar de proveedor fuera necesario modificar prompts, reorganizar
llamadas o ajustar el manejo de la salida, las diferencias observadas no
podrían atribuirse al modelo.

A esto se añade una restricción práctica: el bucle de autocorrección multiplica
el consumo de tokens. Una capa que requiere tres intentos consume
aproximadamente el triple de una que acierta a la primera, y durante el
desarrollo del pipeline los fallos son la norma, no la excepción. El costo de
iteración es por tanto un factor de diseño y no un detalle administrativo.

## Decisión

**Primero:** se introduce el módulo `config/llm_factory.py`, cuya función
`get_llm(provider, model, temperature)` devuelve un `BaseChatModel` de
LangChain. Ningún agente importa un proveedor concreto; todos solicitan su
modelo a la factory. Los parámetros omitidos se resuelven desde la
configuración activa, de modo que `get_llm()` sin argumentos entrega el motor
por defecto del pipeline.

**Segundo:** se adopta **DeepSeek** (`deepseek-chat`) como motor por defecto
durante el desarrollo, quedando OpenAI y Anthropic disponibles mediante la
variable `LLM_PROVIDER`.

**Tercero:** la temperatura por defecto es **0.0**, condición necesaria para
que los experimentos sean reproducibles: con temperatura alta, dos ejecuciones
del mismo prompt producirían artefactos distintos y ninguna métrica de
consistencia sería interpretable.

### Detalle de implementación relevante

La factory resuelve el nombre del modelo de forma condicional: el valor de
`LLM_MODEL` del archivo `.env` se aplica **solo al proveedor activo**; para
cualquier otro se usa su modelo por defecto declarado en `DEFAULT_MODELS`. Sin
esta distinción, una llamada como `get_llm(provider="openai")` en un entorno
configurado para DeepSeek intentaría instanciar `ChatOpenAI` con el nombre
`deepseek-chat`, combinación inválida cuyo error solo aparecería en tiempo de
llamada a la API —es decir, en plena ejecución del experimento comparativo.

Las claves ausentes se detectan en la construcción del cliente y no en la
primera llamada de red (`MissingAPIKeyError`), para que un error de
configuración se manifieste al arrancar y no a mitad de una ejecución
prolongada.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Fijar un único proveedor** | Haría inviable el Objetivo 3. Retroajustar la abstracción sobre agentes ya escritos obligaría a modificarlos todos, y el diseño resultante quedaría condicionado por el proveedor inicial. |
| **Usar la clase base `ChatOpenAI` apuntando al endpoint compatible de DeepSeek** | Funciona porque DeepSeek expone una API compatible con OpenAI, pero enmascara las diferencias reales entre proveedores (manejo de salida estructurada, reporte de uso de tokens, política de reintentos), que son precisamente parte de lo que se quiere medir. |
| **Anthropic Claude como motor por defecto** | Mejor adherencia a esquemas estructurados, pero el costo por token es un orden de magnitud superior. Dado que el desarrollo del pipeline consiste en provocar y observar fallos de validación, el gasto durante la construcción sería desproporcionado. Permanece como candidato en la comparativa. |
| **OpenAI GPT como motor por defecto** | Su modo de salida estructurada es el más robusto, lo que resulta contraproducente en la fase de desarrollo: dificultaría provocar los fallos de esquema necesarios para verificar que el bucle de autocorrección funciona. Permanece en la comparativa. |
| **Modelos locales (Ollama, Llama)** | Interesantes por costo nulo, pero su soporte de salida estructurada es inconsistente entre versiones e introduciría una variable de hardware en las mediciones de latencia. Ampliación posible, fuera del alcance actual. |

## Consecuencias

**Favorables.**
- El script de comparativa (`benchmarks/run_llm_eval.py`) podrá recorrer
  `LLMProvider` sin condicionales por proveedor.
- El costo de desarrollo se reduce sustancialmente frente a iterar con un
  modelo premium.
- El endpoint `/health` informa el motor activo, de modo que queda registrado
  con qué configuración se obtuvo cada resultado.

**Adversas y su mitigación.**
- *La elección del motor por defecto no está justificada empíricamente*, sino
  por costo. Se asume explícitamente: el Objetivo 3 existe para producir esa
  justificación, y su conclusión puede llevar a cambiar el motor por defecto.
  Esa sustitución no requerirá cambios en los agentes, que es el propósito de
  esta decisión.
- *Superficie de dependencias mayor*: se instalan tres integraciones de
  LangChain aunque en cada ejecución se use una. Costo aceptable: las
  importaciones son perezosas, dentro de cada rama de la factory, por lo que no
  se cargan bibliotecas del proveedor no utilizado.
- *Los parámetros no son estrictamente equivalentes entre proveedores*: la
  integración de Anthropic exige `max_tokens` explícito y nombra el tiempo de
  espera de forma distinta. La factory normaliza estas diferencias en un único
  lugar, y el hecho está documentado para que no se interprete como un sesgo
  oculto de la comparación.

## Relación con los objetivos de la tesis

- **Objetivo 3** (selección del motor): esta decisión es la condición técnica
  que hace posible la comparación controlada.
- **Objetivo 1** (consistencia iterativa): la temperatura 0.0 asegura que las
  métricas de reintentos midan el comportamiento del modelo y no la
  variabilidad del muestreo.
