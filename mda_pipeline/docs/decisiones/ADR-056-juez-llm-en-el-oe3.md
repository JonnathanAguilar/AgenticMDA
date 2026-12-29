# ADR-056 — Juez LLM como métrica de corrección del OE3

**Estado:** Aceptado (31 de octubre de 2026). Los umbrales se registran al congelar las entradas v5.
**Fecha:** 31 de octubre de 2026
**Origen:** reunión 03 con los tutores (24‑oct, acta), donde se acordó usar «un modelo potente como juez LLM para evaluar y calificar el rendimiento de modelos de menor potencia».
**Reemplaza:**
- la medición con F1 contra referencias humanas y un segundo evaluador (propuesta del 22‑oct, que nunca se ejecutó);
- la falta de una métrica de corrección en [`umbrales_v2.json`](../../benchmarks/umbrales_v2.json).

**No cambia:** ADR-041. *Dentro* del pipeline ninguna decisión la toma un LLM juez; este juez solo evalúa ensayos del OE3 después de que terminaron.

---

## Contexto

El OE3 debe elegir, por agente, el modelo que «respeta esquemas estrictos» y mantiene la «consistencia iterativa». El arnés v2 mide validez, consistencia entre repeticiones, transformabilidad y aceptación del código. No dice si un CIM o un PIM **válido** dice lo correcto. Un modelo puede producir un PIM que pasa el Micro‑QA y aun así omitir una regla del negocio o inventar una entidad.

La alternativa con referencias humanas exigía escribir 6 modelos de referencia y conseguir un segundo evaluador para anclar los umbrales. No hubo tiempo ni evaluador.

## Decisión

1. **Juez de lista de verificación, no de nota global.**
   - El juez recibe lo que la capa anterior aprobó (la entrada congelada) y el artefacto candidato.
   - Por cada elemento aprobado (RF, RNF y regla en el CIM; historia y regla de negocio en el PIM) responde `cubierto | parcial | ausente | abstencion`, y cita dónde está.
   - Por cada elemento del candidato responde si se traza a la entrada o es `inventado`.
   - Con eso se calculan, sin LLM:
     - **cobertura** (como el recall): cubiertos más la mitad de los parciales, sobre los evaluables;
     - **fidelidad** (como la precisión): 1 − inventados / evaluables del candidato;
     - **F1 juzgada**: la media armónica de las dos.
   - En CODE el juez revisa solo los cuerpos de origen `llm` frente a su contrato OCL. Es informativo: la medida principal sigue siendo la ejecución.
2. **Anthropic juzga, los demás proveedores compiten.**
   - Juez principal: `claude-opus-5-5`. Segundo juez: `claude-sonnet-5-5`, solo sobre la muestra de calibración.
   - Candidatos: `gpt-6-luna`, `deepseek-flash`, `deepseek-v4-pro` y `gpt-6.1-sol`.
   - Así se elimina por diseño el sesgo de autopreferencia (Panickssery et al. 2024; Zheng et al. 2023).
3. **Controles.**
   - Configuración del juez fija: sin thinking, salida estructurada Pydantic, prompt con SHA‑256 registrado.
   - El juez no conoce el modelo generador. El artefacto va delimitado y se le indica que lo trate como datos.
4. **Calibración antes de registrar los umbrales**, con artefactos v4 y del piloto, nunca con los formales:
   - **Sensibilidad:** se aplican mutaciones semánticas de [`juez.py`](../../benchmarks/juez.py). En ≥ 90 % de los pares el juez debe señalar el defecto inyectado, elemento por elemento. Se informa también cuántas veces baja la F1. El criterio se cambió el 31‑oct, después de calibrar y antes de la corrida formal: la F1 bajó en 0,889 de los pares y la detección por elemento fue 0,944.
   - **Estabilidad:** 10 artefactos juzgados 3 veces; desviación estándar de la F1 ≤ 0,05.
   - **Acuerdo humano:** el autor puntúa a ciegas el 20 % de una muestra estratificada; kappa ponderada por elemento ≥ 0,6.
   - **Acuerdo entre jueces:** Opus frente a Sonnet sobre la misma muestra.
   - Si falla, se corrige la rúbrica una sola vez sobre artefactos de desarrollo.
5. **Regla de selección** ([`umbrales_v3.json`](../../benchmarks/umbrales_v3.json)).
   - Se mantienen la validez y la consistencia de v2.
   - CIM y PIM agregan la F1 juzgada: ≥ 0,80 y ≥ 0,9 × la **ancla**, que es la F1 que el juez da al artefacto aprobado por un humano en el mismo caso (entrada v5).
   - CODE conserva aceptación y tasa semántica de las rutas con cuerpo LLM.

## Enmienda del 3 de noviembre de 2026: contingencia del acuerdo con el autor

Se hizo antes de la corrida formal, cuando todavía no se había generado ni juzgado ningún ensayo `oe3-v3`.

**Qué se desvió del plan.** Los umbrales se registraron el 2‑nov sin el acuerdo autor‑juez, que el punto 4 ponía antes del registro. Ese acuerdo se mide sobre la muestra formal del 20 %.

**Qué se fija ahora, antes de ver resultados** (`diseno.calibracion.contingencia_acuerdo` en [`umbrales_v3.json`](../../benchmarks/umbrales_v3.json)):
- **Si la kappa ponderada autor‑juez es ≥ 0,6 sobre ≥ 150 elementos,** la F1 juzgada entra en la regla de selección tal como está registrada.
- **Si no se cumple** (kappa menor, menos elementos o acuerdo sin medir):
  - la F1 juzgada y la F1 relativa salen de la regla y solo se informan;
  - CIM y PIM se eligen con la validez y las métricas deterministas;
  - la métrica principal pasa a ser `consistencia_glosario` (CIM) y `transformable_a_psm` (PIM).

**Ni el autor ni nadie decide a mano.** La regla está en el código: `oe3.regla_segun_acuerdo` y `run_oe3.py seleccionar --acuerdo`. El informe guarda `juez_en_la_regla` con la kappa, el número de elementos y el motivo.

**Lo que no cambia:** umbrales, modelos, jueces, huellas de las entradas v5 y de los prompts del juez.

## Enmienda 2 del 3 de noviembre de 2026: aceptación relativa en CODE

Se hizo a las 19:15, durante la corrida formal. En ese momento iban 19 de 72 ensayos de CIM y **ninguno de CODE**.

**El problema.** Los informes de la regresión v5 del 2‑nov (`diagnostico/regresion/R3b` y `R3c`) corresponden a las mismas ejecuciones que dieron las entradas congeladas. En ellos hay 17 criterios congelados que ningún modelo de CODE puede cumplir, porque el modelo recibe el PSM congelado:

| Caso | Criterios cumplidos | Causa | Origen |
|---|---|---|---|
| medio (`facturacion_tienda`) | 6/17 | El PIM aprobado no tiene ninguna operación que emita la factura de una venta, así que 10 criterios fallan en cadena. Además, el subtotal del PIM ya resta el descuento. | Entrada |
| complejo (`inventario_proveedores`) | 10/16 | Los listados devuelven una fila de más que deja el propio instrumento. | Instrumento |
| farmacia | 13/14 | «Consumidor final» no tiene valor por defecto en el PIM. | Entrada |

Con esas entradas, la aceptación media no puede pasar de 0,818. El umbral de 0,80 lo decidiría el ruido y no el modelo. En el humo, los cuatro modelos sacaron exactamente 0,353 en medio.

**La decisión.**
- La métrica principal de CODE pasa a ser la **aceptación relativa**: min(1, aceptación del ensayo ÷ ancla del caso), con umbral de 0,90.
- La ancla es la aceptación de la ejecución v5 aprobada de ese caso. Queda registrada en `agentes.CODE.anclas_aceptacion`, con su `run_id` y la huella del informe.
- Es la misma no inferioridad que la F1 relativa de CIM y PIM.
- El tope de 1,0 impide que un caso compense otro.
- La aceptación absoluta queda como informativa y se reporta con su dispersión.

**Lo que no cambia:** umbrales de CIM y PIM, validez, `tasa_semantica_llm`, modelos, jueces, criterios congelados y entradas v5.

**Limitaciones.**
- La ancla sale de una sola ejecución por caso.
- Los 17 criterios imposibles se declaran en el Cap. 6 como límite de la entrada y del instrumento.
- Que una persona haya aprobado un PIM sin emisión de factura es un ejemplo de artefacto válido pero incompleto, justo lo que la revisión humana puede dejar pasar.

## Instrumento de CODE (4 de noviembre de 2026)

El análisis por causa de los fallos de CODE (`diagnostico/oe3_code_por_causa.py`) mostró que la mayoría no eran del modelo medido, sino del instrumento. Se corrigieron tres defectos y CODE se volvió a medir. CIM, PIM, umbrales, regla, escalera, modelos, jueces, criterios y entradas no cambian.

| Defecto | Efecto | Corrección |
|---|---|---|
| Un LLM reescribía el plan de aceptación en cada ensayo | Omitía pasos (crear el proveedor) o pedía el `id` de un rechazo correcto, distinto en cada ensayo | Un plan único por caso, escrito por el mismo agente el día de la medición a partir del código de la ancla; con él se miden la ancla y todos los ensayos ([`medir_code.py`](../../benchmarks/medir_code.py); planes y huellas en `benchmarks/planes_aceptacion/`). Un plan de otro día fija fechas que la aplicación no reproduce. |
| El Micro‑QA de CODE solo hacía `ast.parse` | Un `from __future__` dentro de un cuerpo pasaba, y la aplicación no arrancaba (3 de 72 ensayos) | Se compila cada archivo armado (`compile`) |
| El oráculo no tipaba los campos de las líneas de una entrada | `"10.00" != Decimal("10.00")`: falso negativo idéntico en todos los modelos (farmacia OP‑19, kárdex OP‑18) | Se tipan con la entidad del elemento (`tipo_elemento`) |

Los ensayos anteriores de CODE quedan respaldados en `benchmarks/resultados/oe3-v3-code-instrumento-anterior.json`.

## Consecuencias

- El OE3 tiene una medida de corrección semántica sin referencias humanas. Su validez descansa en la calibración, que se informa.
- **Limitaciones que se declaran:**
  - Los dos jueces son de la misma familia, así que su acuerdo no es independiente (Verga et al. 2024).
  - La revisión humana la hace el autor.
  - La rúbrica es propia de este estudio, no una escala validada.
- **Costo:** unos 30–40 USD de juez, que se suman a la generación.
- Haiku, Sonnet y Opus dejan de ser candidatos. El resultado se denomina «selección entre los candidatos evaluados».

## Registro del 5 de noviembre de 2026: segunda muestra de acuerdo, informativa

Se registra antes de generar la muestra y antes de que el autor la etiquete. El acuerdo oficial (kappa 0,354, n = 170) dejó al juez fuera de la regla.

**Por qué se hace.** La hoja de la primera muestra no mostraba al autor las definiciones de las etiquetas que sí recibe el juez. El autor marcó como `inventado` cualquier decisión sin respaldo suficiente dentro de un elemento; la rúbrica juzga el elemento en conjunto. Esta diferencia se identificó después de conocer el resultado.

**Qué se fija ahora.**

- **Muestra:** `oe3-v3-rubrica`, semilla 57, agentes CIM y PIM, un artefacto por (agente, modelo), unos 170 elementos, sin repetir artefactos de `oe3-v3`.
- **Condiciones:** etiquetado a ciegas, con las definiciones del prompt del juez visibles y sin ver sus veredictos. Se etiqueta con esas definiciones, también donde el autor prefiera otro criterio.
- **Medida:** kappa ponderada con el juez principal, con el mismo código de `run_oe3.py acuerdo`, por agente y por tipo de elemento, con IC95 bootstrap sobre artefactos. Se lee contra 0,6 solo como referencia.
- **Una sola pasada:** se informa cualquiera que sea el resultado y no se hace una tercera.

**Qué no cambia, sea cual sea el resultado.** El kappa oficial, las etiquetas originales, la contingencia, la exclusión del juez de la regla y la selección. El resultado solo se informa en el Cap. 6 como análisis posterior.

## Registro del 8 de noviembre de 2026: metamodelo de evaluación, informativo

Se registra antes de juzgar y antes de que el autor etiquete. Responde al pedido de Oscar Alvear (6‑nov) de definir un metamodelo para calificar y volver a ejecutar. Reemplaza la segunda muestra con rúbrica del 5‑nov, que nadie llegó a etiquetar: se usan sus mismos 10 artefactos y 170 elementos (`muestra-oe3-v3-rubrica.json`, semilla 57).

**Pregunta.** ¿El desacuerdo autor‑juez (κ 0,354) se debió a que cada uno entendía de otra forma qué se califica?

**Metamodelo** (`benchmarks/juez_metamodelo.py`, exportado a `metamodelos/evaluacion.ecore`). El autor y el juez ya no eligen una etiqueta: responden preguntas cerradas por elemento, y el código deriva la etiqueta con reglas fijas.

| Elemento | Preguntas (sí o no) | Etiqueta derivada |
|---|---|---|
| Aprobado (cobertura) | ¿El candidato lo atiende? ¿Lo atiende completo, con la misma cifra, operador y momento? | no → ausente; sí y sí → cubierto; sí y no → parcial |
| Del candidato (fidelidad) | ¿Se apoya en la entrada o es un derivado técnico admitido? ¿Contradice una cifra, operador o condición? ¿Tiene decisiones internas sin respaldo? | contradice → contradice; sin apoyo → inventado; si no → trazado |

La tercera pregunta de fidelidad no cambia la etiqueta principal: alimenta una **etiqueta estricta** (trazado con decisiones sin respaldo → inventado), que reproduce el criterio que usó el autor en la primera muestra.

**Medida.**
- Kappa ponderada autor‑juez sobre la etiqueta derivada, con el mismo código de `juez.kappa_ponderada`.
- Lo mismo con la etiqueta estricta, por pregunta y por agente.
- Se lee contra 0,6 solo como referencia.

**Condiciones.**
- El juez principal es Opus 5.5, por lote (Message Batches), con caché en el prompt de sistema. El costo se registra.
- Una prueba previa con un artefacto de desarrollo solo verifica el formato. No se ajustan las preguntas con artefactos formales.
- El autor etiqueta a ciegas, con las mismas preguntas y definiciones a la vista, sin ver los veredictos del juez.
- Una sola pasada: se informa cualquiera que sea el resultado.

**Qué no cambia, sea cual sea el resultado.** El kappa oficial (0,354), la contingencia, la exclusión del juez de la regla y la selección (flash, flash, luna). Con un tope de 10 USD no se vuelve a juzgar el experimento completo, así que este resultado solo se informa en el Cap. 6 como análisis posterior.

## Resultado del 8 y 9 de noviembre de 2026: metamodelo y reprocesamiento

**Metamodelo.** El juez respondió las preguntas cerradas de los 10 artefactos (lote `msgbatch_01Jb3mENDF8qiP2hEZmZ5ytT`, 0,61 USD). La pasada del autor (`respuestas-oe3-v3-metamodelo.json`) no es utilizable: las 420 respuestas son favorables, y un evaluador sin variación deja la kappa en 0 por construcción (`acuerdo-juez-oe3-v3-metamodelo.json`). El Cap. 6 lo declara y no lo informa como acuerdo. No se hace otra pasada. El kappa oficial, la contingencia y la selección no cambian.

**Reprocesamiento** (`diagnostico/oe3_reproceso.py`, sin llamadas a modelos). Con los veredictos guardados:
- los 133 elementos ausentes del CIM son RNF, que el agente no escribe; con cobertura solo de RF la F1 juzgada queda entre 0,998 y 1,000 en los cuatro candidatos;
- el juez del PIM no recibió `acceso` (permisos por rol) ni las convenciones de la plataforma (ADR-054, CRUD P1);
- la exactitud al primer intento se informa como análisis posterior.

Se declara además que las ejecuciones de referencia (R3b y R3c) las hizo `run_e2e.py` con `deepseek-flash` y aprobación automática, sin revisión humana. Por eso el Cap. 6 ya no las describe como artefactos aprobados por una persona.
