# ADR-013 — API de ejecución desacoplada, con Atlas como fuente del stream

**Estado:** Aceptado
**Fecha:** 22 de septiembre de 2026
**Fase:** 7

---

## Contexto

Hasta la Fase 6 el pipeline solo podía ejecutarse por script. La Fase 7 lo expone por
HTTP para que una interfaz muestre en tiempo real en qué capa y en qué bucle está
trabajando, tal como prevé el diseño del sistema (FastAPI con Server-Sent Events).

Tres propiedades del pipeline condicionan el diseño:

- **Es largo y bloqueante.** Una ejecución completa tarda unos dos minutos: cuatro
  capas con llamadas al proveedor y una Macro-QA con subprocesos de Docker.
- **Ya persiste su bitácora en vivo.** Desde la Fase 3 cada nodo escribe su evento en
  Atlas en cuanto ocurre (`_registrar_evento`), precisamente para que un stream
  pudiera leerlo mientras el grafo corre.
- **Es costoso.** Cada ejecución consume cuota de tasa del proveedor y, con la
  Macro-QA, construye una imagen y levanta PostgreSQL.

## Decisión

**Primero: lanzar y transmitir son operaciones separadas.** `POST /runs` registra la
ejecución en Atlas, la arranca en segundo plano y responde 202 con el `run_id` sin
esperar el resultado. `GET /runs/{run_id}/events` es el stream. Como la ejecución
queda registrada antes de responder, el cliente que abre el stream inmediatamente
después nunca recibe un 404 por una carrera.

**Segundo: el stream lee de Atlas, no de una cola en memoria.** El endpoint sondea la
colección `events` (0,5 s por defecto) y emite cada evento con su `_id` como
identificador SSE. El navegador reenvía ese `id` en `Last-Event-ID` al reconectarse y
el stream continúa desde ahí. Se ordena por `_id` y no por `timestamp`: el ObjectId
crece con cada inserción y cada ejecución tiene un único escritor, así que el orden es
exacto incluso entre eventos del mismo milisegundo.

**Tercero: el stream termina de forma explícita.** Se cierra tras un evento terminal
(`ejecucion_completada`, `ejecucion_fallida` o `ejecucion_cancelada`), o cuando el
estado de la ejecución es terminal y no quedan eventos. Antes de cerrar por estado se
hace una última lectura, porque el evento terminal se escribe antes que el estado.
Una reconexión con `Last-Event-ID` a una ejecución terminada y sin eventos nuevos
recibe **204**, que es la única señal estándar que detiene la reconexión automática
de `EventSource`.

**Cuarto: las ejecuciones corren en hilos, con una cota que rechaza en vez de
encolar.** Un `ThreadPoolExecutor` con `max_concurrent_runs` hilos (uno por defecto).
Superar la cota responde 429: el cliente sabe que su ejecución no empezó, en lugar de
esperar sin saberlo en una cola invisible. Toda excepción no prevista del hilo se
registra como `ejecucion_fallida` con estado `FAILED`, de modo que ningún stream queda
esperando un cierre que nunca llegaría. Es el único camino que produce `FAILED`.

**Quinto: la cancelación es cooperativa y vive en `run_pipeline`.** `run_pipeline`
pasa de `invoke` a `stream(stream_mode="values")` —el resultado final es el mismo— y
consulta `debe_detenerse` entre nodos. Si procede, cierra la ejecución como
`CANCELLED` con un evento `ejecucion_cancelada`. Nunca interrumpe un nodo a mitad: la
Macro-QA siempre llega a su limpieza. La API la expone como `POST /runs/{id}/cancel` y
no como `DELETE`, porque la ejecución no se borra —su bitácora es inmutable—, se
detiene. Al apagar el servidor se cancelan todas las ejecuciones y se espera a que
terminen su nodo en curso.

**Sexto: el inicio de un intento se emite antes de invocar al modelo.** Es un cambio
del contrato de eventos de la Fase 3, descubierto al medir el stream real. El evento
`capa_iniciada` (o `intento_reparacion`) se creaba *después* de la llamada al
proveedor porque llevaba sus tokens, de modo que el stream pasaba de 15 a 25 s en
silencio mientras cada capa trabajaba, y la interfaz no podía mostrar qué capa estaba
generando. Ahora el inicio se emite al empezar, sin detalle, y un evento nuevo,
`generacion_terminada`, lleva tokens, segundos y error de transporte. El orden de la
bitácora de un intento queda así: inicio → generación terminada → aprobación o rechazo.
Las métricas agregadas (`token_usage`, `timings`) no cambian.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Un solo endpoint que lanza y transmite** | Más simple, pero una conexión caída pierde el seguimiento mientras la ejecución sigue corriendo, y no sirve para ejecuciones pasadas ni lanzadas por script. |
| **Cola en memoria por ejecución** | Latencia casi nula y sin dependencia de Atlas, pero solo ve las ejecuciones de este mismo proceso, se pierde al reiniciar y duplica una bitácora que ya existe. |
| **Change streams de MongoDB** | Push nativo, sin sondeo. Añade una dependencia operativa (conjunto de réplicas, permisos) y es difícil de probar sin red. Con capas que tardan decenas de segundos, un sondeo de 0,5 s es imperceptible. Queda como mejora si la latencia llegara a importar. |
| **Proceso aparte por ejecución** | Aislamiento completo y cancelación inmediata. En Windows exige `spawn` y serializar la configuración; es desproporcionado para un prototipo de un usuario. |
| **Encolar al superar la cota** | Oculta al cliente que su ejecución no empezó y convierte una cota de protección en una espera indefinida. |
| **Llevar los tokens del intento al evento del Micro-QA** | Evitaría un tipo de evento nuevo, pero mezcla en un mismo evento lo que mide la generación y lo que mide la validación. |

## Consecuencias

**Favorables.**
- Un mismo endpoint sirve para ejecuciones en curso, pasadas, lanzadas por script o
  sobrevivientes a un reinicio del servidor.
- La interfaz ve cada capa trabajando mientras trabaja, cada reparación y cada etapa
  de la Macro-QA.
- `run_pipeline` sigue siendo el único camino de ejecución: scripts, pruebas y API lo
  comparten, incluida la cancelación.
- Se emite por fin `ejecucion_iniciada`, declarado desde la Fase 1.

**Adversas y su mitigación.**
- *El stream exige persistir.* Una ejecución con `run_id` vacío no escribe en Atlas y
  no puede transmitirse. Se asume: es el interruptor de «sin efectos externos» de la
  suite. Por coherencia, la API rechaza con 503 si no puede registrar en Atlas.
- *La latencia depende del viaje a Atlas.* Medida entre 0,3 y 3 s desde la escritura
  hasta la recepción, dominada por el viaje al clúster y no por el intervalo de sondeo.
- *La cancelación puede tardar un nodo completo* y pagar su costo. En la verificación
  real se pidió justo después de aprobarse el PIM, y el PSM llegó a generarse (unos
  25 s y más de 20 000 tokens) antes de detenerse. Comprobar también antes de cada nodo
  exigiría un gancho dentro de los nodos; se documenta como limitación.
- *El contrato de eventos cambió.* Los análisis que lean `detail.tokens` del evento de
  inicio deben leerlo de `generacion_terminada`. Las ejecuciones ya persistidas
  conservan el formato anterior.

## Relación con los objetivos de la tesis

- **Objetivo 2** (self-healing): el bucle deja de observarse solo *a posteriori*; la
  interfaz muestra cada rechazo del Micro-QA y cada reparación en el momento en que
  ocurren.
- **Objetivos 3 y 4**: la API es un punto de entrada uniforme para lanzar las
  ejecuciones de evaluación, y la bitácora que transmite es la misma que alimenta sus
  métricas.
