# ADR-020 — Estilo arquitectónico y patrones de diseño recomendados por un agente

**Estado:** Aceptado (implementado en R1-F3 y R1-F4)
**Fecha:** 29 de septiembre de 2026
**Fase:** Reunión 01
**Supersede parcialmente:** ADR-011, en lo relativo al estilo arquitectónico.

> **Nota (20-oct).** El [ADR-052](ADR-052-catalogo-cerrado-de-patrones.md) fija el criterio de admisión
> al catálogo (disparador en el modelo, plantilla y verificación) y clasifica los 22 patrones
> clásicos en este dominio. Desde M1, los patrones se deciden entre el PIM y el PSM, no entre el
> PSM y el código.

> **Nota de reemplazo (R2-F3b).** El [ADR-031](ADR-031-validacion-semantica.md) restringe
> Strategy: solo con dos variantes y una cita literal del CIM de que la regla cambia, y
> solo en las operaciones que tocan los términos de la regla. Por defecto, se descarta.

> **Nota de implementación (R1-F4).** Al materializar el catálogo se precisó la
> tercera decisión. Repository y Unit of Work son **estructurales**: vienen con el
> estilo hexagonal (puertos y adaptadores) y no aplican por capas, de modo que no los
> decide el agente de patrones sino la elección del estilo en la capa ARQ. El agente
> de patrones decide lo que sí es una decisión por regla de negocio: en qué reglas de
> **cálculo** aplicar **Strategy**, y qué operaciones las usan. Debe considerar todas
> las reglas de cálculo: las que no reciben estrategia quedan descartadas con su motivo.

---

## Contexto

El ADR-011 fijó la pila y el estilo como parámetros de entrada: el modelo no los
elegía y el PSM debía respetarlos. Solo existía el estilo `por_capas`.

En la reunión 01 los tutores pidieron que la arquitectura empresarial y los patrones
de diseño formen parte del proceso de transformación, y fijaron dónde:

- el **estilo arquitectónico** se decide entre el PIM y el PSM;
- los **patrones de diseño** se deciden entre el PSM y el código, y cada uno se
  expresa con plantillas distintas.

También acordaron que el LLM **recomiende** según los requerimientos y el tamaño de la
aplicación, y que el usuario **valide y elija**.

## Decisión

**Primero: dos estilos, sobre la misma pila.**
- `por_capas` (el existente) y `hexagonal` (puertos y adaptadores), ambos sobre
  FastAPI + PostgreSQL en un solo contenedor de backend.
- Los microservicios quedan fuera del alcance. Exigirían partir el dominio en
  contextos acotados, generar varios servicios con su propia base, un gateway y una
  Macro-QA distribuida. Es el doble de trabajo en plantillas y en verificación, y
  los casos de PYME del corpus no lo justifican por tamaño.

**Segundo: un agente arquitecto (ARQ) entre el PIM y el PSM.**
- Recibe los RNF y las RN del CIM y métricas de tamaño del PIM (entidades,
  operaciones, relaciones).
- Devuelve `DecisionArquitectonica`: el estilo recomendado, las alternativas con sus
  ventajas y desventajas, y una justificación que **cita RNF existentes**.
- El Micro-QA verifica que el estilo pertenece al catálogo y que los RNF citados
  existen.

**Tercero: un agente de patrones entre el PSM y el código.**
- El catálogo es cerrado:

| Patrón | Dónde aplica | Regla verificable |
|---|---|---|
| Repository | Toda tabla | Obligatorio para cada entidad |
| Unit of Work | Operación que escribe en ≥2 tablas | Solo en esas operaciones |
| Strategy | RN de tipo `calculo` | Solo sobre esas reglas |

- Cada patrón aplicado referencia IDs existentes (tabla, OP-N o RN-NN).

**Cuarto: el humano elige.**
- Ambas decisiones pasan por la revisión humana del ADR-019. La interfaz muestra la
  recomendación preseleccionada y permite elegir la alternativa.
- Se registra si la recomendación se aceptó, que es un dato para la evaluación.

**Quinto: la plataforma deja de venir solo de la configuración.**
- La pila sigue siendo un parámetro de entrada, como en el ADR-011.
- El estilo lo fija la decisión ARQ aprobada. `_respeta_la_plataforma_objetivo`
  valida el PSM contra esa decisión.
- `REGISTRO_PLANTILLAS` suma la entrada `(fastapi_postgresql, hexagonal)`.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **El usuario elige sin recomendación** | Traslada al usuario de PYME una decisión técnica que no está en condiciones de tomar. |
| **El LLM decide sin validación** | Contradice la revisión obligatoria y deja una decisión estructural sin control. |
| **Reglas deterministas en lugar de un agente** | Reproducible, pero no lee RNF en lenguaje natural ni justifica. La recomendación es precisamente lo que se pidió. |
| **Incluir microservicios** | Ver la primera decisión. |
| **Catálogo de patrones abierto** | Un patrón sin plantilla no se puede materializar ni verificar. |

## Consecuencias

**Favorables.**
- La arquitectura pasa a ser una decisión trazada a los RNF, no un supuesto.
- Hay un segundo estilo para la evaluación «distintas arquitecturas».

**Adversas.**
- Son dos agentes más, con su costo en tokens y sus prompts versionados (ADR-018).
- Las referencias congeladas necesitan una v2 que incluya la decisión esperada.
