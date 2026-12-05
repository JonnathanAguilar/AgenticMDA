# ADR-022 — Restricciones del PIM en un subconjunto de OCL

**Estado:** Aceptado (implementado en R1-F7)
**Fecha:** 29 de septiembre de 2026
**Fase:** Reunión 01

> **Nota de implementación (R1-F7).** Al implementarla se precisaron cuatro puntos:
> - **`ocl` es opcional en las condiciones** y obligatorio en las invariantes. Hay
>   condiciones que no son expresables sobre el modelo, como quién ejecuta la operación.
>   Un texto suelto se normaliza a `{texto, ocl: null}` para no invalidar los artefactos
>   anteriores.
> - **El subconjunto suma operaciones de colección** a las cinco de esta decisión:
>   `allInstances()`, `notEmpty`, `sum`, `excludes`, `select`, `reject`, `collect` e
>   `isUnique`. Sin ellas no se expresan la unicidad ni los totales, que son las reglas
>   típicas de una PYME. Los valores de una enumeración se escriben como texto y se
>   comprueban contra `valores_admitidos`.
> - **La traducción a CHECK excluye la aritmética.** Una igualdad calculada sobre NUMERIC
>   redondeado rechazaría filas correctas. Si el agente ya escribió la misma condición, se
>   compara la expresión normalizada y no se duplica.
> - **El CHECK lo agrega un validador posterior del PSM**, así queda visible en el
>   artefacto y llega al DDL.

---

## Contexto

Las precondiciones y postcondiciones de las operaciones del PIM son texto libre. El
Micro-QA no puede verificar que se refieran a entidades y atributos que existen, y el
agente de código las interpreta sin garantía. En la reunión 01 se pidió incorporar
OCL (Object Constraint Language), el estándar de la OMG para restricciones sobre
modelos, que es parte natural de MDA.

## Decisión

**Primero: el texto se conserva y la expresión OCL se añade.**
- Las pre y postcondiciones pasan de `str` a `{texto, ocl}`. El texto sigue siendo la
  explicación legible, y la expresión es lo que se verifica.
- Las entidades suman `invariantes[{origen_cim, texto, ocl}]` para las RN de tipo
  restricción y validación.

**Segundo: un subconjunto cerrado, con parser propio (`lark`).**
- Navegación: `self.atributo` y `self.rol.atributo`.
- Operadores: comparaciones y `and`, `or`, `not`, `implies`.
- Colecciones: `size()`, `isEmpty()`, `forAll`, `exists`, `includes`.
- En postcondiciones: `@pre` y `result`.

**Tercero: el Micro-QA del PIM verifica** que la expresión parsea y que cada entidad,
atributo y rol navegado existe en el PIM. Los errores tienen el formato de
retroalimentación de reparación.

**Cuarto: se usa aguas abajo.**
- Las invariantes simples (una comparación sobre un atributo) se traducen de forma
  determinista a `CHECK` del PSM, trazadas a su RN.
- El OCL aparece en los contratos de los puntos de extensión que recibe el agente de
  código.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **OCL completo con una herramienta externa (Eclipse OCL, USE)** | Dependencia Java y un metamodelo UML/Ecore que el PIM en JSON no tiene. |
| **Reemplazar el texto por OCL** | Pierde la legibilidad para la revisión humana (ADR-019). |
| **Expresiones Python en lugar de OCL** | No es el estándar de MDA y mezcla el PIM con una plataforma. |

## Consecuencias

- Las restricciones pasan a ser verificables en el nivel independiente de plataforma.
- El prompt del PIM crece. Es una nueva versión del paquete en Atlas (ADR-018).
