# ADR-043 — Conformidad con la OMG como capa aditiva: Ecore, XMI y UML derivados de los esquemas

**Estado:** Aceptado (implementado el 16 de octubre de 2026, fase M4b)
**Fecha:** 16 de octubre de 2026
**Origen:** plan M4b, opción B. Complementa
[ADR-039](ADR-039-mda-estricto.md) (MDA estricto) sin cambiar la cadena de capas.

---

## Contexto

Para la defensa, «MDA estricto» tiene que justificarse frente a los estándares de la OMG: MOF, UML, OCL, QVT, MOFM2T y XMI.
Hasta M4 el pipeline cumplía la *estructura* de MDA: CIM → PIM → PSM → código, cada paso lee solo el anterior y hay marcas
y trazabilidad. Pero sus artefactos no estaban en los formatos del estándar:
- los metamodelos eran esquemas Pydantic;
- los modelos se guardaban en JSON;
- la OCL era un subconjunto propio, sin documentar frente a OCL 2.4;
- PIM → PSM era Python y el M2T era Jinja.

Había dos caminos:
- **A. Reemplazar el núcleo** por la pila de Eclipse: metamodelos Ecore escritos a mano, modelos XMI, QVTo para PIM → PSM
  y Acceleo para el M2T.
- **B. Una capa aditiva** que derive de los esquemas existentes los artefactos de la OMG y documente la correspondencia,
  sin tocar lo que ya funciona.

## Decisión

Se adopta la **opción B**.

1. **Metamodelos.** Los esquemas Pydantic siguen siendo la fuente. `services/mda/ecore.py` deriva de ellos los
   metamodelos `cim`, `pim` y `psm` en Ecore (EMOF): herencia, enumeraciones, multiplicidades desde `min_length`, mapas
   con la convención de EMF, documentación y validadores anotados. Las referencias por identificador dentro de un modelo
   son referencias MOF; las trazas entre modelos (`origen_cim`, `origen_pim`) quedan como atributos anotados. El PSM usa
   las clases del PIM (`pim.ecore#//EntidadLogica`), porque es el PIM marcado. Los `.ecore` se confirman en `metamodelos/`,
   y una prueba falla si se desincronizan de los esquemas.
2. **Modelos.** `services/mda/xmi.py` exporta e importa cada artefacto en XMI 2.0 sobre su metamodelo. El metamodelo guía
   la exportación: se rechaza un campo no declarado, un tipo o un literal incorrecto, o una propiedad obligatoria ausente.
   Las reglas semánticas del Micro‑QA no intervienen, de modo que también se exportan las corridas anteriores a una regla.
3. **Notación.** `services/mda/diagramas.py` dibuja el PIM como diagrama de clases UML y el PSM como diagrama E‑R, en
   Mermaid. La UI dibuja ambos en notación UML con las mismas reglas de multiplicidad y composición, probadas con los
   mismos casos en Python y en TypeScript.
4. **Salidas.** El XMI y los diagramas se escriben en cada corrida del diagnóstico y en `modelos/` de cada proyecto
   (allí, con los `.ecore`). También se sirven en la API y se descargan desde la UI.
5. **OCL, QVT y MOFM2T** se documentan: [el subconjunto de OCL](../mda/ocl.md) con su EBNF, su cobertura y sus desviaciones,
   y [las transformaciones](../mda/qvt-pim-psm.md) como relaciones QVT‑Relations. Cada relación nombra la función que la
   implementa, y una prueba comprueba que exista. La tabla completa está en [conformidad-omg.md](../mda/conformidad-omg.md).

### Por qué no la pila de Eclipse (QVTo, Acceleo)

- **Rompe la garantía del OE1.** Los LLM generan JSON que respeta un JSON Schema por construcción (salida estructurada), y
  el Micro‑QA de Pydantic verifica la coherencia relacional y da al bucle de autocorrección un mensaje accionable. Un LLM
  que escribiera XMI o Ecore perdería las dos cosas: no hay salida estructurada para XML, y las violaciones de OCL de EMF no
  dicen cómo repararlas.
- **El costo no cabe en el calendario.** Reescribir metamodelos, transformación, plantillas y pruebas (1186 en M4) en QVTo
  y Acceleo son meses, con el congelamiento de la arquitectura el 1‑nov.
- **Añade la JVM al despliegue.** QVTo y Acceleo corren en Eclipse o en la JVM. La API, la Macro‑QA y la evaluación son
  Python, y sus resultados (OE2–OE4) se medirían sobre otra implementación.
- **El estándar no exige el motor.** MDA define modelos, metamodelos y transformaciones, no herramientas. Los artefactos
  que se intercambian (`.ecore` y `.xmi`) son conformes y se abren en Eclipse. La transformación queda especificada en QVT
  y verificada por pruebas.

## Consecuencias

- **Conformidad comprobable.** Los `.ecore` y `.xmi` se abren en Eclipse EMF (pasos en
  [conformidad-omg.md](../mda/conformidad-omg.md#comprobación-manual-en-eclipse-emf-opcional)). El viaje JSON → XMI → JSON
  se prueba sobre los fixtures y sobre todas las corridas de la regresión de M4.
- **Una sola fuente.** Un cambio de esquema regenera el metamodelo y no hay dos definiciones que mantener. El precio es que
  la derivación tiene límites: Ecore no redefine propiedades, de modo que un esquema que las redefina, como
  `ModeloNegocio.historias_usuario`, no está en el metamodelo. Por eso solo se exportan los artefactos aprobados (CIM, PIM
  y PSM), no las salidas intermedias del LLM.
- **La transformación sigue en Python.** QVT queda como especificación, no como ejecución: la correspondencia
  relación ↔ función se mantiene a mano, y la prueba solo garantiza que la función nombrada exista.
- **Desviaciones de OCL explícitas.** El literal de enumeración se escribe como texto, `fecha = mes` es una extensión y
  `@pre` va solo sobre navegaciones. Están listadas en [ocl.md](../mda/ocl.md#3-desviaciones-respecto-de-ocl-24).
- **Sin efecto en las métricas.** La capa es aditiva: el código generado es el mismo. Se verificó regenerando sin tokens
  el código de las 16 corridas de M4 que tienen código.
