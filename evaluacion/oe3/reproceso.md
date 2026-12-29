# OE3 (oe3-v3): reprocesamiento desde los registros

Generado por `diagnostico/oe3_reproceso.py`, sin llamadas a modelos. Analisis posterior a la corrida: no cambia la regla, los umbrales ni la seleccion oficial.

## Exactitud al primer intento

| Agente | Modelo | Correctos | Acc@1 | IC95 Wilson | IC95 casos | Validez final | USD/ensayo | p50 s | Consistencia |
|---|---|---|---|---|---|---|---|---|---|
| CIM | gpt-6-luna | 18/18 | 1,000 | 0,824–1,000 | 1,000–1,000 | 1,000 | 0,0025 | 36,6 | 0,509 (bajo umbral) |
| CIM | deepseek-flash | 17/18 | 0,944 | 0,742–0,990 | 0,833–1,000 | 1,000 | 0,0035 | 21,4 | 0,766 |
| CIM | deepseek-v4-pro | 17/18 | 0,944 | 0,742–0,990 | 0,833–1,000 | 1,000 | 0,0088 | 21,9 | 0,809 |
| CIM | gpt-6.1-sol | 18/18 | 1,000 | 0,824–1,000 | 1,000–1,000 | 1,000 | 0,0512 | 54,0 | 0,583 (bajo umbral) |
| PIM | gpt-6-luna | 2/18 | 0,111 | 0,031–0,328 | 0,000–0,222 | 0,833 | 0,0369 | 157,9 | 0,967 |
| PIM | deepseek-flash | 5/18 | 0,278 | 0,125–0,509 | 0,056–0,611 | 1,000 | 0,0870 | 66,7 | 1,000 |
| PIM | deepseek-v4-pro | 3/18 | 0,167 | 0,058–0,392 | 0,000–0,389 | 0,833 | 0,2675 | 154,5 | 0,944 |
| PIM | gpt-6.1-sol | 0/18 | 0,000 | 0,000–0,176 | 0,000–0,000 | 1,000 | 0,8519 | 250,2 | 1,000 |
| CODE | gpt-6-luna | 7/18 | 0,389 | 0,203–0,614 | 0,111–0,667 | 1,000 | 0,0020 | 24,5 | – |
| CODE | deepseek-flash | 16/18 | 0,889 | 0,672–0,969 | 0,667–1,000 | 1,000 | 0,0014 | 8,8 | – |
| CODE | deepseek-v4-pro | 13/18 | 0,722 | 0,491–0,875 | 0,389–1,000 | 1,000 | 0,0040 | 9,8 | – |
| CODE | gpt-6.1-sol | 16/18 | 0,889 | 0,672–0,969 | 0,667–1,000 | 1,000 | 0,0246 | 27,9 | – |

## Pruebas emparejadas

| Agente | Comparacion | Discordantes | McNemar p | Holm p | Casos a favor | Signo por caso p |
|---|---|---|---|---|---|---|
| CIM | gpt-6-luna vs deepseek-flash | 1 a 0 | 1,000 | 1,000 | 1 a 0 | 1,000 |
| CIM | gpt-6-luna vs deepseek-v4-pro | 1 a 0 | 1,000 | 1,000 | 1 a 0 | 1,000 |
| CIM | gpt-6-luna vs gpt-6.1-sol | 0 a 0 | 1,000 | 1,000 | 0 a 0 | 1,000 |
| CIM | deepseek-flash vs deepseek-v4-pro | 1 a 1 | 1,000 | 1,000 | 1 a 1 | 1,000 |
| CIM | deepseek-flash vs gpt-6.1-sol | 0 a 1 | 1,000 | 1,000 | 0 a 1 | 1,000 |
| CIM | deepseek-v4-pro vs gpt-6.1-sol | 0 a 1 | 1,000 | 1,000 | 0 a 1 | 1,000 |
| PIM | gpt-6-luna vs deepseek-flash | 0 a 3 | 0,250 | 1,000 | 0 a 2 | 0,500 |
| PIM | gpt-6-luna vs deepseek-v4-pro | 2 a 3 | 1,000 | 1,000 | 1 a 1 | 1,000 |
| PIM | gpt-6-luna vs gpt-6.1-sol | 2 a 0 | 0,500 | 1,000 | 2 a 0 | 0,500 |
| PIM | deepseek-flash vs deepseek-v4-pro | 3 a 1 | 0,625 | 1,000 | 2 a 1 | 1,000 |
| PIM | deepseek-flash vs gpt-6.1-sol | 5 a 0 | 0,062 | 0,375 | 3 a 0 | 0,250 |
| PIM | deepseek-v4-pro vs gpt-6.1-sol | 3 a 0 | 0,250 | 1,000 | 2 a 0 | 0,500 |
| CODE | gpt-6-luna vs deepseek-flash | 1 a 10 | 0,012 | 0,059 | 1 a 4 | 0,375 |
| CODE | gpt-6-luna vs deepseek-v4-pro | 0 a 6 | 0,031 | 0,125 | 0 a 3 | 0,250 |
| CODE | gpt-6-luna vs gpt-6.1-sol | 0 a 9 | 0,004 | 0,023 | 0 a 5 | 0,062 |
| CODE | deepseek-flash vs deepseek-v4-pro | 5 a 2 | 0,453 | 0,906 | 2 a 1 | 1,000 |
| CODE | deepseek-flash vs gpt-6.1-sol | 2 a 2 | 1,000 | 1,000 | 1 a 1 | 1,000 |
| CODE | deepseek-v4-pro vs gpt-6.1-sol | 0 a 3 | 0,250 | 0,750 | 0 a 2 | 0,500 |

Frente de Pareto (Acc@1 frente a costo): CIM: gpt-6-luna; PIM: gpt-6-luna, deepseek-flash; CODE: deepseek-flash

## Sensibilidad al presupuesto por ejecucion, con la consistencia del OE3 como restriccion

| Desde (USD por ejecucion) | CIM | PIM | CODE | Costo | Acc@1 CIM / PIM / CODE |
|---|---|---|---|---|---|
| 0,0418 | deepseek-flash | gpt-6-luna | deepseek-flash | 0,0418 | 0,944 / 0,111 / 0,889 |
| 0,0919 | deepseek-flash | deepseek-flash | deepseek-flash | 0,0919 | 0,944 / 0,278 / 0,889 |

## Sensibilidad al presupuesto por ejecucion, sin restriccion de consistencia

| Desde (USD por ejecucion) | CIM | PIM | CODE | Costo | Acc@1 CIM / PIM / CODE |
|---|---|---|---|---|---|
| 0,0408 | gpt-6-luna | gpt-6-luna | deepseek-flash | 0,0408 | 1,000 / 0,111 / 0,889 |
| 0,0909 | gpt-6-luna | deepseek-flash | deepseek-flash | 0,0909 | 1,000 / 0,278 / 0,889 |

## Juez: cobertura del CIM por tipo de requisito

| Modelo | F1 oficial | F1 solo RF | Cobertura RF | Cobertura RNF |
|---|---|---|---|---|
| ancla | 0,916 | 0,991 | 0,993 | 0,525 |
| deepseek-flash | 0,919 | 1,000 | 1,000 | 0,497 |
| deepseek-v4-pro | 0,894 | 0,998 | 0,998 | 0,378 |
| gpt-6-luna | 0,898 | 0,998 | 0,996 | 0,395 |
| gpt-6.1-sol | 0,944 | 0,999 | 0,998 | 0,646 |

Veredictos de cobertura por tipo: CIM/RF {'cubierto': 918, 'parcial': 5}; CIM/RNF {'ausente': 133, 'cubierto': 121, 'parcial': 136}; PIM/HU {'parcial': 204, 'cubierto': 605, 'ausente': 23}; PIM/RN {'cubierto': 861, 'parcial': 235, 'ausente': 59}

PIM, no cubiertos cuya justificacion menciona el acceso (heuristica): 197 de 521.

## Anclas del PIM sin operaciones derivadas

| Caso | Derivadas | Marcadas por el juez | F1 oficial | F1 sin derivadas |
|---|---|---|---|---|
| facturacion_tienda | 1 | OP-18 | 0,845 | 0,856 |
| farmacia | 7 | OP-29, OP-30 | 0,827 | 0,839 |
| inventario_proveedores | 6 | OP-29, OP-32, OP-33 | 0,858 | 0,879 |
| kardex_llantas | 8 | OP-32, OP-33, OP-35, OP-36 | 0,849 | 0,871 |
| simple_tienda_barrio | 7 | – | 0,986 | 0,986 |
| tienda_mascotas | 2 | – | 0,904 | 0,904 |

## Acuerdo autor-juez desagregado (muestra oe3-v3)

Clase positiva: defecto: parcial, ausente, inventado o contradice. El autor se toma como referencia provisional, no como verdad: un solo evaluador, sin justificacion escrita y con una hoja que no mostraba la rubrica del juez.

| Conjunto | n | Kappa ponderada | VP | FP | FN | VN | Precision | Recall | F1 | Kappa binaria | AC1 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| total | 170 | 0,354 | 14 | 11 | 15 | 130 | 0,560 | 0,483 | 0,518 | 0,428 | 0,791 |
| CIM/cobertura | 45 | 0,769 | 10 | 3 | 2 | 30 | 0,769 | 0,833 | 0,800 | 0,723 | 0,814 |
| CIM/fidelidad | 40 | 0,000 | 0 | 0 | 2 | 38 | – | 0,000 | – | 0,000 | 0,947 |
| PIM/cobertura | 45 | 0,050 | 3 | 6 | 6 | 30 | 0,333 | 0,333 | 0,333 | 0,167 | 0,608 |
| PIM/fidelidad | 40 | 0,136 | 1 | 2 | 5 | 32 | 0,333 | 0,167 | 0,222 | 0,136 | 0,781 |

### Discrepancias

| Artefacto | Agente | Modelo | Elemento | Autor | Juez | Segundo juez | Justificacion del juez |
|---|---|---|---|---|---|---|---|
| A02 | PIM | deepseek-flash | OP-08 | contradice | trazado | trazado | Da de baja un producto. |
| A03 | CIM | ancla | RNF-02 | cubierto | parcial | cubierto | La parte de no dejar movimientos a medias está cubierta por RN-09 y HU-05, pero no se expresa que no se pierdan movimientos ni existencias registradas. |
| A04 | PIM | gpt-6-luna | HU-01 | cubierto | ausente | ausente | No hay operación de ingreso (login) ni atributo de clave en user. No se modela el rechazo de una clave incorrecta ni la presentación de funciones según el rol. |
| A04 | PIM | gpt-6-luna | HU-05 | parcial | cubierto | parcial | Hay CRUD de clientes con unicidad de cédula/RUC y teléfono y dirección opcionales. La baja (OP-17) está apenas especificada. |
| A04 | PIM | gpt-6-luna | RN-05 | cubierto | ausente | ausente | Ninguna precondición de OP-02, OP-04 ni OP-05 restringe estas operaciones al rol dueño. |
| A04 | PIM | gpt-6-luna | RN-07 | cubierto | parcial | parcial | La baja pone is_active=false, pero no existe operación de ingreso que lo verifique. |
| A05 | CIM | gpt-6.1-sol | RF-10 | parcial | cubierto | cubierto | Cubre los ajustes del dueño con motivo obligatorio, sin dejar negativos y sin editar ni borrar movimientos. |
| A05 | CIM | gpt-6.1-sol | RNF-03 | parcial | cubierto | cubierto | Los movimientos no se editan ni borran y las operaciones se registran completas o no se registran. |
| A05 | CIM | gpt-6.1-sol | RN-01 | inventado | trazado | trazado | Recoge el criterio de código único de RF-01. |
| A06 | CIM | deepseek-v4-pro | RNF-03 | cubierto | parcial | parcial | RN-05 garantiza que el stock solo cambia mediante movimientos. No se menciona que no se pierdan movimientos ni que se eviten operaciones a medias. |
| A06 | CIM | deepseek-v4-pro | RNF-05 | parcial | ausente | ausente | El CIM no menciona que sea una aplicación web ni el funcionamiento en navegadores. |
| A07 | PIM | deepseek-v4-pro | HU-02 | cubierto | parcial | parcial | Cubre el alta, el listado, la modificación y la baja de productos. Sin embargo, OP-05 no recibe la existencia inicial indicada y la fija en 0, en contra del criterio de aceptación. |
| A07 | PIM | deepseek-v4-pro | HU-05 | parcial | cubierto | cubierto | La precondición cantidad <= stock rechaza las salidas mayores y admite la igual, que deja la existencia en 0. La invariante stock >= 0 la refuerza. |
| A07 | PIM | deepseek-v4-pro | OP-05 | inventado | contradice | contradice | La postcondición fija stock = 0 y no admite la existencia inicial indicada que exige el criterio de aceptación de HU-02. |
| A07 | PIM | deepseek-v4-pro | OP-07 | inventado | trazado | trazado | Modificación de los datos del producto respetando la unicidad del código y la categoría obligatoria. |
| A07 | PIM | deepseek-v4-pro | movement | inventado | trazado | trazado | Recoge tipo, cantidad y fecha del movimiento. |
| A08 | PIM | gpt-6.1-sol | HU-08 | parcial | cubierto | cubierto | Preparación con total previo, rechazo sin líneas y descuento de existencias al confirmar. |
| A08 | PIM | gpt-6.1-sol | RN-17 | ausente | cubierto | cubierto | La confirmación genera la factura con datos del negocio y total; detalle desde la venta; imprimible por OP-25. |
| A08 | PIM | gpt-6.1-sol | RN-21 | parcial | cubierto | cubierto | Suma de total_amount y size() de las mismas ventas del período. |
| A08 | PIM | gpt-6.1-sol | customer | inventado | trazado | trazado | Cliente con datos obligatorios y opcionales. |
| A09 | CIM | deepseek-flash | RNF-01 | cubierto | parcial | cubierto | Las restricciones por rol están recogidas. No se menciona que cada persona entre con su propio usuario. |
| A09 | CIM | deepseek-flash | RNF-02 | ausente | parcial | parcial | Los criterios informan el motivo de cada rechazo. La facilidad de uso para personal sin formación técnica no se menciona. |
| A09 | CIM | deepseek-flash | RNF-03 | parcial | ausente | ausente | Ninguna HU ni RN menciona que no se pierdan ventas o facturas ni que una venta no quede a medias ante una interrupción. |
| A09 | CIM | deepseek-flash | HU-08 | inventado | trazado | trazado | Reproduce la factura con datos del cliente o a nombre de consumidor final. |
| A10 | PIM | ancla | HU-04 | cubierto | parcial | parcial | Se pueden crear y listar usuarios con su rol, pero no se modelan las credenciales. Tampoco hay precondición que rechace a un vendedor que intente crear usuarios o registrar ajustes. |
| A10 | PIM | ancla | RN-08 | parcial | cubierto | cubierto | Cada movimiento fija balance_quantity igual a la existencia y balance_value = existencia * promedio vigente. |
| A10 | PIM | ancla | RN-14 | cubierto | parcial | parcial | Hay conteo y suma por periodo y el inventario está valorado, pero los reportes de ventas y compras no devuelven el detalle y el filtro por mes está mal formalizado. |
| A10 | PIM | ancla | OP-28 | trazado | contradice | contradice | Calcula un promedio simple de costos unitarios en lugar del ponderado. Además fija purchase_price a ese promedio y no al costo de la última compra. |
| A10 | PIM | ancla | OP-35 | trazado | inventado | inventado | El CIM solo pide crear y consultar usuarios, no modificarlos. |
| A10 | PIM | ancla | supplier | inventado | trazado | trazado | Corresponde al Proveedor del glosario. |

## Fuentes

- `mda_pipeline/benchmarks/resultados/oe3-v3-generar-cim-pim.log` 3f1d7346eb1fbdf6801e62ffa5abd01daf79e7afce5faa3be3e7f87ed2865771
- `mda_pipeline/benchmarks/resultados/oe3-v3-generar-code.log` c2e73acd3d1980f9f5eb5fccbc12f4a8354fbb1e14e9300a408181230af48ee5
- `mda_pipeline/benchmarks/resultados/oe3-v3-medir-code.log` 8bbd1ab75d4a3116fb3024b902e157defbe9fbb13b11779411361f0564f82e0d
- `mda_pipeline/benchmarks/resultados/oe3-v3.json` a7ef6249e822118f2c05188f1e87ac4592122d261b82283db4e48e1ffa7729ec
- `mda_pipeline/benchmarks/resultados/juicios/oe3-v3--principal.json` 9e0f699fd9f1156358a10b7ecc4825ee39a560d2425c1951c0c0de8d18237786
- `mda_pipeline/benchmarks/resultados/juicios/oe3-v3--secundario.json` 665adefbdbc7db2897b5f352d24315693079c51e19e9ec43b4fd5aaee6d9c68c
- `mda_pipeline/benchmarks/resultados/juicios/muestra-oe3-v3.json` bcc3f1d4f042d6e96dc51b640712324be218ac0b60044d041159c59477ea35dc
- `mda_pipeline/benchmarks/resultados/juicios/etiquetas-oe3-v3.json` 151012a1b9b8bcd1b3789ca8471b012f3f2f1b3ce640d0d09f2c8ba347e6df09
