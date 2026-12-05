# Matriz de trazabilidad: objetivos, resultados y conclusiones

> Estado al 6 de octubre de 2026. Incluye lo hecho después de las reuniones del 26 de septiembre y del 3 de octubre. Las cifras marcadas como *preliminar* se vuelven a medir en la corrida final única (WP5b, 23 al 27 de octubre).

| Objetivo Específico | Resultado(s) Asociado(s) | Figura/Tabla asociada | Conclusión Derivada |
| ----- | ----- | ----- | ----- |
| **OE1.** Diseñar la arquitectura multi-agente definiendo sus roles, flujos y contratos de datos intermedios; validando teóricamente su viabilidad y trazabilidad mediante el método formal de análisis arquitectónico ATAM. | - **Siete agentes** con su propio Micro-QA: REQUISITOS, CIM, PIM, ARQ, PSM, PATRONES y CODE. Cierra una Macro-QA en Docker. Grafo de 18 nodos, 34 aristas y 7 ciclos de reparación, sin ninguna arista que vuelva a una capa anterior.<br>- Las decisiones de diseño son capas propias: la **arquitectura** va entre el PIM y el PSM, y los **patrones**, entre el PSM y el código.<br>- **ATAM:** 9 enfoques, 13 escenarios, 5 no-riesgos, 5 compromisos, 6 puntos de sensibilidad y 7 riesgos.<br>- **Mutaciones:** el contrato detecta el **100 % (139/139)** de las estructurales, de coherencia y de ejecución, y el **0 % (0/29)** de las semánticas.<br>- **OCL:** 45 de 47 condiciones del PIM quedan con una expresión verificable. 4 invariantes se traducen a CHECK que PostgreSQL aplica. | Fig. 1 (arquitectura por niveles MDA)<br>Tabla 1 (detección de mutaciones por clase) | La arquitectura es **viable y trazable por construcción**. Ninguna transición ocurre sin validación, y cada artefacto declara su origen, desde el requisito hasta la ruta. El límite sigue siendo semántico: el contrato verifica la forma, no la intención. Ese límite se acota en dos frentes. El OCL convierte parte de las reglas de negocio en verificables, y la revisión humana entre capas cubre lo que el contrato no puede ver. |
| **OE2.** Implementar el pipeline automatizado utilizando un orquestador de agentes, incorporando un mecanismo de autocorrección para asegurar transiciones válidas sintácticamente entre las capas del modelo. | - El pipeline va del texto en lenguaje natural a un **sistema desplegado con backend y frontend**. Docker real: **24/24** comprobaciones en 3 variantes (por capas, hexagonal y hexagonal con Strategy).<br>- *Preliminar (pipeline de 4 capas, n = 15 por agente):* **100 % de validez final** en las cuatro capas. En el PSM solo el **33,3 %** valida al primer intento, así que el bucle aporta **+66,7 pp**.<br>- Con un modelo real, REQUISITOS, ARQ, PATRONES y CODE validan al primer intento. El PIM con OCL agotó la cota en 1 de 3 corridas. Por eso la reparación ahora **corrige la respuesta rechazada** en lugar de rehacerla (ADR-028).<br>- La **proyección de contexto** reduce la petición del PSM un **17 %**. | Fig. 2 (intentos hasta la validez, por agente)<br>Tabla 2 (éxito al primer intento frente a éxito final) | La autocorrección es **esencial, no opcional**: sin ella, el PSM entregaría un tercio de sus artefactos. Un contrato más exigente (OCL) eleva el número de reparaciones. Para que la reparación converja en artefactos grandes, debe partir de la respuesta rechazada. La revisión humana se suma al bucle sin reemplazarlo. |
| **OE3.** Seleccionar el modelo LLM idóneo como motor de razonamiento del sistema mediante una evaluación comparativa, midiendo su capacidad para respetar esquemas estrictos de datos y su consistencia iterativa. | - **Piloto:** 72 ensayos con 6 modelos, por 6,57 USD.<br>- **Compatibilidad:** `claude-opus-5-5`, el modelo actual de Anthropic, rechaza la salida estructurada forzada. Además, 4 de los 6 modelos no admiten `temperature`.<br>- **El costo no compra calidad.** El CPAV de `claude-opus-5` es **76×** el de `deepseek-flash`, y su calidad media no es mayor. `deepseek-v4-pro` lidera en F1 del PIM (0,620), F1 del PSM (0,804) y rutas conformes (0,299). Su CPAV es 7,8× menor que el de `claude-sonnet-5` y 19× menor que el de `claude-opus-5`.<br>- **Fallos:** 4 de los 5 ensayos agotados son del PSM.<br>- Queda implementada la **selección jerárquica**: se empieza por el modelo más barato y se escala solo si no alcanza el umbral, que se registra antes de la corrida final (validez ≥ 0,90 y una F1 mínima por capa). | Fig. 3 (costo frente a calidad, con la frontera de Pareto)<br>Tabla 3 (piloto resumido) | *Sin selección todavía:* con n = 1 la regla no se puede aplicar. Lo que el piloto sostiene es que la relación precio–calidad **no es monótona**, y eso justifica empezar por el modelo más barato. También muestra que la garantía de forma del OE1 restringe el catálogo de modelos posibles. |

## Tablas propuestas

**Tabla 1.** Detección de mutaciones del contrato por clase (tres casos, referencias v1)

| Clase de mutación | Detectadas / introducidas | Tasa |
| ----- | :---: | :---: |
| Estructural | 52 / 52 | 100 % |
| Coherencia entre elementos | 60 / 60 | 100 % |
| Ejecución (Macro-QA) | 27 / 27 | 100 % |
| Semántica | 0 / 29 | 0 % |

*Fuente: `benchmarks/resultados/mutaciones_<caso>_v1.json`.*

**Tabla 2.** Éxito al primer intento frente a éxito final, por agente (*preliminar*; n = 15; hasta 3 intentos)

| Agente | 1.er intento | Final | Ganancia del bucle |
| :---: | :---: | :---: | :---: |
| CIM | 100,0 % | 100,0 % | 0,0 pp |
| PIM | 80,0 % | 100,0 % | +20,0 pp |
| PSM | 33,3 % | 100,0 % | **+66,7 pp** |
| CODE | 100,0 % | 100,0 % | 0,0 pp |

*En la corrida final se agregan REQUISITOS, ARQ y PATRONES, con su IC 95 % de Wilson.*

**Tabla 3.** Piloto de selección del LLM (n = 1; 12 ensayos por modelo), ordenado por CPAV

<!-- generado:inicio tabla-03 -->
| **Modelo** | **Válidos** | **F1 PSM** | **Rutas conformes** | **CPAV (USD)** |
|---|---|---|---|---|
| `gpt-6-luna` | 10 / 12 | 0,480 (1 de 3)† | 0,262 | 0,0037 |
| `deepseek-flash` | 12 / 12 | 0,712 | 0,185 | 0,0044 |
| `deepseek-v4-pro` | 11 / 12 | 0,804 | 0,299 | 0,0181 |
| `gpt-6-sol` | 11 / 12 | 0,638 (2 de 3)† | 0,037 | 0,0636 |
| `claude-sonnet-5` | 11 / 12 | 0,669 (2 de 3)† | 0,262 | 0,1414 |
| `claude-opus-5` | 12 / 12 | 0,783 | 0,262 | 0,3355 |

† F1 promediada solo sobre los ensayos válidos indicados.
<!-- generado:fin -->

*La tabla completa (F1 por capa, latencia, tokens y costo) está en `docs/resultados_preliminares/tabla-12-piloto-oe3.md`, generada desde `oe3-piloto.json`.*

## Figuras propuestas

**Figura 1. Arquitectura Agentic MDA por niveles.** Reemplaza a la figura de cuatro agentes. Agrupa los agentes por nivel MDA y muestra entre los niveles las dos decisiones de diseño. El bucle de reparación y la revisión humana se dibujan una sola vez, en la leyenda, para no repetirlos en cada capa.

```mermaid
flowchart LR
    LN([Texto del negocio]) --> REQ
    subgraph CIM [Nivel CIM]
        REQ[Requisitos<br>RF · RNF · criterios] --> CIMN[Modelo del negocio<br>HU · RN · glosario]
    end
    subgraph PIM [Nivel PIM]
        PIMN[Entidades · operaciones<br>restricciones OCL]
    end
    ARQ{{Decisión de<br>arquitectura}}
    subgraph PSM [Nivel PSM]
        PSMN[Tablas · rutas<br>CHECK]
    end
    PAT{{Decisión de<br>patrones}}
    subgraph COD [Código]
        CODE[Plantillas + cuerpos<br>backend y frontend]
    end
    CIMN --> PIMN --> ARQ --> PSMN --> PAT --> CODE --> MQA[Macro-QA<br>Docker] --> APP([Sistema desplegado])
```

*Leyenda de la figura: cada caja es un agente con su Micro-QA (máximo 3 intentos de reparación) y un punto de revisión humana; ninguna flecha vuelve a un nivel anterior.*

**Figura 2. Intentos hasta la validez, por agente.** Barras horizontales apiladas al 100 %, una por agente: válido al 1.er, 2.º o 3.er intento, y agotado. Se ve de un vistazo dónde trabaja el bucle (PSM y PIM). Se construye con los datos de la corrida final.

**Figura 3. Costo frente a calidad de los modelos, por agente.** Cuatro paneles (CIM, PIM, PSM y CODE), porque la calidad no se mide igual en todos: F1 frente a la referencia, y rutas conformes en CODE. El eje X es el CPAV en escala logarítmica, común a los paneles. El color indica el proveedor y la forma, la gama; cada punto lleva el nombre del modelo, y los de la frontera de Pareto van en negrita y unidos por una línea. Muestra que pagar más no compra calidad. Se genera con `scripts/figura_pareto.py`; con el piloto queda como preliminar.

