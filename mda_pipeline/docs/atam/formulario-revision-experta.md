# Revisión experta de la arquitectura de Agentic MDA (ATAM)

Gracias por participar. Le tomará entre 15 y 20 minutos. Sus respuestas se usan de forma
anónima en el trabajo de titulación «Agentic MDA: Orquestación de LLMs para Generación de
Código Estructurado a partir de Lenguaje Natural» (Universidad de Cuenca).

## Qué es el sistema (lectura de 2 minutos)

Agentic MDA genera una aplicación web (backend Python con FastAPI y PostgreSQL, más un
frontend) a partir de la descripción que el dueño de una pyme hace de su negocio en
lenguaje natural. Sigue la Arquitectura Dirigida por Modelos (MDA) del OMG: la descripción
pasa por una lista de requisitos, un modelo del negocio (CIM), un modelo lógico con
contratos OCL (PIM), un modelo de plataforma (PSM) y, al final, el código. Un modelo de
lenguaje (LLM) escribe cada modelo, pero cada uno se valida contra un metamodelo y unas
reglas deterministas (Micro‑QA) antes de pasar a la capa siguiente; si no cumple, se repara
con la retroalimentación del validador hasta un número máximo de intentos. El PSM y casi
todo el código salen de transformaciones y plantillas deterministas. Al final, la
aplicación se levanta en Docker y se prueba contra los criterios de aceptación del dueño
(Macro‑QA). Una persona puede revisar y aprobar cada capa.

## Datos del evaluador

1. Formación (título más alto y área):
2. Años de experiencia en desarrollo o arquitectura de software:
3. Rol actual:
4. ¿Ha participado antes en una evaluación de arquitectura (ATAM u otra)? Sí / No
5. Experiencia con modelos de lenguaje para generar código: Ninguna / Básica / Frecuente

## Escenarios de calidad

Para cada escenario marque:
- **Importancia** para un sistema como este: Alta (A), Media (M) o Baja (B).
- **Dificultad** de lograrlo con la arquitectura descrita: Alta (A), Media (M) o Baja (B).
- **¿La arquitectura lo atiende?** Sí / Parcialmente / No / No sé.
- Comentario opcional (riesgo que vea, algo que falte).

| ID | Atributo (ISO/IEC 25010) | Escenario | Importancia | Dificultad | ¿Lo atiende? | Comentario |
|---|---|---|---|---|---|---|
| ESC-01 | Adecuación funcional, corrección | Un modelo generado inválido se rechaza antes de pasar a la capa siguiente | | | | |
| ESC-02 | Adecuación funcional, corrección | El bucle de reparación corrige un modelo inválido sin intervención humana | | | | |
| ESC-03 | Fiabilidad, tolerancia a fallos | Si la reparación no converge, la ejecución termina de forma ordenada y dice por qué | | | | |
| ESC-04 | Mantenibilidad, analizabilidad | Un elemento del código se rastrea hasta la historia de usuario que lo pidió | | | | |
| ESC-05 | Adecuación funcional, corrección | Un modelo válido pero semánticamente equivocado no debería atravesar todo el pipeline sin ser detectado | | | | |
| ESC-06 | Mantenibilidad, modificabilidad | El metamodelo admite un requisito que hoy no puede expresar con un cambio acotado | | | | |
| ESC-07 | Mantenibilidad, capacidad de prueba | Una medición se repite con exactamente la misma entrada | | | | |
| ESC-08 | Eficiencia, uso de recursos | El costo por artefacto válido es conocido y comparable entre modelos de lenguaje | | | | |
| ESC-09 | Mantenibilidad, analizabilidad | Una ejecución se sigue en vivo y se audita después | | | | |
| ESC-10 | Fiabilidad, tolerancia a fallos | Si el sistema generado no construye o no arranca, se detecta y se informa | | | | |
| ESC-11 | Flexibilidad, adaptabilidad | El sistema puede generar para otra pila tecnológica | | | | |
| ESC-12 | Mantenibilidad, analizabilidad | Un defecto se atribuye a la capa donde se originó | | | | |
| ESC-13 | Compatibilidad, coexistencia | Dos ejecuciones simultáneas comparten recursos sin interferirse | | | | |

## Preguntas abiertas

6. ¿Qué escenario de calidad importante falta para un sistema de este tipo?
7. Revisión humana: el sistema permite que una persona apruebe o corrija cada modelo
   antes de seguir. ¿Le parece necesaria, prescindible o insuficiente para el escenario
   ESC‑05? ¿Por qué?
8. ¿Ve algún riesgo arquitectónico mayor (algo que comprometa la calidad del código
   generado) que no esté cubierto?

Fecha: ____ Firma o nombre (opcional, no se publica): ____

---
Nota para el autor (no enviar): la prioridad del autor está en la Tabla del árbol de utilidad
del Cap. 4 (pares importancia‑dificultad). Con dos evaluadores, informar acuerdo por
escenario (coinciden / difieren en un nivel / difieren en dos) y el kappa ponderado de
importancia frente al autor; los comentarios alimentan riesgos y no‑riesgos.
