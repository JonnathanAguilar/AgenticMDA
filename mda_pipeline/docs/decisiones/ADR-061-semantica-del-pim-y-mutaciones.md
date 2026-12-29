# ADR-061: Reglas semánticas del Micro-QA y del modelado tras el segundo caso del OE4

**Estado:** Aceptado (21 de noviembre de 2026)
**Fecha:** 21 de noviembre de 2026
**Origen:** decisión del autor, con el visto bueno del director: los fallos de la ferretería (segundo caso del OE4) se
corrigen en la plataforma y las corridas del OE4 se repiten con la plataforma corregida, reemplazando las anteriores.
**Relacionado:** [ADR-059](ADR-059-correcciones-tras-la-primera-corrida-del-oe4.md),
`evaluacion/oe4/fallos_por_causa.md`, `tests/test_oe4_correcciones.py` (R4), `tests/test_mutaciones.py`.

---

## Contexto

En la ferretería, 30 de los 57 criterios fallidos tenían una causa semántica de fondo, todas en el modelado del PIM o
de los requisitos: descuento obligatorio, IVA con tasa fija y antes del descuento, proformas guardadas con líneas de
venta, lista de productos por agotarse sobre una entidad que nadie crea, existencia separada por modalidad de venta,
gastos del local declarados fuera de alcance y un IVA calculado que contradice «la nota de venta no lleva IVA». Además,
las pruebas de mutación mostraban que el Micro-QA no detectaba ninguna mutación semántica del PSM ni del código.

## Decisión

Todas las reglas son generales: ninguna nombra una entidad, un atributo ni un valor de la ferretería. Se verificaron
contra los 161 PIM y los 152 proyectos de código guardados (regresiones, OE3 y OE4) antes de adoptarlas.

### Micro-QA del PIM (rechaza y devuelve al bucle de reparación)

| Regla | Defecto que detecta | Hallazgos en el histórico |
|---|---|---|
| `_detalle_de_su_documento` | Un alta recibe líneas que son el detalle de otro documento | Las 4 corridas de la ferretería |
| `_listados_con_filas` | Un listado de una entidad que nadie crea y cuyos atributos calcula el propio listado | 2 de la ferretería y 3 del caso complejo (mismo defecto latente) |
| `_tasas_del_modelo` | Un cálculo con una tasa fija cuando el modelo guarda esa misma tasa | 3 de la ferretería; ninguna en el caso con IVA único |
| `_calculos_respetan_las_invariantes` | Un cálculo incondicional que contradice una invariante condicionada | 1 de la verificación del 21-nov y 1 latente del caso medio (M4) |

Tras las verificaciones del 21-nov se ajustaron dos reglas existentes:

- `_entradas_opcionales`: una entrada con valor predeterminado debe cumplir sus precondiciones con ese valor (un
  descuento que vale 0 si no llega no puede exigir «2 o 3»).
- `_altas_completas`: una invariante cubre un atributo solo si lo asigna sin condición; y un `implies` que asigna
  justo el `valor_inicial` sin otra asignación revela que el otro caso se olvidó (el IVA de la factura). Marca también
  dos corridas oficiales anteriores de la ferretería.

### Valor predeterminado de una entrada opcional (determinista)

Una entrada opcional de un alta que llena un atributo con `valor_inicial` toma ese valor cuando no llega
(`schemas.layers.pim.valor_por_omision`, plantilla del esquema de entrada). Un descuento que no se envía vale 0. El
Micro-QA ya no exige que esas condiciones admitan `null`, porque la entrada nunca llega vacía.

### Micro-QA del PSM

`_conforme_a_su_derivacion`: el PSM se vuelve a derivar del PIM con sus propias marcas, sus patrones y sus RNF, y se
rechaza un tipo, una acción al borrar o un verbo HTTP distinto. Formaliza en el Micro-QA lo que el grafo ya garantiza
(`editar_psm` convierte toda edición en marcas). Se activa con `contexto_psm(..., derivacion=...)` en el grafo y en el
arnés de mutaciones; no en las pruebas de esquema, cuyos PSM están escritos a mano.

### Micro-QA del código

- `_sin_codigo_inalcanzable`: ninguna sentencia después de un `return` o un `raise` en el mismo bloque.
- `_escrituras_confirmadas`: un servicio que agrega, borra o modifica una fila leída de la sesión llama a
  `session.commit()`.

Ninguna de las dos marcó una sola función de las 10.902 generadas en el histórico.

- `_cuerpos_del_modelo_respetan_el_contrato` (solo los cuerpos que escribe el modelo): no cambia las mayúsculas de un
  valor de enumeración, no asigna a un atributo de enumeración un literal que ninguna entidad admite y devuelve las
  líneas que su ruta declara en la salida. En el histórico marcó 23 de 133 proyectos con cuerpos del modelo, todos
  defectos reales ('ENTRADA' frente a 'entrada', 'RUC' frente a 'ruc', ventas sin sus líneas).

### Revisión semántica del CIM (con modelo)

El CIM es lenguaje natural: una historia cuya necesidad no corresponde a los requisitos que cita, o una regla con el
tipo equivocado, es estructuralmente válida. Se probaron antes dos señales deterministas (coherencia léxica historia ↔
requisitos y tipo de regla según su redacción): detectaban casi todas las mutaciones pero rechazaban el 9 % de las
historias y el 13 % de las reglas correctas del histórico, así que se descartaron.

`services/verificacion_cim.py` compara el CIM con los requisitos aprobados usando el modelo de la capa CIM y solo marca
errores flagrantes. Se ejecuta en el nodo Micro-QA después de las reglas deterministas (`LayerSpec.verificar`) y su
rechazo entra al mismo bucle de reparación; sus tokens se suman al costo del CIM. En el último intento solo registra
el hallazgo, para que un falso positivo no agote la cota. Se desactiva con `VERIFICAR_CIM_SEMANTICA=false` (la suite lo
desactiva). Es el único punto del Micro-QA con un modelo y trabaja sobre lenguaje natural, como exige el principio del
proyecto. Su prompt vive en el código, no en Atlas.

Medición previa a activarlo (`diagnostico/cim_semantica/verificador.py`, 37 CIM históricos, `deepseek-flash`):

| | Resultado |
|---|---|
| Historias intercambiadas (CIM-S01) | 36/37 detectadas |
| Regla con el tipo cambiado (CIM-S02) | 32/37 detectadas |
| CIM correctos con alguna marca | 3/37, todas de tipo de regla y discutibles; ninguna historia correcta marcada |
| Costo de las 111 revisiones | 0,10 USD |

### Prompts (Atlas)

- REQUISITOS v6: registrar gastos y calcular ingresos, egresos y utilidad está dentro del alcance. El catálogo de
  exclusiones del esquema dice lo mismo.
- CIM v7: cada documento con artículos nombra su línea en el glosario; un ajuste que se aplica a veces es opcional.
- PIM v14: ajustes opcionales con valor 0, tasa por artículo y descuento antes del impuesto, cada documento con sus
  líneas, una sola existencia por artículo, un informe no es una entidad.

## Resultados

**Mutaciones** (`diagnostico/oe2/mutaciones_v5.json`, 21-nov): estructurales 49/49 por caso, sin falsos negativos;
semánticas 48/49 (CIM 9/10, PIM 14/14, PSM 15/15, código 10/10), frente a 22/58 antes. Ninguna referencia correcta fue
rechazada. La detección del CIM depende de un modelo y es de una sola corrida. `tienda_mascotas` queda fuera: su CIM
congelado usa el término `return`, que ADR-058 rechaza.

**Verificaciones e2e** (sin interfaz, `diagnostico/r4*/`), medidas con el instrumento oficial `evaluacion/oe4/medir.py`
(salida en `diagnostico/r4b/medicion/`):

| Caso | Criterios cumplidos | 5xx | Fallos |
|---|---|---|---|
| Ferretería | 19/21 (0,90) | 0 | CA-14 y CA-15: el plan espera el total sin IVA de un producto con IVA (error del plan; la aplicación responde bien) |
| Tienda rural | 21/22 (0,95) | 0 | CA-03: acepta un RUC de 12 dígitos (el PIM declaró el documento con longitud 10 a 13) |

### Correcciones del generador determinista (21-nov, noche)

Las verificaciones con la configuración de la interfaz (luna en REQUISITOS y ARQ) destaparon dos defectos que no eran
del modelo sino de la transformación:

- `cuerpos._lineas_desde_la_entrada`: en la hexagonal, un total de la cabecera calculado sobre sus líneas
  (`purchase_line.allInstances()->select(l | l.purchase = self)`) se compilaba como una lectura del repositorio
  dentro del constructor, antes de guardar las líneas, y quedaba en 0. Ahora se calcula con las líneas recibidas.
- `ocl_a_python._binaria`: la guarda de un enlace opcional (`customer_id = null or customer...is_active = true`)
  quedaba fuera de la disyunción, y toda venta sin cliente registrado se rechazaba. Ahora va dentro del lado que navega.

Además, `_altas_completas` exige que un alta **asigne** lo que usa en sus cálculos (el IVA de la proforma entraba en el
total sin calcularse) y calcule el total de una cabecera con líneas; y los cuerpos del modelo no fijan con un literal
lo que pone el sistema (`sale_number=0` anulaba la secuencia).

**Lote final** (`diagnostico/r4g/`, configuración de la interfaz, medido con `medir.py`): ferretería 0,95 y 1,00;
tienda rural 1,00; 0 respuestas 5xx. El único fallo (CA-16, número de venta repetido) originó la última regla.

## Lo que no se resolvió

- Un documento cuya longitud depende de su tipo (cédula de 10, RUC de 13) se sigue modelando como un rango.
- La medición del OE4 con la plataforma corregida está pendiente: las corridas oficiales se hacen desde la interfaz.
