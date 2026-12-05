# ADR-048 — Los requisitos no funcionales llegan al PSM como tácticas

**Estado:** Aceptado (implementado el 19 de octubre de 2026, fase M6d)
**Fecha:** 19 de octubre de 2026
**Origen:** revisión de la corrida del gimnasio (run 99009c, 18‑oct): **0 de 4 RNF** llegaban al PSM o al código.
RNF‑04 («rapidez en la puerta») no producía ningún índice y RNF‑02 («no se altera») no tenía táctica. Amplía
[ADR-029](ADR-029-psm-determinista.md) (PSM derivado sin LLM) y [ADR-020](ADR-020-arquitectura-y-patrones-recomendados.md) (capa ARQ).

---

## Contexto

Los RNF se clasificaban por categoría de ISO/IEC 25010 en la capa REQUISITOS y el agente arquitecto los citaba para
elegir el estilo. Después se perdían: la transformación PIM → PSM no los recibía y la Macro‑QA no los comprobaba. En la
matriz de trazabilidad, un RNF no llegaba a ningún elemento del sistema.

## Decisión

1. **La categoría decide las tácticas, sin LLM.** El LLM ya hizo su parte en REQUISITOS: llevar el texto del dueño a
   una categoría de la norma. Desde ahí, la derivación del PSM aplica un **catálogo cerrado de tácticas** (Bass,
   Clements y Kazman, *Software Architecture in Practice*), las que la plataforma sabe realizar
   (`services/transformaciones/tacticas.py`). Es una función pura, como el resto de PIM → PSM.

   | Categoría (ISO/IEC 25010:2023) | Tácticas | Realización |
   |---|---|---|
   | Eficiencia de desempeño | índices de consulta; tiempo de respuesta (solo si el criterio medible trae una cifra) | derivada; verificada |
   | Seguridad | control de acceso y claves cifradas (si el PIM tiene roles); bitácora de auditoría | plataforma; derivada |
   | Fiabilidad | transacción por operación; validación de entradas | plataforma |
   | Capacidad de interacción | mensajes del negocio | plataforma |
   | Compatibilidad | contrato OpenAPI | plataforma |
   | Flexibilidad | contenedores | plataforma |
   | Mantenibilidad | estilo arquitectónico | plataforma |
   | Adecuación funcional | criterios de aceptación | verificada |
   | Protección (*safety*) | — | se informa como RNF sin táctica |

2. **Tres formas de realización.**
   - Las **derivadas** cambian el PSM y el código. Los índices van sobre las claves foráneas (PostgreSQL no las indexa
     solo) y sobre las columnas por las que el OCL busca: `E.allInstances()->select(e | e.a = x)` y sus parientes, en
     las precondiciones y en las postcondiciones de consultas y listados. No se indexa la clave primaria, lo que ya es
     `UNIQUE`, ni una comparación entre dos columnas de la misma fila. La bitácora es la tabla `app_bitacora` y un
     *middleware* que registra cada escritura con su usuario, rol, ruta, código y momento.
   - Las **verificadas** las comprueba la Macro‑QA con la cifra del criterio medible. Si el dueño no dio cifra, no se
     inventa umbral.
   - Las **de la plataforma** ya las cumple toda aplicación generada. El PSM cita la evidencia (archivos, Macro‑QA) para
     que la traza RNF → elemento no quede vacía.
3. **Lo que no se cubre se declara.** Un RNF sin táctica aplicable queda en `rnf_sin_tactica` con su motivo.
4. **El usuario puede retirar una táctica derivada o verificada** con una marca del PSM
   (`MarcasPSM.tacticas_retiradas`), que sobrevive a cada nueva derivación. No puede agregar tácticas ni retirar las de la
   plataforma: las tácticas salen de los RNF del CIM, y para cambiarlas se edita el RNF.
5. **La Macro‑QA comprueba cada táctica** (`DockerReport.tacticas`). Consulta a la base en marcha qué índices existen y
   cuántas filas tiene la bitácora. Mide el tiempo de cada ruta contra el umbral. Revisa los 403 de los permisos, los
   criterios del dueño y la evidencia de las tácticas de la plataforma. El resultado es `cumple` = sí, no, o sin
   comprobar.
6. **Clasificación más precisa en REQUISITOS.** La descripción de `categoria` explica cada característica. Los modelos
   clasificaban como «protección» la privacidad y la integridad de los datos (3 de los 6 casos congelados), que en la
   norma son seguridad. Protección es no causar daño a personas, bienes o al ambiente.

## Consecuencias

- Los 6 casos congelados (v3) derivan entre 7 y 12 tácticas cada uno. Ejemplo: caso simple, 7 tácticas para 4 RNF. En
  Docker, sus 2 índices quedan creados y la bitácora registra 5 filas tras 4 escrituras (nivel 4, tasa real 1,0).
- Los PSM sin RNF, y los anteriores a M6d, no cambian. Las entradas congeladas v3 del OE3 se derivaron sin RNF y siguen
  valiendo tal cual. Una v4 congelada con `congelar_entradas.py` ya lleva las tácticas.
- **Límite:** la táctica depende de la categoría, no de la frase. «Que nadie borre el historial» recibe la bitácora, pero
  no una regla de inmutabilidad sobre esa entidad. Leer la frase exigiría un LLM en la derivación del PSM, y ADR‑029 la
  mantiene determinista. Queda como trabajo futuro: un agente que proponga tácticas desde la frase, con la misma
  verificación.
