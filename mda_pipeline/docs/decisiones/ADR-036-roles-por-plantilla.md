# ADR-036 — Roles por plantilla: permisos derivados de los actores del CIM

**Estado:** Aceptado (implementado el 11 de octubre de 2026, fase C5)
**Fecha:** 11 de octubre de 2026
**Origen:** plan de corrección, fase C5; fallas F05 y F09 del
diagnóstico. Patrón P4 del [alcance](../alcance.md).

---

## Contexto

Cada negocio tiene sus propios roles: dueño y cajero, o bodeguero, jefe de compras y gerente. Hasta C4
el LLM los modelaba en el PIM de tres maneras incompatibles con el código generado:

- **Rol como entrada.** `approve_purchase_order(approver_role)`: cualquiera podía declarar el rol que
  quisiera.
- **Operación duplicada por actor.** `register_sale_by_clerk` junto a `register_sale`, porque el CIM
  escribía una historia por actor.
- **Precondición de permiso en texto.** «Solo el jefe de compras puede…», sin OCL, que además impedía
  derivar el cuerpo.

En la regresión de C4, el medio tenía 8 de estos casos y el complejo 6. Eran la principal causa de
rechazos en el complejo.

## Decisión

1. **Los roles son datos, no código.** Cada actor humano del CIM es un rol, y un actor «sistema» no
   inicia sesión. La plantilla es la misma para cualquier negocio, con cualquier número de roles.
2. **La matriz de permisos se deriva sin LLM** (`services/transformaciones/permisos.py`). Una operación
   la puede ejecutar el actor de su historia (`origen_cim`), el de sus `otras_historias` y los
   `otros_actores` de todas ellas. Si una operación no traza a ninguna historia de una persona, queda
   abierta a todos los roles.
3. **El LLM decide solo en el CIM**, que es el punto de decisión del negocio:
   - el actor de cada historia;
   - el campo opcional `otros_actores` (CIM v5).

   El usuario lo revisa en la sección «Quién puede hacer qué» de la vista del CIM y lo ajusta en el
   formulario de la historia o por el chat.
4. **El PIM no modela permisos.** Su Micro-QA rechaza las entradas de rol, las operaciones duplicadas
   por actor y las precondiciones de permiso en texto. El campo `otras_historias` (PIM v9) permite que
   una operación cubra las historias repetidas del CIM sin duplicarse. Así la totalidad se cumple y la
   variabilidad del CIM no se traduce en operaciones duplicadas.
5. **Plantilla de acceso** (`app/core/seguridad.py`, la misma en los dos estilos):
   - tabla `app_usuarios`;
   - `POST /auth/login`, que devuelve un token firmado con HMAC (claves con PBKDF2, sin dependencias
     nuevas);
   - `GET /auth/yo` y `GET /auth/permisos`;
   - la dependencia `requiere("OP-xx")` en cada ruta: 401 sin token, 403 con `tipo: permiso` si el rol
     no puede ejecutar la operación;
   - un usuario de prueba por rol (usuario y clave iguales al rol), configurable en `.env`.
6. **El frontend generado** pide sesión y muestra a cada rol solo sus operaciones.
7. **Macro-QA:**
   - las sondas y la aceptación inician sesión con un rol permitido para cada operación;
   - por cada operación restringida, una sonda negativa con un rol no permitido debe recibir 403.

   Esas sondas negativas van en `DockerReport.permisos` y no en las sondas, para que la tasa real siga
   midiendo las mismas rutas que antes de C5.

## Alternativas consideradas

| Alternativa | Por qué no |
|---|---|
| Que el LLM genere el control de acceso en cada cuerpo | Es lo que fallaba: no determinista y no verificable |
| Roles como entidades del PIM | Mezcla plataforma y dominio, y cada corrida inventaba una entidad `user` distinta |
| Cabecera `X-Rol` sin login | Decisión del usuario: login con token |
| Una historia por actor y una operación por historia | Duplica la API; `otros_actores` y `otras_historias` expresan lo mismo sin duplicar |
| Contar la sonda negativa en la tasa real | Cambiaría el denominador y rompería la comparación con C1–C4 |

## Consecuencias

- **El acceso por roles es determinista y probado:** 401 sin sesión, 403 con un rol sin permiso, y
  `otros_actores` respetado contra SQLite (`tests/test_permisos.py`).
- **Sin personas en el CIM, la app no pide sesión:** lo que generaban las pruebas y las fases anteriores
  sigue igual.
- **Fuera de alcance, como fija `alcance.md`:** proveedores de identidad externos y gestión de usuarios
  desde la app. Los usuarios de prueba sirven para demostrar, no para producción.
