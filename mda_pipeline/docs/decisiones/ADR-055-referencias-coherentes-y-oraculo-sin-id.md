# ADR-055 — Referencias que se contradicen y listados sin `id` en el oráculo

**Estado:** Aceptado (implementado el 21 de octubre de 2026, antes del congelamiento)
**Fecha:** 21 de octubre de 2026
**Origen:** lote de verificación M6v2/M6v2hex (`FASE=M6v2 bash diagnostico/lote_verificacion.sh`, 21‑oct). Es la
revisión que debía preceder al congelamiento de las entradas v4 del OE3.
**Amplía:** [ADR-053](ADR-053-responsable-implicito.md) (reglas de origen de las referencias) y el oráculo OCL de la
Macro‑QA.

---

## Contexto

El lote confirmó ADR-053 y ADR-054:

- **Kárdex:** de 2/13 a 12/13 criterios.
- **Complejo:** de 3/16 a 16/16.
- **Credenciales:** la regla actuó en tres PIM, con un solo reintento cada uno.

Quedaron dos hallazgos.

1. **Farmacia, 2/14 criterios en los dos estilos.**
   - La línea de compra recibía el medicamento (`product_id`) y el lote (`batch_id`), y el lote ya es de un medicamento.
   - Nada exigía que fueran el mismo. La compra sumaba la existencia al lote de otro medicamento y la venta respondía
     «disponible 0».
   - El cuerpo derivado del OCL hacía exactamente lo que el PIM decía: el hueco era del PIM.
   - El mismo hueco está en el PIM de M5b5, de donde salieron las entradas v3. Explica la aceptación de 0,07 de la
     farmacia en el piloto del OE3.
2. **Simple, tasa semántica 0,60 con 11/11 criterios.**
   - El listado de productos por categoría declara una salida de solo algunos campos: código, nombre, precio y
     existencia, sin `id`.
   - El oráculo comprobaba `result->includes(p)` buscando `elemento.get("id")`, que siempre vale `None`. Era un falso
     «no cumple»: un defecto del instrumento, no del sistema generado.

## Decisión

1. **Regla del Micro‑QA del PIM `_referencias_coherentes`.**
   - Qué revisa: lo que el cliente envía para crear una fila L, sean las líneas de una entrada lista (sin la cabecera
     que crea la operación) o las entradas de la propia operación.
   - Cuándo marca: si eso referencia a B y a D, B exige su D, y ninguna expresión OCL del PIM los ata
     (`l.batch.product = l.product`).
   - El mensaje propone tres arreglos:
     - exigir que coincidan en una precondición;
     - no pedir la referencia que sale de la otra;
     - crear la fila intermedia en la operación, si nace con ella.
   - Si B → D es opcional, no se exige: la venta sin cliente cuya factura sí lo nombra no se contradice.
   - Con la precondición, el motor sigue derivando la compra del OCL y además comprueba
     `batch.product_id == product.id`.
2. **El oráculo compara las filas de una respuesta por su `id` o por el identificador natural.**
   - Si las filas no traen `id` pero sí todos los atributos del identificador natural de la entidad (`product_code`),
     compara por ellos.
   - Si no traen ninguno de los dos, la postcondición es «no evaluable». La respuesta no permite saber qué instancia es
     cada fila.
   - Solo cambia el oráculo (`oraculo=True`): el motor de cuerpos se comporta igual.

## Calibración

| Regla | PIM revisados | Marcados | Qué marca |
|---|---|---|---|
| `_referencias_coherentes` | 163 (todas las carpetas de regresión) | 7 | La misma línea de compra de la farmacia: M5 ×2, M5b3, M5b4, M5b5, M6v2, M6v2hex |
| Oráculo sin `id` | 163 | 15 postcondiciones | 7 pasan a evaluarse por el identificador natural; 8 pasan a «no evaluable» |

Se descartaron dos versiones de la regla:

- **«Toda entidad tiene quien la cree».** Marcaba 93 de 163 PIM: el cliente que crea la factura, la orden que deja la
  alerta. Su detector de altas no reconoce esas formas legítimas.
- **El triángulo sin restricciones.** Marcaba 31: incluía las filas que la operación arma desde una sola fuente (el
  movimiento del kárdex que crea el ajuste), que son coherentes por construcción.

## Repeticiones de la farmacia y dos ajustes del Micro‑QA

Con la regla nueva, la farmacia agotó tres veces seguidas los 3 intentos del PIM (M6v2f, M6v2g y M6v2h). Las
tres corridas se conservan como datos. Los registros muestran dos causas que no eran de la regla.

1. **Un error de una entidad ocultaba las reglas del PIM.** El identificador natural de `batch` citaba `product`, que
   es una referencia, no un atributo. Esa validación corría al validar la entidad, antes que las reglas del PIM. El
   primer intento solo informaba eso, y los nueve problemas restantes aparecían en el segundo.
   - Ajuste: ahora es la regla `_identificadores_naturales_existen`, la segunda de la lista, y sale junto con las
     demás.
   - Cuando lo citado es una referencia, el mensaje lo dice.
2. **La historia de ingresar no tenía adónde ir.**
   - Conflicto: el CIM de la farmacia trae «Ingresar con mi propio usuario y clave». `_sin_credenciales` borra la
     operación de inicio de sesión, y la trazabilidad pide formalizar la historia.
   - Efecto: el agente volvía a crear la operación.
   - En M6v2 la había resuelto solo, poniendo la historia en `otras_historias` del alta del empleado.
   - Ajuste: el mensaje ahora lo indica, con el mismo patrón que la regla de roles.

Además, el rechazo por referencias que se contradicen ahora trae la precondición exacta de cada operación, en lugar
de una sugerencia general.

En la cuarta repetición (M6v2i) el PIM se aprobó en 3 intentos, pero la compra decía
`b.batch_stock = b.batch_stock + l.quantity`.

- Sin `@pre`, los dos lados son el valor final, así que la igualdad solo se cumple con una cantidad cero.
- Resultado: la compra no sumaba existencia y la venta respondía «disponible 0» (1 de 14 criterios).
- Regla nueva `_acumulados_con_pre`: rechaza `x = x ± q` sin `@pre` en una postcondición.
  - Calibrada sobre 166 PIM: ese es el único caso y no hay falsos positivos.
  - Con `@pre`, el mismo PIM supera todo el Micro‑QA.

Se acordó repetir la farmacia una vez más con esta regla. Si no sale bien, el caso va a la reunión del 24‑oct sin más
ajustes.

## Consecuencias

- **La farmacia se repite completa** (por capas y en hexagonal con el mismo PIM). Sus entradas v4 salen de esa
  corrida. Los otros cinco casos se congelan desde M6v2, cuyos PIM superan las reglas vigentes.
- **Simple se vuelve a medir** desde su PSM con el mismo PIM, para registrar su tasa semántica con el oráculo corregido.
- **Tasas semánticas anteriores:** las de fases que tenían listados filtrados sin `id` (M5, M5b3, M5b4, M5b5, C2 y C7)
  estaban subestimadas. Se declara en la tesis; no se recalculan.
- **Pruebas:**
  - `tests/test_referencias_coherentes.py` (3), con el PIM real de la farmacia de M6v2 como fixture;
  - `tests/test_oraculo.py`: el listado sin `id` del caso simple de M6v2.
