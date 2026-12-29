# ADR-024 — Eliminación de la ablación

**Estado:** Aceptado (implementado el 1 de octubre de 2026)
**Fecha:** 29 de septiembre de 2026; revisado el 1 de octubre de 2026
**Fase:** Reunión 01

---

## Contexto

En la reunión 01 se decidió no hacer estudios de ablación. El tiempo que queda se
dedica a la revisión humana, la arquitectura, los patrones, OCL y el frontend.

Además, los contratos y los prompts cambiaron con la reunión: requisitos funcionales y no
funcionales, capas ARQ y PATRONES, restricciones en OCL y proyección de contexto. Las
corridas anteriores ya no describen el sistema actual, de modo que todos los experimentos
se repiten en la corrida final (R1-F10).

## Decisión

- **La ablación se retira del sistema.** Los paquetes de prompts tienen siete piezas
  (rol, petición, reparación y cuatro diagnósticos); los agentes, el grafo, la API, la
  interfaz y el arnés ya no tienen la opción.
- **El arnés no tiene eje de variante.** Un ensayo se identifica por
  `(experimento, agente, modelo, caso, repeticion)`.
- **El OE2 mide la autocorrección con el prompt real:** éxito al primer intento frente
  a éxito final, intentos, taxonomía de los rechazos y tokens gastados en reparación.
- **Se descartan las corridas anteriores.** Se borraron `oe2-v1.json` y las tablas 7, 8 y
  9 que salían de él; sus generadores se conservan para el experimento `oe2-v2`.
  El 1 de octubre se reinició Atlas: se borraron las versiones de prompts, las
  ejecuciones y los ensayos de `oe2-v1`, y cada agente quedó en v1.
- **Tampoco se hacen las fases D y E de la gestión de contexto**, que comparaban el
  contexto completo con el proyectado: la fase C (R1-F8) se aplica sin experimento.

## Consecuencias

- Menos código, menos costo y menos tiempo en la corrida final.
- La contribución de la instrucción frente a la reparación no se mide. El OE2 informa
  cuánto repara el bucle, no cuánto evitan las reglas del prompt.
- Las versiones de prompts y las ejecuciones previas solo quedan en el historial de git.
