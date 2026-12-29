# ADR-058: El glosario del CIM no admite palabras reservadas de Python

**Estado:** Aceptado (8 de noviembre de 2026)
**Fecha:** 8 de noviembre de 2026
**Origen:** las tres primeras corridas del pipeline en el caso de estudio del OE4 (`tienda_rural`, corridas `p1` a
`p3` en `diagnostico/oe4/tienda_rural/`), lanzadas con la hoja de aceptación ya congelada.
**Relacionado:** [ADR-029](ADR-029-psm-determinista.md) (nombres derivables) y
[ADR-056](ADR-056-juez-llm-en-el-oe3.md).

---

## Contexto

El caso de estudio tiene devoluciones, algo que ningún caso del corpus pedía. En las tres corridas el CIM registró el
término «Devolución» con el identificador `return`. Dos reglas deterministas de la Micro-QA del PIM chocan entonces:

1. las entidades del PIM deben usar exactamente los identificadores del glosario del CIM;
2. una entidad no puede llamarse como una palabra reservada de Python (`_nombres_derivables`).

Con `return` en el glosario no existe un PIM que cumpla ambas reglas. El LLM probó `return` (rechazado por la regla 2) y
`customer_return` (rechazado por la regla 1) y las tres corridas agotaron los 3 intentos del PIM. El defecto está en el
pipeline, no en el modelo: el CIM aceptaba un identificador que el PIM nunca podría usar.

## Decisión

El Micro-QA del CIM rechaza los identificadores del glosario que sean palabras reservadas de Python, con la misma lista
que usa el PIM para las entidades (`PALABRAS_RESERVADAS_PYTHON`). El mensaje pide un identificador más específico del
negocio (`return` → `sale_return`), de modo que el bucle de autocorrección del CIM lo resuelve en su propia capa.

## Consecuencias

- La regla es general: vale igual para `class`, `from` o `global`, no solo para este caso.
- El texto y la hoja del caso siguen congelados (v1, 8-nov); no se tocaron.
- Es un cambio posterior al congelamiento del pipeline y se declara en el Cap. 7. Las corridas `p1` a `p3` se conservan y
  se reportan como hallazgo del OE4 (0 de 3 llegan al código); las corridas `p4` a `p6` miden el pipeline corregido.
- El defecto ya estaba en el corpus: el CIM congelado v5 de `tienda_mascotas` (entrada del OE3) y el de la vuelta R3d
  (Cap. 5, donde mascotas agotó el PIM) tienen `return` en el glosario. Con esta regla esas entradas ya no pasarían el
  Micro-QA del CIM. El OE3 no cambia: se midió con la plataforma del tag `congelamiento-oe3b`, el defecto de la entrada
  afectó por igual a los cuatro candidatos y se reproduce desde ese tag.
- Para que el OE2 y el OE4 midan la misma plataforma, el lote de regresión se repite sobre el tag `plataforma-oe4`
  (vuelta R3e).
- El Ecore del CIM (`metamodelos/cim.ecore`) se regeneró porque lista sus restricciones.
