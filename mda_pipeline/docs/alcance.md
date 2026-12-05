# Alcance de la tesis

> Fijado el 10‑oct‑2026 (C0 del plan de corrección). Congelamiento
> de la arquitectura: **1‑nov‑2026**. Tesis terminada: **27‑nov‑2026**. 

## Sector

**Análisis comparativo de aplicaciones web de gestión comercial para micro y pequeñas empresas
del sector de comercio al por menor en Ecuador, considerando las funcionalidades de ventas,
inventario, compras, facturación electrónica y generación de reportes.** Según el Código
Orgánico de la Producción, Comercio e Inversiones (COPCI), una microempresa tiene de 1 a 9
trabajadores y una pequeña empresa, de 10 a 49. Ajustado el 16‑oct; la versión para los tutores
está en Notion («Alcance definido»).

> **Decisión del 6‑nov‑2026.** El alcance pasa a «micro y pequeñas» (COPCI, 1–49), porque el caso
> simple y el caso del OE4 son microempresas.

El alcance se declara por **tipo de aplicación y patrones estructurales**, no por giro del
negocio: una ferretería, una farmacia, una tienda de llantas o un bazar comparten los
mismos patrones. Las transformaciones deterministas se escriben por patrón y nunca para un
caso concreto.

## Plataforma fija

- FastAPI + PostgreSQL, estilo **por capas**. Sin Express.
- El ARQ y las plantillas hexagonales se conservan en el código, pero los experimentos no
  los usan (ver «Justificación del estilo fijo»).
- PATRONES (Strategy) se desactiva en los experimentos.

## Catálogo de patrones

| # | Patrón | Qué incluye | Ejemplo |
|---|---|---|---|
| P1 | **CRUD de maestras** | Alta, consulta, listado, modificación y baja de catálogos; identificador natural único; invariantes simples | Producto, categoría, cliente, proveedor |
| P2 | **Cabecera–detalle** | Un documento con sus líneas (atributos de la línea + FK al producto), registrado en una sola operación; ventas **y** compras | Venta con sus líneas; compra a un proveedor con sus líneas |
| P3 | **Movimientos de inventario con reglas de stock** | Entradas y salidas que suben o bajan la existencia; la existencia nunca queda negativa; stock mínimo | Entrada de mercadería, salida por venta, baja por daño |
| P4 | **Roles declarados por el negocio** | Actores con permisos sobre operaciones («solo el dueño anula facturas»), aplicados por la plataforma y no por parámetros de la operación | Dueño, cajero, bodeguero, gerente |
| P5 | **Informes con agregaciones simples** | `sum` / `count` por período o por categoría, sin analítica compleja | Ventas del día, compras por proveedor en el mes, productos más vendidos |

**Facturación electrónica** se cubre con P1 y P2 más los datos del comprobante: número con
establecimiento, punto de emisión y secuencial (001‑001‑000000123), fecha de emisión, cédula o
RUC del comprador o «consumidor final», IVA desglosado y anulación que conserva la factura. El
**envío al SRI** (firma, clave de acceso y autorización) es una integración externa y queda
fuera.

Qué variantes de cada patrón ejercitan los casos de desarrollo, cuáles mide un criterio
congelado y cuáles quedan sin validar: [matriz de variantes](matriz_variantes.md).

## Fuera de alcance

- Relaciones **N:M sin una entidad intermedia explícita** (el PIM no las produjo en 9/9
  corridas; si el negocio las necesita, se modelan con su entidad intermedia).
- **Integraciones externas**: el envío del comprobante al SRI (firma, clave de acceso y
  autorización), pasarelas de pago, correo y mensajería.
- **Autenticación federada** (OAuth, SSO). Los roles de P4 usan usuarios locales con token.
- **Flujos con estados complejos** (máquinas de estado de varios pasos, aprobaciones
  encadenadas) y **tiempo real**.
- Analítica compleja: proyecciones, máximos o mínimos por fecha («el proveedor con mejor
  precio últimamente»), tableros con filtros cruzados.

## Patrón → estado según el diagnóstico → fase que lo resuelve

| Patrón | Estado (DIAGNOSTICO, 9 corridas) | Fallas | Fase |
|---|---|---|---|
| P1 CRUD de maestras | ✅ Funciona: nivel simple 3/3 con nivel 4; las plantillas construyen, arrancan y aplican el DDL en 11/11 proyectos. Las operaciones duplicadas por actor inflan la superficie | F09 | Backend listo; C5 (sin duplicados por actor), C6 (frontend) |
| P2 Cabecera–detalle | ❌ Roto: 0/3 sistemas funcionales en el nivel medio; `lines: list[dict]` sin contrato y la FK de la línea no se envía | F01, F06 | **C2** (líneas tipadas y cuerpo por plantilla) |
| P3 Movimientos con reglas de stock | 🟡 Funciona en el simple (3/3); una RN restrictiva no llega a todas las operaciones que tocan su atributo (la salva el CHECK) | F10, F11 | C2 (efecto de la venta y la compra en el stock), **C7** (cobertura de RN) |
| P4 Roles declarados | ❌ Roto: los permisos se modelan como parámetros (`registered_by`) u operaciones ficticias; el cuerpo LLM inventa literales; las preguntas de roles quedan sin respuesta | F05, F09 | **C4** (preguntas en el chat), **C5** (roles por plantilla) |
| P5 Informes con agregaciones | 🟡 Parcial: todos los 5xx del nivel complejo son informes; la derivación no cubre agregaciones y los escribe el LLM | F06, F11 | **C7** (plantillas de agregación) |

La medición que sostiene estos estados se corrige en **C1** (F02, F06, F13, F15): la tasa
real de rutas conformes es la métrica principal.

## Justificación del estilo fijo (R2‑F8 congelada)

La arquitectura hexagonal se justifica cuando hay adaptadores sustituibles: pasarelas de
pago, varios canales de notificación, cambio de proveedor de datos. Este alcance excluye
las integraciones externas, así que ningún caso del corpus ejercería esa variabilidad y la
comparación entre estilos no mediría nada del dominio. Por eso los experimentos fijan el
estilo por capas sin llamar al ARQ (`OMITIR_ARQ=true`). El código del ARQ, el árbol de
utilidad previsto en R2‑F8 y las plantillas hexagonales quedan como **trabajo futuro**,
junto con las integraciones que los harían necesarios.

## Casos

- **Desarrollo** (se ajusta la arquitectura con ellos), todos en `mda_pipeline/corpus/casos/<caso>/`
  con su `texto.md` y su `aceptacion.json`: `simple_tienda_barrio` (simple: bazar y papelería),
  `facturacion_tienda` (medio: abarrotes con factura electrónica, 11 personas) e
  `inventario_proveedores` (complejo: ferretería con compras con detalle, 18 trabajadores).
- **Textos v3 (16‑oct).** El medio dice quién numera la factura, qué pasa con una anulada, que
  el descuento es sobre la venta y que el producto guarda su cantidad mínima; el complejo, que
  el costo promedio se pondera por la cantidad de cada compra y que la existencia solo entra
  por compras. Cada hoja de aceptación se congela con el SHA‑256 de su texto
  (`scripts/congelar_aceptacion.py`) y la medición no corre si alguno de los dos cambió. En
  Atlas: simple v2, medio v5, complejo v4 (un párrafo por línea; hojas v2). `reservas_consultorio` sale del corpus (fuera de alcance).
- **Casos de personas reales (16 y 17‑oct).** `tienda_mascotas` (simple: categorías, productos,
  devoluciones, ajustes por conteo y bajas), `kardex_llantas` (medio: importadora que vende al por
  mayor y menor; kárdex valorado por costo promedio, ajustes con motivo) y `farmacia` (complejo:
  las cinco funcionalidades, existencia por lote y venta del lote que caduca antes). Sus textos son
  breves (de 73 a 156 palabras), así que llevan `aclaraciones.json` con las respuestas de sus autores,
  congeladas con la hoja (26, 13 y 14 criterios; `scripts/preguntas_del_caso.py`,
  [ADR‑045](decisiones/ADR-045-frontera-de-alcance.md)). En `tienda_mascotas`, dos preguntas son
  del agente de requisitos y cuatro del analista, marcadas en su `motivo`. Con ellos, la
  [matriz de variantes](matriz_variantes.md) pasa a 50 variantes medidas de 66; los huecos que
  quedan son el IVA 0 % y 15 % y el descuento por línea (P2), y la administración de usuarios, que
  la plataforma no ofrece.

- **Autoría y equilibrio (17‑oct).** Seis casos, dos por nivel: simple (`simple_tienda_barrio`,
  `tienda_mascotas`), medio (`facturacion_tienda`, `kardex_llantas`) y complejo
  (`inventario_proveedores`, `farmacia`). Tres los escribió una IA (`simple_tienda_barrio`,
  `facturacion_tienda`, `inventario_proveedores`) y tres los dieron personas reales
  (`kardex_llantas`, `farmacia`, `tienda_mascotas`); `casos.json` lo registra en `autoria`.

## Frontera de alcance en el pipeline

Lo de «Fuera de alcance» no es solo documentación: el agente de requisitos registra en
`fuera_de_alcance` lo que el texto pide y queda fuera, con la cita, la categoría, el motivo y
lo que el sistema hace en su lugar. Un Micro‑QA comprueba que la cita esté en el texto, el CIM la
recibe sin cambios y no la modela, y el chat de la revisión de requisitos (la inspección)
explica al dueño qué cubre el sistema y qué no. El catálogo de categorías vive en
`schemas/layers/requisitos.py` ([ADR‑045](decisiones/ADR-045-frontera-de-alcance.md)).
- **Ajustes del 16‑oct.** El medio gana los datos de la factura electrónica y «emitida» en
  lugar de «impresa». El complejo pasa de distribuidora a ferretería (comercio al por menor),
  registra la compra con sus líneas (P2 en compras, que ningún caso cubría) y pierde dos
  requisitos fuera de alcance: la sugerencia del proveedor con mejor precio y la aprobación de
  pedidos. Las regresiones de C1 a M4 usan los textos anteriores (versión 1 de los casos).
- **Prueba** (OE4): un caso real que integre las cinco funcionalidades; se propone un
  minimarket («Reina del Cisne»). Sale de las palabras del dueño, solo se le quita lo que está
  fuera de alcance (y se documenta), se congela con su hash antes de la primera ejecución y no
  lo redacta quien ajustó el pipeline. No se crea ni se ajusta nada en función de él.
