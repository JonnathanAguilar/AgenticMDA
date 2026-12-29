# Tabla 2 · Árbol de utilidad de la evaluación ATAM

> **OE1.** Estado al 22 de septiembre de 2026. Reproducción de la tabla del paso 5 de ATAM
> con la descripción del escenario incorporada, para que la tabla se lea sin acudir al
> informe completo.
>
> **Fuente:** [`docs/analisis-atam.md`](../analisis-atam.md) §5 (árbol de utilidad), §6
> (escenarios prioritarios) y §7 (escenarios adicionales).

---

## Tabla 2

Prioridad expresada como el par **(importancia para el negocio, dificultad
arquitectónica)** en la escala A/M/B, según prescribe el método. Trece escenarios sobre
siete atributos de calidad.

| **Atributo de calidad** | **Refinamiento** | **Escenario** | **Estímulo → respuesta esperada** | **Prioridad** |
|---|---|---|---|---|
| **Corrección estructural** | Rechazo de artefactos inválidos | **ESC-01** | El agente devuelve un artefacto que viola una regla del contrato → se rechaza antes de pasar a la capa siguiente y el mensaje del validador se reinyecta como retroalimentación | **(A, M)** |
| | Reparación autónoma dentro de la cota | **ESC-02** | El Micro-QA rechaza un artefacto → el agente recibe el error y vuelve a generar; si el nuevo intento valida, el pipeline avanza sin intervención humana | **(A, A)** |
| | Terminación garantizada cuando la reparación no converge | **ESC-03** | El Micro-QA falla tres veces seguidas → la ejecución termina en `agotado` con las trazas de los tres intentos; ni ciclo infinito ni excepción no controlada | **(A, B)** |
| | Detección de incoherencias semánticas | **ESC-05** | El agente produce un artefacto que cumple el contrato pero modela mal el dominio → **el artefacto se acepta**: el contrato no puede distinguirlo de uno correcto | **(A, A)** |
| **Trazabilidad** | Todo elemento del código se rastrea hasta una historia de usuario | **ESC-04** | Se pregunta de qué requisito proviene una ruta HTTP → la cadena historia → operación → ruta → función de servicio se recorre sin ambigüedad | **(A, M)** |
| | Un defecto de la entrada se atribuye a su capa de origen | **ESC-12** | La incoherencia proviene del artefacto de entrada, no del intento actual → se marca `defecto_origen` en lugar de gastar la cota reparando lo que esta capa no puede arreglar | **(M, M)** |
| **Reproducibilidad** | Una medición puede repetirse con la misma entrada exacta | **ESC-07** | Se repite un ensayo semanas después → el agente recibe el mismo artefacto de entrada byte a byte, y el ensayo ya registrado no se paga dos veces | **(A, M)** |
| | Una corrida interrumpida se reanuda sin pagar dos veces | **ESC-13** | Dos ejecuciones concurrentes sobre el mismo recurso → la segunda recibe 429; las carreras se resuelven por clave única, no por bloqueo | **(M, B)** |
| **Eficiencia de costo** | El costo por artefacto válido es conocido y comparable entre motores | **ESC-08** | Hay que elegir el motor de cada agente → cada celda (agente × modelo) informa validez con IC de Wilson, calidad, latencia y **CPAV** | **(A, A)** |
| **Capacidad de evolución** | El contrato admite un requisito que hoy no puede expresar | **ESC-06** | El contrato no puede expresar un requisito legítimo del dominio → se extiende mediante un ADR y se vuelve a medir; **no degrada con elegancia**: el requisito inexpresable consume la cota completa | **(M, A)** |
| | El sistema genera para otra pila tecnológica | **ESC-11** | Se pide generar para otra pila → la pila es un parámetro de entrada y el mapeo vive en plantillas, pero solo existe un juego (FastAPI + PostgreSQL) | **(B, A)** |
| **Observabilidad** | Una ejecución en curso puede seguirse en vivo y auditarse después | **ESC-09** | Un operador sigue una ejecución en vivo → estado y eventos viven en Atlas y se transmiten por SSE desde ahí, con latencia medida de 0,3 a 3 s | **(M, M)** |
| **Robustez del entorno** | El software generado no arranca y el sistema lo reporta sin degradarse | **ESC-10** | El servicio generado no construye o no arranca → la Macro-QA devuelve el nivel alcanzado (0 a 4) con los registros de la etapa que falló, y **no retrocede** a regenerar | **(M, M)** |

---

## Notas de lectura

**Qué se analizó y qué no.** Los siete escenarios de importancia **alta** —ESC-01, ESC-02,
ESC-03, ESC-04, ESC-05, ESC-07 y ESC-08— se analizan en el paso 6 con las seis partes
canónicas (fuente, estímulo, artefacto, entorno, respuesta, medida) y se enfrentan a los
enfoques arquitectónicos. Los seis restantes se tratan en el paso 7. Esa asimetría es
deliberada: ATAM prescribe concentrar el análisis en la parte alta del árbol.

**Distribución de la prioridad.** Siete escenarios de importancia alta, cinco de media y
uno de baja. Los tres de dificultad alta y a la vez importancia alta —ESC-02, ESC-05 y
ESC-08— son exactamente los que concentran los hallazgos de la evaluación: ESC-02 produce
el punto de sensibilidad S-1 y el compromiso T-4; ESC-05, el riesgo R-1; ESC-08, el
riesgo R-5.

**Los dos escenarios que el árbol expone como límites.** ESC-05 tiene por respuesta
esperada que el artefacto **se acepte**, no que se detenga: es la única celda del árbol
cuya respuesta documenta una carencia en lugar de una garantía, y de ahí sale el riesgo
más importante del trabajo (R-1, tema de riesgo TR-1). ESC-06 documenta la otra cara:
cuando el contrato no puede expresar un requisito legítimo, el sistema no lo señala, lo
agota (R-6).

**Trazabilidad hacia el resto de las tablas.** Cada escenario prioritario deriva en
hallazgos que las tablas 3 a 6 recogen: puntos de sensibilidad (§9.1), compromisos (§9.2),
riesgos (§9.3) y no-riesgos (§9.4). ESC-01 → NR-1; ESC-02 → S-1 y T-4; ESC-03 → NR-3;
ESC-04 → NR-2 y S-4; ESC-05 → R-1; ESC-07 → NR-5 y S-2; ESC-08 → R-5.
