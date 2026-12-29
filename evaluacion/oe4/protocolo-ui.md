# Protocolo de las corridas oficiales del OE4

Fijado el 14‑nov‑2026, antes de la primera corrida oficial. No se cambia durante las corridas.
Si una corrida no sigue el protocolo, se anula, se anota el motivo en la bitácora de
la evaluación y se repite. Un fallo del sistema **no** es motivo para anular: se reporta.

## Alcance

| Enfoque | Caso | Corridas | Quién la lanza |
|---|---|---|---|
| Pipeline (UI) | tienda_rural | 3 | el autor, desde la UI |
| Pipeline (UI) | ferreteria | 3 | el autor, desde la UI |
| Codex CLI | tienda_rural | 3 | el agente, con `evaluacion/oe4/codex_directo.py` |
| Codex CLI | ferreteria | 3 | el agente, con `evaluacion/oe4/codex_directo.py` |

Plataforma: tag `plataforma-oe4-final-r2` (frente a `-r1` solo cambia el pie de la barra
lateral de la UI). API y UI se reinician desde ese tag antes de la primera corrida.
`.env` sin cambios: `MODELOS_POR_CAPA` según la selección del OE3 y de los auxiliares.
Codex CLI 0.167.1, `gpt-6-luna`, esfuerzo `medium`, hasta 3 seguimientos.

Las dos herramientas reciben la misma información del negocio: el contenido de
`evaluacion/oe4/caso/<caso>/texto.md`. Ninguna ve la hoja de aceptación.

## Pipeline desde la UI (paso a paso)

1. **Nueva ejecución**. Caso del corpus: «Escribir a mano». Pegar el contenido **completo** de
   `texto.md`, sin cambiar nada. No usar la guía ni el ejemplo.
2. Casilla «Revisar y aprobar cada capa antes de continuar»: **marcada**.
3. Configuración avanzada: **sin tocar** (debe decir «prompts activos y modelos por defecto»).
4. **REQUISITOS.** La elicitación es parte del tratamiento: el pipeline pregunta y la
   generación directa (Codex en modo no interactivo) no puede hacerlo. Las dudas las
   **responde el dueño o la dueña del negocio**, no el autor: el autor le transmite cada
   pregunta tal cual y escribe su respuesta sin añadir nada. Si el dueño no quiere o no
   sabe responder, la respuesta es fija:
   > El dueño no lo indicó; usa la opción más sencilla.

   Si una pregunta ya la respondió en una corrida anterior, se reutiliza su respuesta
   registrada. Cada pregunta y respuesta se guarda en
   `caso/<caso>/fuente/Respuestas a las dudas del pipeline.md` con el id de la corrida.
   El dueño no ve la hoja de aceptación. Si el agente señala requisitos fuera del alcance,
   se acepta continuar sin ellos. Luego, «Aprobar la lista y modelar el negocio».

   *(Ajustado el 14‑nov tras la primera corrida, antes de medir ninguna: la versión anterior
   solo permitía responder con `texto.md`, lo que anulaba la elicitación.)*
5. **CIM, PIM, PSM, PATRONES y CODE.** Se aprueban **tal cual**. No se edita, no se pide ningún
   cambio por el chat, no se reintenta.
6. **ARQ.** Se acepta el estilo que recomiende el agente («Aceptar la recomendación»), sea cual sea.
7. **Macro‑QA y Docker.** No se interviene. Si la ejecución termina con fallos o con la cota
   agotada, cuenta como una de las 3 corridas y se reporta tal cual.
8. **No pulsar «Encender» ni «Abrir la aplicación» hasta que la corrida diga «Completada».**
   La app de demostración se escribe en la misma carpeta que usa la Macro‑QA y apaga los usuarios
   de prueba: si se enciende durante una ronda de la Macro‑QA, la sonda no inicia sesión (corridas
   `8138b0` y `b0a7f6`). La medición oficial con `medir.py` no se ve afectada.
9. Al terminar, anotar el id de la corrida (`run-…`) y avisar al agente.

Intervenciones humanas que se cuentan: el número de dudas que hizo el pipeline, cuántas
respondió el dueño y cuántas con la respuesta fija, y las aprobaciones. Cualquier otra intervención anula la corrida.

## Sin carga en paralelo

Mientras una corrida del pipeline está en su etapa Docker no se ejecuta nada más con Docker
(Codex, `medir.py`, reproducciones). La sonda inicia sesión una sola vez por rol y, con la
máquina cargada, un fallo puntual la deja sin token (corrida 1 de tienda_rural: 0 de 29 rutas
en la Macro‑QA, con la app sana al repetir el inicio de sesión). La medición oficial del OE4 es la
de `medir.py`, hecha después y en serie.

## Codex

`mda_pipeline/venv/Scripts/python.exe evaluacion/oe4/codex_directo.py <caso> <n>` con `n` = 1, 2, 3, en
carpetas vacías. Seguimientos automáticos solo con el error de arranque. Nadie escribe a Codex.

## Capturas

Después de cada corrida del pipeline, el agente captura la UI con Chromium headless sobre la
corrida ya terminada (solo lectura, no lanza nada) y las guarda en
`evaluacion/oe4/resultados/<caso>/pipeline-<id>/capturas/`: página de la corrida, artefacto
de cada capa, trazabilidad, bitácora, Macro‑QA y la app generada encendida. Si el autor
quiere la pausa de una revisión, avisa mientras la corrida espera y se captura en ese momento.

## Medición

`evaluacion/oe4/medir.py` con el plan HTTP congelado de cada caso, igual para los dos
enfoques, sin IA. Se reporta cada corrida por separado, media ± DE, mínimo, máximo,
mediana y peor caso. Costo (USD, con la tarifa de `mda_pipeline/benchmarks/precios.json`
y la franja horaria de DeepSeek), tiempo de pared e intervenciones humanas.
