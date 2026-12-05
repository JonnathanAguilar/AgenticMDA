# ADR-052 — Catálogo cerrado de patrones de diseño: criterio de admisión y los 22 patrones clásicos

**Estado:** Aceptado (documenta y amplía la decisión vigente; no cambia código)
**Fecha:** 20 de octubre de 2026
**Amplía:** [ADR-020](ADR-020-arquitectura-y-patrones-recomendados.md) (catálogo de patrones) y
[ADR-031](ADR-031-validacion-semantica.md) (Strategy restringido).
**Origen:** pregunta del autor del 20‑oct: «¿por qué usamos solo Strategy? ¿Por qué no hacemos que el LLM decida qué
patrón usar entre todos los que hay?», con el catálogo de [refactoring.guru](https://refactoring.guru/es/design-patterns)
como referencia.

---

## Contexto

En la reunión 01 los tutores pidieron que los patrones de diseño formen parte de la transformación, que el LLM los
**recomiende** según los requisitos y que el usuario **valide y elija**. En la reunión 02 precisaron que la IA y los
agentes deben reservarse «estrictamente para tareas de toma de decisiones y razonamiento», y que lo demás sea
determinista.

El catálogo de referencia tiene **22 patrones clásicos** (Gamma, Helm, Johnson y Vlissides, 1994), agrupados por su
propósito:

- 5 creacionales;
- 7 estructurales;
- 10 de comportamiento.

El pipeline usa hoy:

- los patrones estructurales que trae el estilo arquitectónico (ADR-020): Service Layer en por capas; puertos y
  adaptadores, Repository y Unit of Work en hexagonal;
- Strategy, decidido por regla de cálculo y restringido desde R2‑F3b (ADR-031).

**La evidencia de dejar elegir al LLM con pocas restricciones.** Antes de ADR-031, el agente aplicaba Strategy a reglas
que no lo justificaban. «La duración depende del tipo de tratamiento» es un dato, no un algoritmo. Esas estrategias
arrastraban hasta 7 operaciones al agente de código, porque una operación con Strategy no se deriva sin LLM, y los
errores 500 de esas ejecuciones estaban en esos cuerpos.

En la base de ejecuciones, el 20‑oct:

- 29 ejecuciones tienen decisión de patrones;
- 11 aplicaron Strategy, todas entre el 2 y el 10‑oct;
- las 12 posteriores al 11‑oct no aplicaron ninguna y descartaron cada regla con su motivo. Por ejemplo: «la existencia
  es una resta fija (entradas menos salidas) y los requisitos no dicen que esa fórmula vaya a cambiar».

Es el riesgo que la propia referencia señala en su
[crítica de los patrones](https://refactoring.guru/es/design-patterns/criticism):

- «Si lo único que tienes es un martillo, todo te parecerá un clavo»;
- usar patrones sin justificación empeora el código;
- varios patrones son «parches para lenguajes débiles»: Strategy, en un lenguaje moderno, puede ser una simple función.

## Decisión

### 1. Criterio de admisión: un patrón entra al catálogo solo si cumple las tres condiciones

| Condición | Qué exige | Strategy hoy |
|---|---|---|
| **Disparador en el modelo** | Un elemento del CIM o del PIM que justifica el patrón y que el Micro‑QA puede comprobar | Una regla de tipo `calculo` con al menos dos variantes y una cita literal del CIM de que cambia (ADR-031) |
| **Realización por plantilla** | El M2T genera la estructura del patrón en los dos estilos; el LLM escribe, como mucho, el cuerpo que no se deriva | `app/politicas/<regla>.py` con `politica_vigente`; las operaciones la importan |
| **Verificación** | El Micro‑QA comprueba la decisión contra el modelo y la Macro‑QA prueba el resultado | Micro‑QA de PATRONES (variantes, cita, operaciones que tocan los términos) y del CODE (la política no depende de infraestructura en hexagonal); sondas y oráculo sobre las operaciones |

Un patrón sin disparador en el modelo no se puede justificar ni trazar. Sin plantilla, lo escribiría el LLM, y el código
dejaría de salir solo del PSM (M1, [ADR-039](ADR-039-mda-estricto.md)). Sin verificación, no se sabría si funciona.

### 2. El LLM recomienda dentro del catálogo; no propone patrones fuera de él

Es la misma división que en el resto del pipeline (regla MDA + LLM):

- el agente razona sobre el lenguaje natural del CIM para decidir **si** el disparador se cumple, por ejemplo si el
  negocio dice que la regla cambia;
- la estructura la generan las plantillas;
- el usuario confirma en la revisión.

### 3. Clasificación de los 22 patrones en este dominio

El dominio es el de aplicaciones de gestión comercial para PYMEs ([alcance](../alcance.md)), con FastAPI, SQLAlchemy y
PostgreSQL, en Python.

**Creacionales**

| Patrón | Situación | Por qué |
|---|---|---|
| Factory Method | Presente en la biblioteca, no se decide | `SessionLocal` (`sessionmaker`) fabrica las sesiones del ORM. No hay jerarquía de creadores que generar |
| Abstract Factory | Sin disparador | Una sola familia de productos: una pila y un motor de base de datos por proyecto (ADR-009) |
| Builder | Sin disparador | La construcción compleja del dominio, el alta con líneas (cabecera–detalle), ya la deriva el motor sin LLM |
| Prototype | Sin disparador | Nada en el modelo pide clonar objetos |
| Singleton | Presente por el lenguaje, no se decide | `settings` y `engine` son objetos de módulo, la forma idiomática en Python |

**Estructurales**

| Patrón | Situación | Por qué |
|---|---|---|
| Adapter | Lo trae el estilo hexagonal | Adaptadores de salida (`RepositorioSqlAlchemy`, unidad de trabajo) que implementan los puertos del dominio |
| Bridge | Sin disparador | No hay dos jerarquías (abstracción e implementación) que varíen por separado |
| Composite | Sin disparador en el corpus | Pediría estructuras recursivas, como categorías con categoría padre, que los casos no tienen |
| Decorator | Presente por el lenguaje, no se decide | Los decoradores de Python en las rutas (`@router.post`) y sus dependencias. No es la estructura de objetos de GoF |
| Facade | Lo trae el estilo | La capa de servicios (por capas) y los casos de uso (hexagonal) son la fachada de cada operación |
| Flyweight | Sin disparador | No hay presión de memoria por muchos objetos repetidos |
| Proxy | Sin disparador | Acceso remoto, carga diferida o control de acceso por objeto no forman parte del modelo. El control de acceso se resuelve por ruta |

**De comportamiento**

| Patrón | Situación | Por qué |
|---|---|---|
| Chain of Responsibility | Presente en el framework, no se decide | La cadena de middleware de Starlette. La bitácora de las tácticas (M6d, [ADR-048](ADR-048-rnf-a-tacticas.md)) se instala como un eslabón |
| Command | No se usa | Cada operación es una función de servicio o de caso de uso, no un objeto comando. Deshacer o encolar operaciones queda fuera del alcance |
| Iterator | Presente por el lenguaje | Los iterables de Python |
| Mediator | Sin disparador | Las operaciones no coordinan componentes entre sí: cada una es una transacción |
| Memento | Sin disparador | «Deshacer» no está en el alcance |
| Observer | Sin disparador hoy | Los efectos de una operación, como descontar existencias al vender, el motor los resuelve en la misma transacción desde el OCL. Desacoplarlos agregaría estados intermedios, y los avisos a terceros son integraciones externas fuera del alcance |
| State | **Candidato**, no implementado | Tiene un disparador natural en el PIM actual: un atributo de enumeración que hace de estado, operaciones `accion` con precondición sobre él y las rutas de cambio de estado `/{id}/<verbo>` (M6a, [ADR-046](ADR-046-reglas-del-gimnasio-y-alcance-del-negocio.md)). Ver la decisión 4 |
| Strategy | **En el catálogo** | Ver la decisión 1. Su forma generada, una función `politica_vigente` intercambiable, es la idiomática en Python que menciona la crítica de la referencia |
| Template Method | Sin disparador | Las variaciones de un algoritmo con pasos fijos ya se cubren con Strategy o con la derivación por naturaleza de la operación |
| Visitor | Sin disparador | No hay una estructura de objetos heterogénea que recorrer con operaciones nuevas |

**Resumen**

| Situación | Patrones |
|---|---|
| En el catálogo, decididos por el agente | 1 (Strategy) |
| Traídos por el estilo arquitectónico | Facade, Adapter, más Repository y Unit of Work, que no son de GoF |
| Presentes por el lenguaje o el framework | 5 (Factory Method, Singleton, Decorator, Chain of Responsibility, Iterator) |
| Candidato | 1 (State) |
| Sin disparador en este dominio | 13 |

### 4. Siguiente candidato: State, después del congelamiento

- **Disparador:** una entidad con un atributo de enumeración que cambia por operaciones de tipo `accion`, cada una con
  precondición sobre su valor (por ejemplo, la factura `emitida` que se `anula`).
- **Realización:** una tabla de transiciones generada desde el PIM, sin LLM, que la plantilla consulta antes de cada
  cambio de estado.
- **Verificación:** sondas de transición inválida, que deben responder 409 o 422.

No entra antes del 23‑oct. Cada patrón nuevo pide campo en el metamodelo, plantillas en los dos estilos, M2T, Micro‑QA,
oráculo, vista en la UI y pruebas. Es más o menos una fase.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Catálogo abierto: el LLM elige entre los 22** | Rompe las tres condiciones. La estructura la decidiría y la escribiría el modelo, sin plantilla (contra M1); no habría disparador que citar ni verificación. El 2–10‑oct mostró el efecto: patrones donde no hacían falta, más cuerpos al LLM y errores 500 en ellos. Además, metería variabilidad en lo que miden el OE3 y el OE4 |
| **Ampliar el catálogo ahora con State u Observer** | El congelamiento del backend es el 23‑oct. Una fase nueva antes de la regresión de verificación arriesga los objetivos medidos |
| **Quitar la capa PATRONES** | Lo pidieron los tutores (reunión 01). Restringida, no agrega costo de calidad y deja registro de cada regla descartada con su motivo, que es parte de la explicación al usuario |

## Consecuencias

**Favorables.**

- La selección de patrones queda justificada y trazable: cada patrón está dentro, lo pone el estilo o el lenguaje, o
  tiene un motivo para no estar. Ninguno queda fuera por omisión.
- Se conserva la regla MDA + LLM: el agente decide, las plantillas construyen y el Micro‑QA verifica.

**Adversas o límites.**

- Strategy no se ejercita en la evaluación: ningún caso del corpus declara reglas de cálculo variables (el IVA 0/15 % es
  un hueco de la [matriz de variantes](../matriz_variantes.md)). Además, la regresión y el OE3 corren sin la capa
  PATRONES.
- Cuando se aplica, la operación y el cuerpo de la política los escribe el LLM. Derivar la política desde el OCL de la
  regla, como ya se hace con las operaciones, queda como trabajo futuro.

## Referencias

- Gamma, E., Helm, R., Johnson, R. y Vlissides, J. (1994). *Design Patterns: Elements of Reusable Object‑Oriented
  Software*. Addison‑Wesley.
- Refactoring.Guru. *Patrones de diseño*. https://refactoring.guru/es/design-patterns (consultado el 20‑oct‑2026).
- Refactoring.Guru. *Crítica de los patrones*. https://refactoring.guru/es/design-patterns/criticism (consultado el
  20‑oct‑2026).
