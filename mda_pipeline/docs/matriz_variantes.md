# Matriz de variantes por patrón

> 17‑oct‑2026. Cruza las variantes razonables de cada patrón del [alcance](alcance.md) con los
> seis casos de `corpus/casos/` y con los criterios congelados que las miden. Las variantes salen
> del catálogo de patrones y de lo habitual en un comercio minorista, **no** del texto del caso de
> prueba del OE4, que no se lee para esto.

**Qué significa cada estado.** Una variante está *medida* si un criterio congelado (`CA‑nn`) de
algún caso la comprueba desde fuera; *solo cubierta* si un caso la pide pero ningún criterio la
mide; *no cubierta* si ningún caso la pide. Medida no quiere decir que funcione: eso lo dice la
regresión. No cubierta no quiere decir que falle: quiere decir que el pipeline nunca se ajustó ni
se midió con ella, y que en esa parte lo más probable es que el cuerpo lo escriba el LLM (si
ninguna derivación determinista encaja, `NoTraducible`).

**Casos.** Escritos por IA: `simple_tienda_barrio` (Si), `facturacion_tienda` (Me) e
`inventario_proveedores` (Co). Dados por personas reales, con sus aclaraciones:
`tienda_mascotas` (Ma, simple), `kardex_llantas` (Ka, medio) y `farmacia` (Fa, complejo).

## P1 — CRUD de maestras

| Variante | Casos que la miden | Estado |
|---|---|---|
| Alta y consulta con identificador natural único | Si 01–04 · Ma 01–04 · Co 01 · Ka 01, 02 · Fa 01 | Medida |
| Clave foránea obligatoria a otra maestra (producto → categoría) | Si 05 | Medida |
| Listado filtrado por una clave foránea | Si 10 | Medida |
| Valor inicial fijado por el negocio (existencia 0) | Co 02 · Ma 03 | Medida |
| Modificar un atributo permitido (cantidad mínima, precio) | Co 13 · Ma 16 | Medida |
| Atributo que no se edita directamente (unidad inmutable; existencia solo por movimientos) | Co 03 · Ma 13 | Medida |
| Datos opcionales con valor por defecto (consumidor final) | Me 10, 11 · Fa 10, 11 | Medida |
| Baja de una maestra (desactivar) | Ma 26, 18 | Medida |
| Baja con referencias (no se borra lo que tiene uso: producto, categoría con productos) | Ma 21, 22 | Medida |
| Reactivar una maestra dada de baja | Ma 20 | Medida |
| Búsqueda por un atributo no clave (por nombre) | — | No cubierta |

## P2 — Cabecera–detalle

| Variante | Casos que la miden | Estado |
|---|---|---|
| Documento con líneas en una operación; total = suma de líneas | Me 01 · Co 04 · Fa 02, 04 | Medida |
| Precio de la línea tomado del maestro (venta) | Me 01 · Fa 04 | Medida |
| Precio de la línea ingresado en el documento (compra) | Co 04 · Fa 02 | Medida |
| Impuesto con una tarifa única en la cabecera (IVA 15 %) | Me 02 | Medida |
| Descuento sobre el total con un límite | Me 03, 04 | Medida |
| Atomicidad: una línea inválida rechaza el documento completo | Me 06 · Fa 07 | Medida |
| Numeración secuencial o única automática | Me 09 · Fa 09 | Medida |
| Documento inmutable una vez emitido | Me 12 | Medida |
| Anulación que conserva el documento | Me 13 | Medida |
| Referencia a un documento externo (factura del proveedor) | Co 04 | Medida |
| **Tarifas de impuesto distintas por producto** (IVA 0 % y 15 % en la misma venta) | — | **No cubierta** |
| **Descuento por línea** | — | **No cubierta** |
| Varias formas de pago en un documento (un segundo detalle) | — | No cubierta |
| Documento que refiere a otro (nota de crédito sobre una factura) | — | No cubierta |

## P3 — Movimientos de inventario con reglas de stock

| Variante | Casos que la miden | Estado |
|---|---|---|
| Movimiento explícito con su tipo (entrada, salida, devolución…) | Si 06, 07, 11 · Ma 05, 06, 08 | Medida |
| Movimiento como efecto de un documento o una operación (venta baja, compra sube) | Me 05 · Co 05 · Ka 03, 05 · Fa 02, 05 | Medida |
| Cantidad mayor que cero | Si 08 | Medida |
| La existencia nunca queda negativa (y vender exactamente lo que hay la deja en cero) | Si 09 · Me 06 · Co 09 · Ka 06 · Fa 07 · Ma 11, 12 | Medida |
| Baja por daño o pérdida | Co 08 | Medida |
| Stock mínimo y aviso para reponer | Me 07 · Co 12 | Medida |
| Reversión del movimiento al anular el documento | Me 14 | Medida |
| Movimiento no borrable ni editable | Co 11 · Ka 13 | Medida |
| Quién y cuándo en cada movimiento | Co 10 | Medida |
| Costo promedio ponderado (y salidas al costo promedio vigente) | Co 06 · Ka 07, 08 | Medida |
| Una unidad de medida por material | Co 02, 03 | Medida |
| Kárdex valorado: saldo en cantidad y en valor después de cada movimiento | Ka 09, 10 | Medida |
| Devolución de un cliente (entrada por devolución) | Ma 07, 17 | Medida |
| Ajuste por conteo físico (la existencia pasa al valor contado) | Ma 14, 15 | Medida |
| Ajuste compensatorio con motivo | Ka 11, 12 | Medida |
| Precio congelado en el movimiento de venta (no cambia si después cambia el precio) | Ma 16 | Medida |
| Lotes y fecha de caducidad, con venta del lote que caduca antes | Fa 03, 05, 06, 08 | Medida; el OCL no ordena, así que es probable que la escriba el LLM |
| Conversión de unidades (se compra por caja, se vende por unidad) | — | No cubierta |
| Varias bodegas o sucursales (existencia por bodega, con entidad intermedia) | — | No cubierta |

## P4 — Roles declarados por el negocio

Los permisos no tienen criterios de aceptación: los mide la Macro‑QA con sondas por rol (C5),
iniciando sesión como cada actor. Por eso aquí casi todo queda como *solo cubierta*.

| Variante | Casos que la piden | Estado |
|---|---|---|
| Operación reservada a un rol (solo el dueño anula, cambia precios o registra ajustes) | Me · Co · Ka | Solo cubierta: la miden las sondas de permisos |
| Rol de solo lectura (el gerente solo mira reportes) | Co | Solo cubierta: la miden las sondas de permisos |
| Varios roles con permisos distintos sobre las mismas entidades | Me · Co · Ka | Solo cubierta: la miden las sondas de permisos |
| Registro del usuario que hizo la operación | Co 10 | Medida |
| Administración de usuarios desde la aplicación (solo el dueño los crea) | Ka · Fa · Ma | Solo cubierta: la plataforma siembra un usuario por rol y solo expone `/auth/login`; ningún caso la puede medir |
| Usuario con más de un rol | — | No cubierta |
| Restricción por propiedad (un cajero solo ve sus ventas) | — | No cubierta |

## P5 — Informes con agregaciones simples

| Variante | Casos que la miden | Estado |
|---|---|---|
| Suma y conteo por día | Me 15 | Medida |
| Suma por período agrupada por una entidad (por proveedor, por producto) | Co 16 · Ma 25 | Medida |
| Ranking (productos más vendidos) | Me 17 | Medida |
| Excluir documentos por estado (anuladas fuera) | Me 16 | Medida |
| Separar por tipo de movimiento (solo las salidas son ventas; devoluciones aparte) | Ma 10, 17 | Medida |
| Ausencia en el período (sin compras ni salidas en el mes) | Co 15 | Medida |
| Valorización (existencia × costo promedio) | Co 14 · Ka 10 | Medida |
| Agrupado por categoría | Ma 23 | Medida |
| Rango de fechas elegido por el usuario (desde–hasta) | Fa 13 · Ma 24 | Medida |
| Por vendedor o cajero | — | No cubierta |
| Ganancia o margen (venta menos costo) | Co (solo como motivo) | Solo cubierta: el complejo la nombra («para sacar bien la ganancia») pero no pide el informe |

## Facturación electrónica (P1 + P2 + datos del comprobante)

| Variante | Casos que la miden | Estado |
|---|---|---|
| Número del comprobante, fecha, subtotal sin IVA, IVA y total | Me 08 · Fa 09 | Medida |
| Datos del comprador o consumidor final (y datos obligatorios cuando se dan) | Me 10, 11 · Fa 10–12 | Medida |
| Anulación que conserva la factura | Me 13 | Medida |
| Validación de la cédula o el RUC (dígito verificador) | — | No cubierta; el subconjunto de OCL (ADR‑022) no tiene `mod` ni operaciones de texto (`substring`, `at`), así que hoy no se podría expresar como regla del PIM |

## Resumen

| Patrón | Variantes | Medidas | Solo cubiertas | No cubiertas |
|---|---|---|---|---|
| P1 | 11 | 10 | 0 | 1 |
| P2 | 14 | 10 | 0 | 4 |
| P3 | 19 | 17 | 0 | 2 |
| P4 | 7 | 1 | 4 | 2 |
| P5 | 11 | 9 | 1 | 1 |
| Facturación | 4 | 3 | 0 | 1 |
| **Total** | **66** | **50** | **5** | **11** |

Del 16 al 17‑oct, los tres casos de personas reales llevaron las variantes medidas de 38 (de 60) a
50 (de 66): la lista creció con lo que pidieron y que no estaba prevista.
`tienda_mascotas` cerró cuatro de los huecos que más pesaban: baja de maestras, devolución de un
cliente, ajuste por conteo y agrupado por categoría.

## Huecos que quedan

1. **IVA 0 % y 15 % en la misma venta (P2).** En Ecuador muchos alimentos básicos y los
   medicamentos tienen tarifa 0 %; solo el medio ejercita una tarifa, fija en la cabecera.
2. **Descuento por línea (P2).**
3. **Administración de usuarios (P4).** No es un hueco de los casos sino de la plataforma: tres
   clientes reales la pidieron y el código generado no la ofrece. Va a limitaciones, o al trabajo
   futuro de P4.

Los demás (formas de pago, nota de crédito, conversión de unidades, varias bodegas, usuario con
varios roles, restricción por propiedad, informe por vendedor, búsqueda por nombre, validación del
RUC) son menos frecuentes o rozan el límite del alcance.

## Qué hacer con los huecos

Los dos de P2 solo caben en un caso con cabecera–detalle (medio o complejo). Con seis casos ya
congelados y el congelamiento del 1‑nov cerca, lo razonable es **declararlos** en la sección de
limitaciones como «variantes del alcance no validadas», con esta tabla como respaldo. Si el caso
del OE4 pide alguna, su resultado se lee a la luz de esto, y el pipeline no se ajusta después de
verlo.
