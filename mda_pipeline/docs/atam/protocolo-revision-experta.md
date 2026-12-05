# Protocolo de la revisión experta del ATAM

Guía para entender, explicar y defender la revisión experta de la arquitectura (OE1, Cap. 4).
Documentos relacionados: el formulario que se envía (`formulario-revision-experta.md`, en esta
misma carpeta), el árbol de utilidad del autor (Tabla `tab:arbol_utilidad` del Cap. 4) y los
enfoques arquitectónicos EA‑1 a EA‑10 (Tabla `tab:enfoques`).

---

## 1. Qué es el ATAM original y qué parte se adaptó

ATAM (Architecture Tradeoff Analysis Method, Kazman, Klein y Clements, SEI 2000) evalúa una
arquitectura respondiendo una pregunta: **¿las decisiones de diseño satisfacen los atributos de
calidad que más importan, y qué se sacrifica a cambio?** No mide código ni rendimiento; razona
sobre decisiones.

En su forma completa son 9 pasos en sesiones con un equipo evaluador y varias partes interesadas
(clientes, usuarios, desarrolladores, operadores):

| Paso | Qué se hace | Cómo se hizo en la tesis |
|---|---|---|
| 1 | Presentar el método | No aplica (no hay sesión grupal) |
| 2 | Presentar los objetivos de negocio | Sección «objeto de diseño» del Cap. 4 |
| 3 | Presentar la arquitectura | Cap. 4 completo |
| 4 | Identificar los enfoques arquitectónicos | Tabla EA‑1 a EA‑10 |
| 5 | Construir el árbol de utilidad (escenarios priorizados) | **Priorización del autor + revisión experta** |
| 6 | Analizar los enfoques contra los escenarios | Hecho por el autor con evidencia |
| 7 | Lluvia de ideas y priorización de escenarios con los interesados | **Sustituido por la revisión experta** |
| 8 | Repetir el análisis con los escenarios nuevos | Sobre la plataforma congelada |
| 9 | Presentar resultados: riesgos, no‑riesgos, puntos de sensibilidad, compromisos | Cap. 4 |

**El problema que resuelve la revisión experta:** en una tesis individual, el autor diseña la
arquitectura, elige los escenarios, los prioriza y los evalúa. Eso es un sesgo de autoevaluación
evidente. La revisión experta introduce **miradas externas e independientes** en los pasos 5 y 7,
que son justamente los pasos donde el ATAM original depende de otras personas.

Conceptos que conviene manejar al explicar:

- **Escenario de calidad:** una situación concreta y verificable, por ejemplo «un modelo inválido
  se rechaza antes de pasar a la capa siguiente». En la tesis cada uno tiene 6 partes (fuente,
  estímulo, artefacto, entorno, respuesta, medida de respuesta); en el formulario va resumido en
  una frase.
- **Árbol de utilidad:** característica de calidad (ISO/IEC 25010) → subcaracterística →
  escenario, cada escenario con un par **(importancia, dificultad)**. Los pares (A, A) son los que
  más atención merecen.
- **Riesgo / no‑riesgo:** una decisión que puede comprometer un escenario importante / una
  decisión que lo resuelve de forma adecuada.
- **Punto de sensibilidad:** una decisión de la que depende fuertemente un atributo (ej. el tope
  de tres reintentos afecta corrección y costo).
- **Compromiso (tradeoff):** una decisión que es punto de sensibilidad de dos atributos en
  direcciones opuestas (más reintentos ⇒ más corrección pero más costo).

---

## 2. ¿Está bien con solo dos revisores?

### Respuesta corta

**Es defendible, pero es el mínimo y debe declararse como limitación.** Dos revisores sirven para
el propósito que tiene la revisión en esta tesis (contrastar la priorización del autor y reducir
su sesgo), no para generalizar ni para obtener una medida estadística robusta.

### En qué se basó la decisión (honestamente)

1. **Fue una decisión práctica del plan R4 (fase F9)**: «Validación ATAM con 2 ingenieros
   externos (no tutores)», por el tiempo disponible antes de la entrega del 15‑nov. **No hay una
   cita que diga que dos es el número correcto**, y no conviene afirmarlo.
2. **El argumento metodológico que sí la sostiene** (y es el que está en el Cap. 4):
   - El ATAM está pensado para grupos que una tesis individual no puede reunir; las
     organizaciones adaptan las revisiones de arquitectura a sus recursos con formatos más
     ligeros que el método completo (Babar y Gorton, 2009, *Software Architecture Review: The
     State of Practice*, IEEE Computer). Esa es la cita que justifica **la variante ligera**.
   - El objetivo no es estimar la opinión de «los arquitectos en general», sino comprobar si
     personas ajenas al trabajo coinciden con la priorización del autor y detectar riesgos que él
     no vio. Para eso, cada revisor independiente aporta información aunque sean pocos.
   - Con dos evaluadores se puede usar el **kappa de Cohen**, que está definido justamente para
     dos calificadores (Cohen, 1968, kappa ponderado). Con tres o más habría que usar otro
     estadístico (Fleiss o Krippendorff).

### Lo que un tribunal podría objetar, y cómo responder

| Objeción | Respuesta |
|---|---|
| «Dos es muy poco» | Es cierto que es el mínimo. En validación de contenido por expertos suele recomendarse al menos tres (p. ej. Lynn, 1986, *Nursing Research*; **cita por verificar, no está en la bibliografía**). Por eso se presenta como revisión de contraste y no como validación concluyente, y se declara en amenazas a la validez. |
| «Si discrepan, ¿quién gana?» | Nadie «gana». La discrepancia es un hallazgo: se reporta por escenario y se discute. Si ambos marcan un escenario como no atendido, se trata como riesgo. |
| «¿Kappa con 13 escenarios es fiable?» | Es frágil: con 13 ítems y tres niveles, un solo desacuerdo mueve mucho el valor y el intervalo es amplio; además el kappa puede salir bajo aunque el acuerdo bruto sea alto cuando casi todo cae en «Alta» (paradoja de Feinstein y Cicchetti, 1990, ya en la bibliografía). Por eso el resultado principal es el **acuerdo por escenario**, y el kappa se reporta como complemento. |
| «¿Por qué no los tutores?» | Porque participaron en el diseño y la dirección; no son independientes. |

### Recomendación

- Si puedes conseguir **un tercer ingeniero** sin retrasar la entrega, hazlo: pasa de «mínimo» a
  «práctica recomendada» y permite ver si un desacuerdo es aislado. Con tres, reporta acuerdo por
  escenario (mayoría) y, si quieres un estadístico, el kappa de Fleiss.
- Si se quedan en dos, está bien; solo asegúrate de que en el Cap. 4 (amenazas) diga que el número
  de revisores es reducido y que sus calificaciones contrastan, no validan estadísticamente.

---

## 3. Quiénes deben ser los revisores

Criterios para elegirlos (y para describirlos en el manuscrito, de forma anónima):

- **Ajenos al trabajo y a su dirección:** no tutores, no coautores, idealmente que no hayan visto
  el sistema antes.
- **Experiencia en desarrollo o arquitectura de software**, preferiblemente ≥ 3 años
  (el formulario pregunta los años; el umbral lo decides tú, pero dilo en el texto).
- Deseable: haber diseñado o revisado arquitecturas, o conocer MDA o generación de código con LLM.
  No es indispensable; el formulario registra ese nivel para interpretarlo.
- Que los dos sean **distintos entre sí** en algo (empresa, rol) ayuda a que el contraste aporte.

---

## 4. Qué se les envía

1. **El formulario** (`formulario-revision-experta.md`), sin la «Nota para el autor» del final
   (esa nota no se envía).
2. **Material mínimo para que puedan juzgar si la arquitectura «atiende» cada escenario.** El
   formulario solo trae una descripción de 2 minutos; con eso pueden juzgar importancia, pero la
   pregunta «¿la arquitectura lo atiende?» queda casi a ciegas. Recomendación: adjuntar
   - la figura del pipeline / grafo de capas del Cap. 4, y
   - la tabla de enfoques EA‑1 a EA‑10 (una página).

   Si no lo adjuntas, interpreta la columna «¿Lo atiende?» con cuidado y dilo en el texto.
3. **Lo que NO se les envía:** tu árbol de utilidad con tus pares (importancia, dificultad), ni
   tus resultados del análisis de escenarios. Si los ven, copian tu priorización y el contraste
   pierde valor (sesgo de anclaje). Es una revisión **a ciegas** respecto de la opinión del autor.

---

## 5. Qué deben calificar y cómo (lo que les explicas)

Para **cada uno de los 13 escenarios** marcan tres cosas y, si quieren, un comentario:

### a) Importancia: Alta / Media / Baja

> «¿Qué tan importante es que un sistema como este cumpla este escenario? Piénsalo como si fueras
> responsable de que el código generado sea correcto y confiable para una pyme.»

- **Alta:** si no se cumple, el sistema no sirve o pierde su razón de ser.
- **Media:** importante, pero el sistema sigue siendo útil sin él.
- **Baja:** deseable; no afecta el propósito principal.

### b) Dificultad: Alta / Media / Baja

> «¿Qué tan difícil es lograr este escenario con la arquitectura descrita?»

- **Alta:** requiere decisiones de diseño delicadas, hay incertidumbre o depende de algo que no se
  controla del todo (por ejemplo, el comportamiento del LLM).
- **Media:** se logra con técnicas conocidas, pero con esfuerzo.
- **Baja:** es directo con la arquitectura descrita.

Aclaración importante: la dificultad **no** es «qué tan bien lo hace este sistema», sino cuánto
cuesta lograrlo en un sistema de este tipo. Eso se pregunta aparte en c).

### c) ¿La arquitectura lo atiende? Sí / Parcialmente / No / No sé

> «Con lo que ves de la arquitectura, ¿hay un mecanismo que se haga cargo de este escenario?»

- «No sé» es una respuesta válida y preferible a adivinar.

### d) Comentario (opcional) y las 3 preguntas abiertas

Ahí está lo más valioso para el paso 9 del ATAM: riesgos que no viste, escenarios que faltan
(pregunta 6), opinión sobre la revisión humana como táctica para ESC‑05 (pregunta 7) y riesgos
mayores no cubiertos (pregunta 8).

### Reglas de la sesión

- **Cada uno responde solo**, sin hablar con el otro revisor ni contigo sobre las respuestas
  (sí puedes aclarar qué significa un término, sin opinar sobre la respuesta).
- Duración estimada: 15 a 20 minutos (25 si leen el material adjunto).
- Respuestas anónimas en la tesis; solo se publica el perfil (formación, años, rol).

---

## 6. Mensaje sugerido para enviarles

> Hola, [nombre]. Estoy cerrando mi trabajo de titulación en la Universidad de Cuenca sobre una
> plataforma que genera aplicaciones web a partir de la descripción de un negocio, siguiendo MDA y
> usando modelos de lenguaje. Para evaluar su arquitectura uso el método ATAM y necesito la
> opinión de ingenieros externos al proyecto.
>
> Te adjunto un formulario corto (15 a 20 minutos) y una página con el esquema de la
> arquitectura. Para cada escenario de calidad te pido marcar qué tan importante es para un
> sistema de este tipo, qué tan difícil es lograrlo y si la arquitectura descrita lo atiende.
> No hay respuestas correctas: me interesa tu criterio. «No sé» es una respuesta válida.
>
> Por favor respóndelo por tu cuenta, sin consultarlo con otras personas. Tus respuestas se
> usan de forma anónima; en el documento solo aparece tu perfil profesional general.
> Si puedes devolverlo hasta el [fecha], me ayudas mucho. ¡Gracias!

---

## 7. Qué hacer con las respuestas

### 7.1 Tabla de acuerdo por escenario (resultado principal)

Codificar Alta = 3, Media = 2, Baja = 1. Para cada escenario, comparar **autor vs. revisor 1,
autor vs. revisor 2 y revisor 1 vs. revisor 2**, en importancia y en dificultad:

- **Coinciden** (diferencia 0)
- **Difieren en un nivel** (A–M o M–B)
- **Difieren en dos niveles** (A–B): estos son los que hay que discutir en el texto.

Resumen que va al manuscrito: «En importancia, los revisores coincidieron con el autor en X de 13
escenarios y difirieron en dos niveles en Y», y lo mismo para dificultad.

### 7.2 Kappa ponderado (complemento)

- Kappa ponderado de Cohen (pesos lineales o cuadráticos; decláralo) entre cada revisor y el
  autor, para importancia. Opcionalmente revisor 1 vs. revisor 2.
- Interpretación orientativa de Landis y Koch (1977): < 0,20 leve; 0,21–0,40 aceptable;
  0,41–0,60 moderado; 0,61–0,80 sustancial; > 0,80 casi perfecto.
- Advertencia que debe acompañarlo: 13 ítems y concentración en «Alta» ⇒ kappa inestable
  (paradoja de Feinstein y Cicchetti). Por eso va **después** del acuerdo por escenario.

### 7.3 Columna «¿Lo atiende?» → riesgos y no‑riesgos

| Respuestas de los dos revisores | Cómo se trata |
|---|---|
| Ambos «Sí» | Refuerza el no‑riesgo que el autor ya identificó |
| Algún «Parcialmente» | Se revisa el comentario; posible punto de sensibilidad |
| Algún «No» | Riesgo candidato: se contrasta con la evidencia del análisis del autor y se reporta |
| Ambos «No» | Riesgo; si el autor lo daba por atendido, se discute explícitamente |
| «No sé» | No cuenta como desacuerdo; se reporta aparte |

### 7.4 Preguntas abiertas

- Escenarios que faltan (P6): listarlos; si alguno es relevante, mencionarlo como trabajo futuro
  o añadirlo al análisis si hay tiempo.
- Revisión humana (P7): sostiene o matiza la táctica de ESC‑05 que ya está en el Cap. 4.
- Riesgos mayores (P8): van a la lista de riesgos del paso 9.

### 7.5 Dónde va en el manuscrito

En el Cap. 4 hay un comentario `% PENDIENTE (revisión experta)` en `subsec:drivers_atam`. Ahí va
una frase con el acuerdo y una tabla corta (o una columna extra en `tab:arbol_utilidad`) con los
pares de los revisores, más los escenarios que marcaron como no atendidos o parciales. En
amenazas a la validez: número reducido de revisores y su carácter de contraste. Sin nombres de
los revisores, sin ids internos (regla del manuscrito).

---

## 8. Cómo explicarlo en una frase (para la defensa)

> «El ATAM está pensado para un grupo de interesados que una tesis individual no tiene; por eso
> el autor priorizó los escenarios y dos ingenieros externos, sin ver esa priorización,
> calificaron de forma independiente la importancia, la dificultad y la cobertura de cada
> escenario. Su función es contrastar el criterio del autor y aportar riesgos que él no vio, no
> producir una validación estadística; por eso se reporta el acuerdo escenario por escenario y se
> declara el número de revisores como limitación.»

---

## Referencias

- Kazman, R., Klein, M. y Clements, P. (2000). *ATAM: Method for Architecture Evaluation*.
  CMU/SEI‑2000‑TR‑004. (en la bibliografía: `kazman_atam_2000`)
- Bass, L., Clements, P. y Kazman, R. (2021). *Software Architecture in Practice*, 4.ª ed.
  Addison‑Wesley. (en la bibliografía)
- Babar, M. A. y Gorton, I. (2009). Software Architecture Review: The State of Practice.
  *Computer*, 42(7), 26–32. (`babar_review_2009`)
- Cohen, J. (1968). Weighted kappa. *Psychological Bulletin*, 70(4), 213–220.
  (`cohen_weighted_1968`)
- Landis, J. R. y Koch, G. G. (1977). The Measurement of Observer Agreement for Categorical
  Data. *Biometrics*, 33(1), 159–174. (`landis_measurement_1977`)
- Feinstein, A. R. y Cicchetti, D. V. (1990). High agreement but low kappa. *Journal of Clinical
  Epidemiology*. (`feinstein_high_1990`)
- ISO/IEC 25010:2023, modelo de calidad del producto. (`iso_25010_2023`)
- Lynn, M. R. (1986). Determination and quantification of content validity. *Nursing Research*,
  35(6), 382–385. **Por verificar; no está en la bibliografía.** Úsala solo si la confirmas y
  quieres apoyar el argumento de «mínimo tres expertos».
