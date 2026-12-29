# ADR-023 — Selección jerárquica de modelos: del más barato hacia arriba

**Estado:** Aceptado (implementación en F9)
**Fecha:** 29 de septiembre de 2026
**Fase:** Reunión 01
**Enmienda:** `ReglaSeleccion` de `benchmarks/finops.py` (fase 9a).

> **Nota de implementación (R1-F9b).** Al generar las tablas desde el JSON se precisó el
> diagnóstico de la cuarta decisión:
> - El «18×» era un error: el dato es 7,8×.
> - El «76×» era correcto. Con los valores sin redondear da 75,8× tanto en costo total
>   como en CPAV, porque los dos modelos validan 12 de 12. La cifra de 81× salía de dividir
>   costos ya redondeados (4,03 / 0,05).
> - El cociente que sí cambia según la métrica es el de `gpt-6-luna`: 91× en CPAV y 109× en
>   costo total.
>
> Por eso el documento de la tabla 12 publica ambos cocientes por separado.

---

## Contexto

La regla de selección de la fase 9a ejecuta todos los modelos y luego filtra por
fiabilidad y por calidad relativa al mejor F1. Entre los que pasan, elige el de menor
costo por artefacto válido (CPAV). Tiene dos problemas que señalaron los tutores:

1. **Es cara**: obliga a correr modelos de 4 USD por proyecto para descubrir que uno
   de 0,05 USD bastaba.
2. **El umbral es relativo al mejor**: la calidad exigida depende de qué modelos
   entraron al experimento, no de lo que el agente necesita.

La recomendación acordada fue hacer benchmarks con pocos casos, empezar siempre por el
modelo más barato y subir solo cuando el menor falle en calidad.

## Decisión

**Primero: los modelos se ordenan por costo estimado.** El costo sale de
`precios.json` con la mezcla de tokens entrada/salida observada.

**Segundo: los umbrales son absolutos y se preregistran por agente** en
`benchmarks/umbrales.json`:
- validez final ≥ 0,90;
- F1 ≥ un umbral por capa (conformidad de rutas en CODE).

Se fijan y se publican **antes** de la corrida final, y no se ajustan después de ver
los resultados.

**Tercero: el escalado.**
- El arnés en modo `--escalado` ejecuta el modelo más barato. Solo ejecuta el
  siguiente si ese no cumple los umbrales.
- El primero que cumple es el elegido.
- Se registra la ruta de escalado: qué se probó, qué falló y por qué.

**Cuarto: las tablas se generan desde los datos.** Las cifras de resultados se
producen con un script a partir de los JSON de `benchmarks/resultados/`, nunca a mano
ni redactadas por un LLM. Esto corrige las incoherencias de la fase 9a (el «18×» de
Sonnet, que es 7,8×, y el «76×», que es CPAV y no costo total).

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Mantener la regla de la 9a** | Ver el contexto. |
| **Correr todos y aplicar el orden a posteriori** | Da la tabla completa, pero no ahorra lo que el escalado ahorra. Queda como opción si el presupuesto lo permite. |
| **Escalado en vivo en producción** (subir de modelo al agotar la cota) | Útil, pero cambia el comportamiento del pipeline durante la evaluación. Se deja como trabajo futuro. |

## Consecuencias

- La corrida final cuesta menos y responde la pregunta práctica: ¿cuál es el modelo
  más barato que basta para cada agente?
- No se obtiene la frontera de Pareto completa en los agentes donde el más barato
  basta. Se declara como limitación.
