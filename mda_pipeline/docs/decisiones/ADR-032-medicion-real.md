# ADR-032 — Medición real de la Macro-QA: rechazos trazables, atribución por cuerpo y tasa real

**Estado:** Aceptado (implementado el 10 de octubre de 2026, fase C1)
**Fecha:** 10 de octubre de 2026
**Origen:** diagnóstico del 10‑oct, fallas F02, F06, F13 y F15; causa raíz n.º 2
(«la medición sobrestima la calidad»). Plan de corrección, fase C1.
**Sustituye en parte a:** la definición de `rechazo_regla` y de `tasa_conformidad_ajustada`
de R2-F1, y la atribución por ubicación del ADR-012.

---

## Contexto

R2-F1 separó los rechazos «por regla de negocio» de los fallos y creó la tasa ajustada, que
los descontaba junto con las sondas sin dependencia. El diagnóstico del 10-oct mostró que
esa medición convertía defectos en aciertos:

- El servicio generado responde `422 {"tipo": "regla_negocio"}` a **cualquier**
  `ValueError` de un cuerpo. `El producto None no existe` (la FK de la línea que no llega)
  contaba como regla bien aplicada.
- La ajustada descontaba además las sondas sin dependencia, aunque su causa fuera un
  defecto de la productora. En el nivel medio daba **1,00 con 5 de 24 rutas conformes**.
- Un 5xx se atribuía por **ubicación**: un cuerpo del modelo que devuelve un diccionario
  incompleto hace fallar el router de plantilla, y el fallo se imputaba a la plantilla
  (`errores_5xx_del_modelo = 0` en 8/8 informes).
- Si el alta de una entidad fallaba pero la siembra había dejado una fila, las sondas
  dependientes se enviaban sobre la fila sembrada y su rechazo contaba como regla.
- Los reintentos del agente de aceptación no subían los intentos de la capa DOCKER.

Esas cifras no se pueden defender ante un tribunal: OE3 y OE4 se medirían con ellas.

## Decisión

1. **La métrica principal es la tasa real**: conformes sobre todas las rutas
   (`Metricas.tasa_real`). La ajustada queda como secundaria y solo descuenta los rechazos
   de regla **verificados**.
2. **Un 422 es una regla verificada solo si se traza al PIM** (`services/trazabilidad.py`):
   - cita o repite una **invariante** (`RN-xx` del CHECK o su texto);
   - repite el texto de una **precondición** de la operación sondeada (el mensaje de los
     cuerpos derivados);
   - viola el **identificador natural** (UNIQUE derivado del PIM);
   - es la **existencia** de la fila sobre la que opera (`No existe <entidad> con identificador`).

   Todo lo demás es `rechazo_no_trazable`, un defecto. Es conservador: un cuerpo del modelo
   que aplica bien una regla con otras palabras cuenta como defecto.
3. **El informe reporta**: total, conformes, rechazos de regla verificados, defectos 4xx
   (sin traza + contrato + otros 4xx), 5xx y sin dependencia.
4. **Cada 5xx se atribuye por el cuerpo** (`atribuir_por_cuerpo`): si el marco más profundo
   es el archivo del cuerpo de una operación, al que lo escribió (modelo o derivación); si
   es la salida fuera de contrato (`ValidationError`) en el router, al cuerpo de la
   operación sondeada; si no, a la plantilla. Atribuciones: `modelo`, `derivado`,
   `plantilla`, `indeterminada`.
5. **Las dependientes de un alta fallida no se envían** (`sin_dependencia`, «su alta
   falló»), aunque la siembra haya dejado otra fila. El defecto lo cuenta la productora.
6. **Los intentos del plan de aceptación cuentan en `attempts["DOCKER"]`**
   (`ResumenAceptacion.intentos`).
7. Los informes guardados se pueden **recalcular sin regenerar código**
   (`reclasificar_sondas`, `diagnostico/recalcular.py`): es la línea base de la regresión.

## Alternativas consideradas

| Alternativa | Por qué no |
|---|---|
| Mantener la ajustada como principal y endurecerla | Cualquier descuento sobre el denominador vuelve a abrir la puerta a esconder defectos; la tasa real no tiene parámetros que discutir |
| Pedir al servicio generado que marque sus reglas (`raise ReglaViolada("RN-03")`) | Exige cambiar el prompt del CODE y las plantillas y no sirve para recalcular los informes del diagnóstico. Queda como mejora (pregunta 5 del plan) |
| Comparar el mensaje del cuerpo con el PIM por similitud semántica (LLM) | Introduce un juez no determinista en la métrica principal |
| Seguir enviando las dependientes y clasificarlas después | Mediría la fila sembrada, no el sistema; y su resultado se confundía con una regla |

## Consecuencias

- Las cifras anteriores a C1 no son comparables con las posteriores sin recalcular. La
  línea base recalculada está en diagnostico/regresion.md:
  ajustada media del nivel medio de 0,93 a 0,27, con tasa real de 0,24.
- **Sobreconteo conocido**: un permiso modelado como precondición («Solo el bodeguero…»)
  se traza y cuenta como verificado, aunque es el defecto F05. Lo elimina C5.
- Los informes guardados en Atlas antes de C1 siguen validando: un `rechazo_regla` sin
  traza se acepta como histórico.
- La UI muestra la tasa real como cifra principal y el origen de los 5xx.

## Relación con los objetivos de la tesis

- **OE2** (self-healing): los intentos de la capa DOCKER incluyen las reparaciones del plan.
- **OE3** y **OE4**: la métrica de comparación es la tasa real, con un desglose que separa lo
  que es defecto del modelo, de la derivación o de la plantilla.
