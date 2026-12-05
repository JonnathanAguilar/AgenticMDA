# ADR-054 — Personas en el PIM, cuentas en la plataforma

**Estado:** Aceptado (implementado el 21 de octubre de 2026, antes del congelamiento)
**Fecha:** 21 de octubre de 2026
**Origen:** revisión del inicio de sesión después del lote M6/M6hex. Dos sistemas de usuarios convivían en la app
generada y solo uno servía para entrar.
**Amplía:** [ADR-051](ADR-051-dueno-de-la-instancia.md) (dueño de la instancia) y
[ADR-053](ADR-053-responsable-implicito.md) (responsable implícito).

---

## Contexto

La app generada tiene su propio acceso: la tabla `app_usuarios`, con la clave cifrada (bcrypt), el inicio de sesión
y el token. En demostración se siembra un usuario por rol, con usuario y clave iguales al rol.

Al mismo tiempo, el LLM del PIM modelaba sus propios usuarios:

- un `user` o `staff_member` con `password`, que en la tienda de mascotas se guardaba **en texto plano**;
- operaciones `create_user`, `authenticate_user` o `authenticate_staff_member`.

Ese usuario no servía para entrar: el inicio de sesión es el de la plataforma. Quedaba como una tabla más, con
contraseñas visibles en los listados y una operación de «autenticar» que no autenticaba nada. Además, sin usuarios
de prueba no había cómo crear la primera cuenta, y nadie podía crear las demás desde la app.

## Decisión

1. **El PIM modela personas, no cuentas.**
   - Nueva regla del Micro‑QA del PIM: `_sin_credenciales`.
   - Rechaza los atributos y las entradas de credenciales: `password`, `passcode`, `pin`, `secret`, `clave`,
     `password_hash`, `api_key`, `access_token` y semejantes.
   - Rechaza las operaciones de inicio o cierre de sesión: `login`, `logout`, `sign_in`, `authenticate` y semejantes.
   - Deja pasar a la persona sin credenciales: `full_name`, `username`, `active`.
   - `token` solo cuenta como credencial (`access_token`, `auth_token`, `token`). El `token_number` de un turno es
     del negocio.
   - El mensaje explica que el acceso ya lo da la plataforma. Si la historia era «crear usuarios», la formaliza el
     alta de la persona.
2. **Las cuentas se gestionan desde la app generada.**
   - **Administrador:** el rol con más operaciones (`Permisos.administrador`).
     - Se prefieren los roles que no son dueños de su registro (M6g).
     - Si todos lo son, se elige entre todos; un empate lo gana el primero en el orden del CIM.
   - **Lo que hace el administrador** (`GET/POST /auth/cuentas` y `PATCH /auth/cuentas/{usuario}`, vista «Cuentas»):
     - crea cuentas con su rol y su clave inicial;
     - cambia el rol;
     - desactiva y reactiva cuentas;
     - restablece claves.
   - **Lo que no puede hacer:** desactivarse ni quitarse su propio rol.
   - **Columna nueva:** `app_usuarios.activa`. Una cuenta desactivada recibe 401 con «La cuenta está desactivada».
   - **La clave propia:** cada usuario la cambia en `POST /auth/clave`, vista «Mi clave». Se pide la clave actual.
   - **Reglas de las claves:**
     - mínimo 6 caracteres;
     - se guardan cifradas;
     - nadie puede verlas.
   - **Cuentas de dueños de su registro:** el usuario de una cuenta con ese rol (M6g) debe ser la clave natural de su
     fila, para que la sesión la encuentre.
3. **El primer ingreso es seguro.**
   - Con `USUARIOS_DE_PRUEBA=false` y la base sin cuentas, la primera visita muestra «Crear mi cuenta y entrar»
     (`POST /auth/primer-ingreso`).
   - Esa cuenta es del administrador.
   - Si ya hay cuentas o la app está en demostración, el endpoint responde 409.
   - `GET /auth/estado` le dice al frontend en qué caso está.
4. **Los usuarios de prueba solo existen en demostración, y la pantalla lo dice.** El recuadro «Modo demostración»
   con un botón por rol aparece solo cuando `demostracion` es verdadero. El README y `env.example` explican el uso
   real.

Queda fuera, como mejora posterior al congelamiento: crear las cuentas con los nombres que el cliente da en su
prompt, con claves temporales aleatorias.

## Calibración de la regla

| PIM revisados | Marcados | De M5b5 (entradas v3 del OE3) | Falsos positivos encontrados |
|---|---|---|---|
| 151 (todas las regresiones guardadas) | 28 | 3 | ninguno |

Marcados por fase:

| Fase | M5 | M5b | M5b3 | M5b3r | M5b4 | M5b5 | M6 | M6hex |
|---|---|---|---|---|---|---|---|---|
| PIM marcados | 8 | 2 | 4 | 1 | 2 | 3 | 4 | 4 |

Restringir `token` a sus formas de credencial no cambió ninguno de los 28.

## Consecuencias

- **Los PIM afectados ya no superan el Micro‑QA.**
  - Cuatro de los seis PIM de M6 cambian: Kárdex, Mascotas, Farmacia y el `authenticate_staff_member` del Complejo.
  - Tres de las entradas v3 también cambian.
  - El agente PIM quita las credenciales en su reparación; puede costar un intento más de la capa.
- **La regresión M6v2 debe correr con esta regla** antes de congelar las entradas v4 del OE3.
- **La Macro‑QA no cambia de fondo.** Sigue entrando con los usuarios de prueba. Para los roles dueños de su registro
  activa su cuenta con una clave de al menos 6 caracteres (`qa-<rol>`).
- **Pruebas:**
  - `tests/test_cuentas.py`: el administrador elegido y el flujo completo contra SQLite sin usuarios de prueba.
  - `tests/test_sin_credenciales.py`: la regla y el PIM real del Complejo.
  - `frontend_base/src/lib/cuentas.test.ts`.
  - Se ajustaron `tests/test_responsable_implicito.py` (el PIM corregido ya no tiene OP‑14) y el DDL de
    `tests/test_permisos.py`.
