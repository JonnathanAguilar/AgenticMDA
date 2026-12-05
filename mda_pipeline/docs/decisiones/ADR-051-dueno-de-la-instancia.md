# ADR-051 — Dueño de la instancia (P4)

**Estado:** Aceptado (implementado el 19 de octubre de 2026, fase M6g)
**Fecha:** 19 de octubre de 2026
**Origen:** revisión de la corrida del gimnasio (run 99009c, hallazgo 4). `gym_client` podía registrar la entrada de
**cualquier** `client_id`, y HU‑04 dice que el cliente «se identifica»: actúa sobre su propio registro, no elige uno.
El patrón de permisos por rol (P4, [ADR-036](ADR-036-roles-por-plantilla.md)) no tenía «dueño de la instancia».
Decisión del autor del 19‑oct: implementarlo completo antes del congelamiento.

---

## Contexto

Los permisos por rol dicen **qué** operación ejecuta cada rol, pero no **sobre qué** registro. Para el personal
(recepcionista, cajero) eso basta, porque trabaja con los registros de otros. Un rol cuyas personas son ellas mismas
registros del sistema, como el cliente que inicia sesión, debe actuar solo sobre el suyo.

## Decisión

1. **El hecho de negocio va en el CIM.** `Actor.registrado_como` es el término del glosario del que cada persona del
   actor es un registro: el cliente del gimnasio es uno de los `client`. Lo decide el agente CIM, porque es lenguaje
   natural, y el Micro‑QA comprueba que el término existe.
2. **El mecanismo se deriva sin LLM.**
   - Los permisos llevan `duenos` (rol → entidad), y el PIM los recibe en `acceso.duenos`.
   - Regla del PIM `_duenos_identificables`: esa entidad necesita un identificador natural de **un** atributo de texto
     (la cédula, el correo). Con él, cada usuario se liga a su fila.
   - El PSM (`seguridad.duenos`) dice la tabla, la columna con la que se inicia sesión y, para cada operación que el
     rol ejecuta, las entradas que lo referencian (`client_id`).
3. **En el código, la sesión pone la referencia.** En esas rutas, `instancia_de_la_sesion` reemplaza la entrada por el
   id de la fila del usuario, buscada por su identificador natural, cuando quien llama es el dueño. Si su usuario no
   corresponde a ningún registro, responde 403. Para el personal, la ruta usa el valor enviado, como antes.
   `POST /auth/activar` permite que una persona ya registrada por el personal cree su cuenta con su identificador
   natural.
4. **La Macro‑QA lo verifica: sonda del dueño** (`DockerReport.duenos`).
   - Siembra el registro propio del rol, activa su cuenta y entra con ella.
   - En cada operación con entradas de la sesión, el dueño envía una referencia ajena (999999). La sonda es conforme si
     la operación queda sobre su propio registro.
   - Si la app usara el valor enviado, la precondición o la clave foránea lo rechazarían.
   - Va antes del oráculo, para que su fila no cuente en la sonda principal.
   - En la aceptación, el registro del dueño se siembra solo en los escenarios donde un paso lo ejecuta ese rol, y el
     rol se elige como siempre: el primero permitido. Así los conteos de los listados de los demás escenarios no
     cambian, que fue la lección de M5b3.

## Consecuencias

- Gimnasio en Docker: nivel 4, tasa real 1,0, 4 de 4 postcondiciones. `gym_client` envió `client_id=999999` y la
  entrada quedó sobre su registro (`client_id=1`). Los permisos negados siguen con 403.
- Prueba real del agente CIM (deepseek‑flash) sobre el texto del gimnasio: marcó al cliente como `registrado_como:
  client` al primer intento, solo con la descripción del esquema.
- Los casos sin actores registrados no cambian: `duenos` queda vacío y el código generado es el mismo.
- **Límites:**
  - El frontend generado no tiene todavía la pantalla de activación; la API sí.
  - Una entrada que no se llame `<entidad>_id` (p. ej. `member_id` para `client`) no se reconoce.
  - Lo demás que se deduce del rol, como el `identification_mode` del gimnasio, sigue siendo una entrada.
