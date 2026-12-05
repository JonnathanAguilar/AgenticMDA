# Respuestas del dueño a las dudas del pipeline

Caso: ferreteria. Las preguntas las formuló el agente REQUISITOS durante cada corrida oficial;
el autor se las transmitió tal cual al dueño y escribió su respuesta. El dueño no vio la hoja de
aceptación.

## run-20261115-025241-640c40 (corrida 1, 14‑nov‑2026)

| Duda | Pregunta del agente | Respuesta del dueño |
|---|---|---|
| PA-01 | Cuando un producto se vende en presentaciones distintas, ¿cómo quiere manejar las cantidades y las existencias? | Registrar las existencias por separado para cada presentación |
| PA-02 | ¿Cómo quiere que el sistema registre los productos prestados por su amigo y su reposición posterior? | Registrar el préstamo como una entrada de productos y la reposición como una salida |
| PA-03 | ¿Qué debe ocurrir si el cliente vuelve después de la fecha de validez de una proforma? | Se puede usar, con los precios vigentes de ese día |
| PA-04 | Cuando cambia el precio de compra de un producto, ¿cómo decide el nuevo precio de venta? | Lo ingreso yo |

## run-20261115-033308-b0a7f6 (corrida 2, 14‑nov‑2026)

| Duda | Pregunta del agente | Respuesta del dueño |
|---|---|---|
| PA-01 | Si no tienes suficiente producto y tu amigo no puede prestarte todo lo que falta, ¿qué debe hacer el sistema con la venta? | Permitir vender solo lo disponible |
| PA-02 | ¿Un producto se venderá siempre en una sola unidad, o necesitas vender el mismo producto en unidades distintas, como litros y galones o metros y rollos? | Una sola unidad por producto |
| PA-03 | ¿La proforma debe guardar también la identificación, el teléfono y la dirección del cliente, o solo su nombre? | Nombre, identificación, teléfono y dirección |
| PA-04 | Cuando vence la fecha de validez de una proforma, ¿se debe impedir usarla para hacer una venta o solo indicar que está vencida? | Puede usarla |
| PA-05 | Para el total mensual de ingresos por ventas, ¿quieres incluir el IVA y el descuento, o mostrar el valor de las ventas antes del IVA? | Total cobrado, incluido el IVA y aplicado el descuento |

## run-20261115-041242-8ac078 (corrida 3, 15‑nov‑2026)

| Duda | Pregunta del agente | Respuesta del dueño |
|---|---|---|
| PA-01 | ¿Quieren que cada uno tenga su propio acceso al sistema o prefieren compartir un mismo acceso? | Un acceso para cada persona |
| PA-02 | Cuando un producto se vende en distintas modalidades, como litros o galones, ¿cómo quiere registrar y descontar esas cantidades del inventario? | Mantener una existencia separada para cada modalidad |
| PA-03 | ¿Qué datos quiere guardar cuando recibe productos prestados y cuando los repone a su amigo? | Producto, cantidad y amigo |
| PA-04 | Cuando cambia el precio de compra, ¿cómo decide el nuevo precio de venta? | Lo ingreso manualmente cada vez |
| PA-05 | ¿Qué quiere que ocurra si un cliente vuelve después de la fecha de validez de una proforma? | Se puede usar con los precios vigentes |
| PA-06 | Además de la fecha, la descripción y el importe, ¿qué otros datos necesita registrar de los gastos del local? | Servicios básicos como luz o agua, arriendo del local |

Nota: en esta corrida el autor preguntó en el chat de CODE «¿Desde qué archivo arranca la app?»; fue una consulta y CODE se aprobó sin cambios.

## run-20261115-153540-0febf8 (repetición de la corrida 1, 15‑nov‑2026)

Reemplaza a `run-20261115-025241-640c40`, que no arrancó por un defecto de plantilla (falta importar `date` en un router con una fecha como parámetro de ruta). Decisión del autor, declarada en el Cap. 7; la medición de 640c40 se conserva. Misma plataforma congelada (`plataforma-oe4-final-r2`).

| Duda | Pregunta del agente | Respuesta del dueño |
|---|---|---|
| PA-01 | Cuando pide productos prestados para completar una venta, ¿quiere que el sistema registre por separado el préstamo y la reposición, o solo que actualice las cantidades disponibles? | Registrar el préstamo y la reposición por separado |
| PA-02 | ¿Qué tipo de identificación registra para los clientes, por ejemplo cédula o RUC? | Cédula o RUC |
| PA-03 | Cuando cambia el precio de compra, ¿cómo decide el nuevo precio de venta del producto? | Lo ingreso manualmente |
| PA-04 | Además de los datos que indicó, ¿qué otros datos debe guardar la factura dentro del sistema? | Solo los datos previamente indicados |
| PA-05 | ¿Qué información desea registrar de cada gasto del local, además de la fecha y el valor? | Y la descripción |
| PA-06 | ¿Qué debe pasar si un cliente vuelve después de la fecha de validez de una proforma? | Permitir la venta con los precios vigentes |
| PA-07 | ¿Cada producto se venderá siempre en una sola unidad configurada, o algunos podrán venderse en más de una unidad, como litros o galones? | Una sola unidad por producto |

Nota: la Macro‑QA del pipeline marcó como incumplido el criterio 1 de HU‑04 (IVA esperado 4,00, obtenido 3,92). La aplicación calcula el IVA sobre la base después del descuento, que es lo correcto; el error es del plan de aceptación del pipeline. Verificado a mano por el autor con una factura de 4 líneas (IVA 8,82 sobre una base de 79,38).

## run-20261124-044417-07c384 (corrida oficial 1 tras R4, 23‑nov‑2026)

Conducida por el agente a través de la API de la interfaz, con el protocolo. Las respuestas son las ya registradas del dueño para la misma pregunta; las dos preguntas sin respuesta registrada llevan la respuesta fija del protocolo, porque no se pudo consultar al dueño.

| Duda | Pregunta del agente | Respuesta |
|---|---|---|
| PA-01 | Si no tiene suficiente mercadería y tampoco consigue prestada la cantidad que falta, ¿qué debe pasar con la venta? | Permitir vender solo lo disponible (b0a7f6) |
| PA-02 | ¿Cada producto debe manejarse con una sola unidad de medida, o necesita poder venderse y comprarse en más de una unidad? | Una sola unidad por producto (b0a7f6, 0febf8) |
| PA-03 | ¿Puede reponer los productos prestados en varias entregas o siempre repone toda la cantidad de una vez? | El dueño no lo indicó; usa la opción más sencilla. |
| PA-04 | Cuando cambia el precio de compra, ¿cómo decide el nuevo precio de venta? | Lo ingreso manualmente (0febf8) |
| PA-05 | ¿Qué debe ocurrir cuando vence la fecha de validez de una proforma? | Permitir la venta con los precios vigentes (0febf8) |
| PA-06 | Además de la fecha, la descripción y el valor, ¿qué otros datos necesita registrar de cada gasto del local? | Servicios básicos como luz o agua, arriendo del local (8ac078) |
| PA-07 | ¿Las proformas también deben guardar la identificación, el teléfono y la dirección del cliente? | Nombre, identificación, teléfono y dirección (b0a7f6) |
| PA-08 | ¿Cuántas personas espera que puedan utilizar el sistema al mismo tiempo? | El dueño no lo indicó; usa la opción más sencilla. |

## run-20261124-045610-353320 (corrida oficial 2 tras R4, 23‑nov‑2026)

Conducida por el agente con el protocolo; respuestas registradas del dueño y la fija en las que no tienen registro.

| Duda | Pregunta del agente | Respuesta |
|---|---|---|
| PA-01 | Cuando falta mercadería para completar una venta, ¿cómo quiere que el sistema permita registrar el préstamo y completar la venta? | Registrar el préstamo y la reposición por separado (0febf8, la más cercana) |
| PA-02 | En una nota de venta, ¿el sistema debe quitar el IVA de todos los productos o aplicar el porcentaje de IVA que tiene cada producto? | El dueño no lo indicó; usa la opción más sencilla. |
| PA-03 | Cuando un producto puede venderse en unidades distintas, ¿el sistema debe convertir automáticamente las cantidades? | Una sola unidad por producto (b0a7f6, 0febf8) |
| PA-04 | ¿Qué debe ocurrir si el cliente vuelve después de la fecha de validez de una proforma? | Permitir la venta con los precios vigentes (0febf8) |
| PA-05 | ¿Cuántas de las cuatro personas podrían necesitar usar el sistema al mismo tiempo? | El dueño no lo indicó; usa la opción más sencilla. |

## run-20261124-050810-f7b065 (corrida oficial 3 tras R4, 24‑nov‑2026)

Conducida por el agente con el protocolo; respuestas ya registradas del dueño.

| Duda | Pregunta del agente | Respuesta del dueño |
|---|---|---|
| PA-01 | ¿Qué tipo de identificación registra para sus clientes: cédula, RUC u otra? | Cédula o RUC (0febf8) |
| PA-02 | Cuando cambia el precio de compra, ¿cómo decide el nuevo precio de venta? | Lo ingreso manualmente (0febf8) |
| PA-03 | Además de la fecha, la descripción y el importe, ¿qué otros datos quiere registrar de cada gasto del local? | Servicios básicos como luz o agua, arriendo del local (8ac078) |
