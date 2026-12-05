# ADR-028 — La reparación corrige la respuesta rechazada en lugar de rehacerla

**Estado:** Aceptado (implementado el 3 de octubre de 2026)
**Fecha:** 3 de octubre de 2026
**Complementa:** ADR-006 (formato de la retroalimentación) y ADR-007 (el bucle como arista cíclica)

---

## Contexto

Tres ejecuciones seguidas del caso `reservas_consultorio` agotaron los tres intentos en
el PIM. Sus rechazos no repetían el mismo error: cada intento corregía el señalado y
traía otro nuevo.

| Ejecución | Intento 1 | Intento 2 | Intento 3 |
|---|---|---|---|
| `run-20261002-230824-089649` | entidad aislada `assistant` | entidad aislada `office_hours` | entidad aislada `assistant` |
| `run-20261003-021253-d01e57` | OCL: rol `alergias` inexistente | OCL: navegación desde `treatment_type_id` | entidad aislada `assistant` |
| `run-20261003-022122-9c7767` | entidad aislada `assistant` | entidad aislada `office_hours` | OCL: `->first()` no admitido |

La causa es el mensaje de reparación. El ADR-006 decidió reenviar la petición original y
el error vigente, pero no la respuesta rechazada. La pieza `reparacion` de los prompts
pide «corregir exclusivamente esos problemas y conservar el resto del contenido que ya
era correcto», y el modelo no tiene ese contenido: genera el PIM entero de nuevo y, con
él, errores distintos. En un artefacto grande como el PIM, la probabilidad de que una
regeneración completa salga limpia es baja, y tres intentos no alcanzan.

La revisión humana ya resolvía esto: cuando el revisor pide regenerar, el código adjunta
el artefacto rechazado a la retroalimentación (`graph/revision.py`). La reparación
automática nunca recibió el mismo trato.

## Decisión

**El reintento de reparación adjunta la respuesta rechazada**, después de los errores, con
la instrucción de corregirla en lugar de rehacerla (`con_candidato_rechazado()` en
`agents/base.py`).

- Se aplica en los dos caminos de reparación, que comparten `build_repair_prompt()`: el
  nodo generador del grafo (`graph/nodes.py`) y el orquestador secuencial del arnés de
  evaluación (`invoke_with_repair`). Así el grafo y los ensayos reparan igual.
- Alcanza a las seis capas de modelo a modelo (REQUISITOS, CIM, PIM, ARQ, PSM, PATRONES),
  las que usan el nodo genérico. CODE y DOCKER tienen fábricas propias: el candidato del
  código es el ensamblaje con las plantillas, no la salida del modelo, igual que en la
  revisión humana.
- Sin candidato (respuesta truncada o ininterpretable) no se adjunta nada.
- La regeneración del revisor no lo duplica: su retroalimentación ya trae el artefacto.
- El texto se compone en el código, como el de la revisión humana, y viaja dentro de
  `retroalimentacion`. Los paquetes de prompts publicados siguen siendo válidos sin
  cambios, y su promesa de «conservar lo correcto» pasa a ser cumplible.
- El JSON va compacto: es para el modelo, y la sangría encarece cada reintento.

## Alternativas consideradas

- **Más intentos.** Subir la cota de 3 no ataca la causa: cada regeneración completa
  vuelve a tirar los dados sobre todo el artefacto.
- **Una variable `anterior` en la pieza `reparacion`.** Dejaría el texto en Atlas
  (ADR-026), pero obligaría a publicar versiones nuevas de los siete paquetes antes de que
  el arreglo surtiera efecto, y las versiones antiguas seguirían reparando a ciegas.
- **Acumular el historial de errores.** El ADR-006 ya lo descartó: infla el contexto con
  fallos resueltos sin dar al modelo lo que necesita, que es su propia respuesta.

## Consecuencias

- Cada reintento cuesta más tokens de entrada: el tamaño del artefacto rechazado. En el
  PIM, del orden de unos miles de tokens por reintento.
- **La tasa de reparación cambia de definición.** Las ejecuciones y los ensayos anteriores
  a este ADR repararon sin ver su respuesta; los posteriores, viéndola. Las cifras de
  reparación (OE2, OE3) no deben mezclarse entre ambos periodos sin indicarlo.
- Se acompaña de un borrador del prompt del PIM (v2) que aclara dos huecos que provocaban
  los errores de la tabla: no todo término del glosario es una entidad, y una entrada de
  tipo referencia no se navega (la entidad se lee con `->any(x | x = id)`; `->first()` no
  existe). El borrador se publica solo tras probarlo.

## Relación con los objetivos

- **OE2 (autocorrección):** la reparación pasa a ser incremental, que es lo que el bucle
  del ADR-007 pretendía.
- **OE3 (fiabilidad y costo por modelo):** cambia el costo de un reintento y la
  probabilidad de que tenga éxito; los resultados deben registrar si se obtuvieron antes o
  después de este ADR.
