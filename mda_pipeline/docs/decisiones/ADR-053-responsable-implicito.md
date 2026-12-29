# ADR-053 — El responsable implícito: toda referencia obligatoria tiene origen

**Estado:** Aceptado (implementado el 21 de octubre de 2026, antes del congelamiento)
**Fecha:** 21 de octubre de 2026
**Origen:** lote de verificación M6/M6hex (`diagnostico/lote_verificacion.sh`, 21‑oct). Los criterios del dueño cayeron
en el Kárdex (8 → 2 de 13) y en el Complejo (16 → 3 de 16), con las rutas casi todas conformes.
**Amplía:** [ADR-051](ADR-051-dueno-de-la-instancia.md) (dueño de la instancia) y la reparación en ejecución
([ADR-042](ADR-042-reparacion-en-ejecucion.md)).

---

## Contexto

Los dos casos tenían el mismo hueco en el PIM:

- El movimiento de inventario exige quién lo registra: `kardex_entry → user` en el Kárdex y
  `stock_movement → staff_member` en el Complejo, ambas relaciones obligatorias.
- **Ninguna operación recibía ese dato.** El motor no podía derivar el cuerpo: «al crear cada `stock_movement` no se
  sabe qué valor toma `staff_member_id`».
- **El LLM improvisó** con «el primer miembro del personal de la tabla».
  - En las sondas había personal sembrado y la ruta respondía bien.
  - En la aceptación no lo había, y la compra fallaba en casi todos los escenarios.
  - Aun con personal, el responsable habría sido cualquiera.

Además, en hexagonal la fila se guarda en el adaptador de persistencia, que es una plantilla. El rechazo de la base
(`NotNullViolation`) se atribuía a la plantilla, y la reparación en ejecución, que solo actúa sobre cuerpos del modelo,
nunca devolvía ese cuerpo al agente. Por eso el Complejo bajó de 0,93 (por capas) a 0,64 (hexagonal) con el mismo PIM.

## Decisión

1. **Regla del Micro‑QA del PIM `_referencias_con_origen`.**
   - Alcance: cada clave obligatoria de una fila que la operación crea.
   - Qué filas crea una operación:
     - la de su entidad, si es un alta;
     - las de otra entidad que una postcondición deja creadas: `E.allInstances()->exists(e | …)`, o en un alta
       `->select(e | … self …)`.
   - Una consulta o un listado no crean filas.
   - La clave tiene origen si se cumple alguna de estas condiciones:
     - el destino es la entidad de la operación u otra fila que crea;
     - llega una entrada `d`, `d_id`, `d_ids` o el identificador natural de D;
     - una entrada lista es de D o referencia a D (la línea trae su producto);
     - la fila de otra entrada lo referencia (la factura toma el cliente de su venta);
     - la postcondición la fija.
   - Las claves se calculan con `claves_foraneas()` (`pim_a_psm.py`), con las mismas columnas NOT NULL que tendrá la
     base. Una prueba lo compara con el PSM derivado.
   - El mensaje pide recibir el responsable como entrada, «no la deduzcas eligiendo un registro cualquiera».
2. **El motor usa esa entrada.** Al crear una fila de otra entidad, una entrada `<d>_id` llena la clave hacia D. Con
   eso, la compra del Complejo pasa a derivarse del OCL, sin LLM.
3. **La sesión la llena (M6g, sin cambios).** Si el actor está registrado como esa entidad, el bodeguero de un
   `staff_member`, su entrada `staff_member_id` ya se reemplaza por el registro del usuario de la sesión. La Macro‑QA
   siembra ese registro en los escenarios, porque ahora hay entradas propias.
4. **Atribución en la persistencia.** Si la base rechaza una fila en una plantilla (`IntegrityError`,
   `NotNullViolation`, clave foránea, única, `CHECK`), el fallo es del cuerpo que aparece más abajo en la traza, que
   fue quien armó los datos. Otro error de una plantilla sigue siendo de la plantilla.

## Calibración

| PIM revisados | Marcados | De M5b5 (entradas v3 del OE3) | Falsos positivos encontrados |
|---|---|---|---|
| 151 (todas las regresiones guardadas) | 24 | ninguno | ninguno |

Lo que la regla marca son huecos reales:

- el mismo responsable (`user`, `staff_member`) en 9 fases;
- la venta que exige una factura que nadie crea;
- un movimiento de material que crea una entrada sin proveedor.

Dos intentos anteriores marcaban reportes y facturas con su cliente. Se corrigieron antes de aceptar la regla:

- un `select` en una consulta solo filtra;
- el cliente llega por la venta o por su identificador natural.

## Consecuencias

- Los PIM del Kárdex y del Complejo de M6 ya no superan el Micro‑QA. El agente PIM recibe el mensaje y agrega la
  entrada en su reparación. Puede costar un intento más de la capa.
- Si el actor no está registrado como esa entidad (el `user` del Kárdex), la entrada la envía el cliente de la API.
  Es correcto pero menos natural que la sesión. Que el CIM marque `registrado_como` en esos actores queda como mejora.
- La regresión debe repetirse antes de congelar las entradas v4 del OE3: los PIM de M6 tienen el hueco.
- Pruebas: `tests/test_responsable_implicito.py` (8), con el PIM real del Complejo de M6 como fixture.
