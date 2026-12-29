# ADR-044 — Medición honesta: instrumento fijo, casos atados por hash y consistencia entre corridas

**Estado:** Aceptado (implementado del 16 al 17 de octubre de 2026, fase M5)
**Fecha:** 17 de octubre de 2026
**Origen:** plan de mejora M0–M6 del 14‑oct. Cierra la salvedad de M4 (rechazos de regla por datos de sonda) y
complementa [ADR-042](ADR-042-reparacion-en-ejecucion.md). La frontera de alcance, que se agregó en la misma fase, está
en [ADR-045](ADR-045-frontera-de-alcance.md).

---

## Contexto

Hasta M4, tres cosas hacían que dos corridas no fueran comparables, ni una corrida comparable con la generación directa
del OE4:

1. **El instrumento cambiaba con cada corrida.** Los criterios de aceptación salían de las historias del CIM que
   escribía el LLM: el denominador variaba (18/26, 5/28 y 21/25 en el medio de M4).
2. **La tasa real no veía lo semántico.** Una ruta que respondía 201 con totales en cero contaba como conforme.
3. **Las sondas fallaban por sus propios datos.** Una sonda que resta existencia sin haber repuesto antes provocaba un
   rechazo de regla correcto, y la ruta contaba como no conforme (la salvedad de M4).

Además, los casos estaban repartidos en dos carpetas, con textos viejos y sin ningún vínculo con lo que se medía.

## Decisión

1. **Sondas que respetan la existencia** (`qa_agent.efectos_de_existencia`). Las postcondiciones OCL dicen qué
   operaciones consumen existencia (`x@pre - cantidad`) y cuáles reponen. Las que consumen usan cantidad 1 y van al
   final, después de reponer 100. El umbral con que se compara la existencia nace por encima de lo repuesto.
2. **Tasa semántica** (`Metricas.tasa_semantica`): las rutas conformes que además cumplen sus postcondiciones según el
   oráculo, sobre todas las rutas. Se informa junto con la tasa real, que sigue siendo la métrica principal.
3. **Criterios de aceptación congelados por caso** (`services/aceptacion_congelada.py`). Cada caso es una carpeta de
   `corpus/casos/<caso>/` con `texto.md`, `aceptacion.json` y, si su texto es breve, `aclaraciones.json` (las preguntas
   del agente de requisitos con las respuestas del autor). Cada criterio cita su `origen`: la frase del texto o la
   respuesta que lo respalda. `scripts/congelar_aceptacion.py` fija la fecha y tres SHA‑256: el de los criterios, el de
   los bytes de `texto.md` y el de los bytes de `aclaraciones.json`. `.gitattributes` fija LF para que los bytes sean
   los mismos en todos los clones.
4. **Verificar antes de medir.** `run_e2e.py` exige la hoja congelada y que los tres hashes coincidan con los archivos
   que entran al pipeline; si no, no corre, antes de tocar Atlas. Es la única vía de medición oficial: las corridas de la
   UI usan el texto normalizado del corpus en Atlas y no se miden contra la hoja.
5. **Seis casos, dos por nivel.** Tres escritos por IA (`simple_tienda_barrio`, `facturacion_tienda`,
   `inventario_proveedores`) y tres de personas reales (`tienda_mascotas`, `kardex_llantas`, `farmacia`); `casos.json`
   registra el nivel y la autoría. `scripts/sembrar_corpus.py --actualizar` mantiene Atlas igual a los archivos.
6. **Consistencia entre corridas** (`diagnostico/regresion.py`). Con k = 3, pass^k por caso estima la probabilidad de
   que un criterio congelado se cumpla en k corridas seguidas (C(c, k) / C(n, k), como tau‑bench), y lo mismo para la
   corrida entera (tasa semántica 1). La regresión recorre los casos, no los niveles.

## Consecuencias

- La regresión M5 (6 × 3 corridas, 17‑oct) es la línea base de las correcciones: mismos criterios, mismo hash en todas
  las corridas de un caso.
- Cambiar un texto o un criterio exige una versión nueva de la hoja, y queda a la vista. Ya pasó una vez: los tres
  casos de IA se reformatearon a un párrafo por línea, y sus hojas pasaron a la versión 2.
- La propia línea base destapó un defecto del instrumento: el oráculo da falsos negativos con las postcondiciones de los
  listados filtrados por clave foránea, y baja la tasa semántica del simple a 0,67. Se corrige antes de usar la tasa
  semántica en el OE3.
- La aceptación es sensible a las cascadas: un paso compartido que falla tumba muchos criterios. Se lee junto con la
  tasa real, no en lugar de ella.
