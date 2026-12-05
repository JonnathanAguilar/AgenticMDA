# ADR-033 — Cabecera–detalle: contrato de las líneas y cuerpo derivado del PIM

**Estado:** Aceptado (implementado el 10 de octubre de 2026, fase C2)
**Fecha:** 10 de octubre de 2026
**Origen:** diagnóstico del 10‑oct, falla F01 (causa raíz n.º 1: «la frontera
M2T ↔ LLM no tiene contrato para los datos compuestos»). Plan de corrección,
fase C2. Patrón P2 del [alcance](../alcance.md).
**Amplía:** ADR-030 (cuerpos derivados del PIM), que dejaba al agente toda operación con una lista.

---

## Contexto

El patrón cabecera–detalle (una venta con sus líneas, una compra con las suyas) es el núcleo
del comercio al por menor. En el diagnóstico rompió el 100 % del nivel medio:

- La entrada `lines: lista de sale_line` se generaba como `list[dict]` sin campos.
- La FK de la línea al producto no es un atributo de `sale_line` sino una **relación**
  del PIM. Desde R2-F2 las relaciones no se repiten como atributos, así que nadie la veía.
- El cuerpo del modelo leía `line["product_id"]` y la sonda enviaba la línea sin él:
  `422 El producto None no existe`, y 13 rutas dependientes sin ejecutar.
- La derivación de R2-F3 rechazaba toda lista («crear o recorrer sus elementos no está
  especificado»), de modo que la operación central del caso la escribía siempre el LLM.

Sin embargo, el PIM sí especifica todo lo necesario: la relación con su cardinalidad, los
atributos de la línea, las invariantes de cálculo (`self.line_amount = self.quantity *
self.unit_price`) y las pre y postcondiciones en OCL, incluido a veces el efecto en el stock
(`lines->forAll(l | p.stock = p.stock@pre - l.quantity)`).

## Decisión

1. **Contrato del elemento** (`services/transformaciones/detalle.py`), derivado del PIM y del
   PSM, que trae cada elemento:
   - las claves foráneas de su tabla hacia otras entidades (`product_id`), salvo la de la
     cabecera. Las cabeceras de un elemento son las entidades que «tienen muchos» de él;
   - sus atributos de entrada;
   - como opcionales, los que tienen valor inicial y los que se pueden **copiar de la fila
     referenciada**: un atributo que se llama como uno de ella o termina en él, con el
     mismo tipo (`unit_price` ← `product.price`). Si el usuario lo envía, prevalece;
   - y no pide los atributos que una invariante define como cálculo sobre los propios.
2. El mismo contrato lo usan **cuatro consumidores**, de modo que no pueden divergir:
   - el esquema Pydantic de la ruta: una clase por elemento, y el router entrega dicts;
   - el prompt del CODE (v3), para las listas que sigan en el agente;
   - las sondas de la Macro-QA;
   - el plan de aceptación.
3. **Cuerpo derivado** del alta de una cabecera con su detalle (solo en el estilo por capas):
   - completar cada línea: su fila referenciada existe, lo que falta se copia y los
     calculados se calculan;
   - guardas desde las precondiciones;
   - alta de la cabecera con sus postcondiciones (`self.subtotal = lines->collect(l |
     l.line_amount)->sum()`);
   - alta de cada línea con la clave de la cabecera;
   - efectos por línea sobre la fila referenciada, con `@pre` y `implies`.
4. De paso, dos reglas generales del derivador:
   - en un alta, una entrada opcional que no llega toma el valor inicial de su atributo;
   - `E->exists(e | e.a = self.a)` es una tautología, no una asignación.

## Alternativas consideradas

| Alternativa | Por qué no |
|---|---|
| Repetir la FK como atributo del elemento en el PIM | Contradice R2-F2 (las relaciones no se duplican) y depende de que el LLM del PIM lo haga |
| Tipar la lista y dejar el cuerpo al LLM | Resuelve el contrato, no la variabilidad: la operación central seguiría en el agente |
| Exigir siempre `unit_price` en la línea | Una venta de mostrador toma el precio del catálogo; una compra lo pacta. El opcional con copia cubre los dos casos con el mismo contrato |
| Derivar también en la hexagonal | El estilo está congelado para los experimentos (R2-F8); queda como trabajo futuro |

## Consecuencias

- El efecto en el stock sale de plantilla **solo si el PIM lo declara** como postcondición
  de la venta. Si el PIM lo pone en otra operación (`decrease_stock_on_sale`), la venta no
  lo aplica; es fiel al modelo, no lo inventa.
- La copia desde la fila referenciada es una convención de nombres. Un nombre distinto
  (`unit_cost`) se pide como obligatorio, que es lo correcto en una compra.
- Un cliente que enviaba líneas con campos arbitrarios ahora recibe 422 de contrato.

## Relación con los objetivos de la tesis

- **OE1:** la frontera entre transformación y punto de decisión se mueve, porque el PIM ya
  especifica la cabecera–detalle.
- **OE3 y OE4:** el patrón P2 deja de depender del LLM.
