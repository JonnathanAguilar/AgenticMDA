# ADR-057 — Las operaciones del PIM se corrigen por el chat, no en el editor visual

**Estado:** Aceptado (2 de noviembre de 2026)
**Fecha:** 2 de noviembre de 2026
**Origen:** análisis de la ejecución de muebles (`run-20261102-143605-1a437c`) después de la reunión 03. Dos criterios
del dueño fallaron por defectos en operaciones del PIM: el descuento por porcentaje y la carga de la lista de Excel.
El editor de «Editar y lanzar desde este PIM» no permite corregirlos.
**Relacionado:** [ADR-049](ADR-049-cambios-incrementales-del-pim.md) (cambios incrementales del PIM),
[ADR-050](ADR-050-chat-unico.md) (chat único) y [ADR-056](ADR-056-juez-llm-en-el-oe3.md).

---

## Contexto

En la reunión 03 los tutores pidieron que un error se pueda corregir **en su origen y de forma persistente**. Hoy hay
tres vías:

| Vía | Qué corrige | Cuándo está disponible |
|---|---|---|
| Editor visual del PIM («Editar y lanzar desde este PIM») | Estructura: entidades, atributos (tipo, obligatorio, valor inicial, longitud como el RUC), relaciones | Siempre, sobre un PIM aprobado |
| Chat del PIM | Todo el PIM, incluidas operaciones, entradas y pre y postcondiciones en OCL | Cuando la capa PIM espera la revisión humana |
| Panel «Qué falló y dónde corregirlo» | Nada directamente: señala la capa y la operación | En el informe de la Macro-QA |

El editor visual no edita operaciones. Se evaluó agregarlo antes del congelamiento del 4‑nov.

## Decisión

**No se agrega la edición directa de operaciones ni de OCL.** Los cambios de comportamiento (operaciones y reglas)
pasan por el chat del PIM: el usuario describe en lenguaje natural lo que quiere, el LLM propone el PIM modificado y el
Micro‑QA lo valida antes de aplicarlo.

Los cambios estructurales simples se siguen editando directamente en el modelo, sin LLM.

## Motivos

1. **MDA + LLM.** El lenguaje natural lo interpreta el LLM y el resultado lo valida un Micro‑QA determinista. Un
   editor de OCL exige escribir `self.total = self.subtotal - …` a mano, cosa que el usuario objetivo (el dueño de una
   pequeña empresa) no hace.
2. **Calendario.** El congelamiento para el OE3 es el 4‑nov. El cambio toca un camino delicado (validación del PIM
   editado, herencia de cuerpos, propagación) y no mueve ninguna métrica del OE3 ni del OE4.
3. **Los acuerdos de la reunión 03 ya se cumplen.** El error se localiza (panel), se corrige en su capa (chat o
   editor) y la corrección queda en una ejecución nueva que conserva la anterior como evidencia.

## Consecuencias

- Para corregir una operación de una ejecución ya terminada hay que lanzar una ejecución con revisión humana y usar
  el chat cuando el PIM espera la revisión. Es más lento que editar en el lugar.
- **Trabajo futuro:** edición directa de operaciones y OCL para usuarios técnicos, y habilitar el chat del PIM sobre
  la copia de «Editar y lanzar desde este PIM».
- Si el chat no logra una corrección de comportamiento, primero se mejora su guía (`GUIA` del EDITOR), antes que
  agregar un editor de OCL.
