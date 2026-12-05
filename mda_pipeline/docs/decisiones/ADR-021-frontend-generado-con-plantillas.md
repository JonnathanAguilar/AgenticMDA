# ADR-021 — Frontend de la aplicación generada con plantillas deterministas

**Estado:** Aceptado (implementado en R1-F6)
**Fecha:** 29 de septiembre de 2026
**Fase:** Reunión 01

> **Nota de implementación (R1-F6).** Se precisó cómo se materializa:
> - **Una app genérica guiada por el modelo** en lugar de páginas por entidad
>   generadas con Jinja2. La app React se compila una vez en el repositorio
>   (`frontend_base/`) y cada sistema recibe su `modelo.json`, deducido del PSM y el
>   PIM. Así se mantiene el determinismo y Docker no necesita node.
> - **nginx con proxy de `/api/`** hacia el servicio. Hay un solo origen, de modo que el
>   backend no necesita CORS.
> - La interfaz ofrece las **operaciones del PIM**, porque la API no es un CRUD
>   genérico.
> - Para que un navegador pueda consultarlas, las rutas GET reciben sus entradas por
>   query.

---

## Contexto

El alcance original generaba solo el servidor: API REST más base de datos en Docker.
En la reunión 01 los tutores pidieron que el resultado sea una **aplicación
funcional**: con plantillas prehechas, el usuario debe poder operar los datos de su
negocio, es decir, crear, listar y editar productos, clientes o citas.

## Decisión

**Primero: React + Vite, servido por nginx como un contenedor más del
`docker-compose`.** El backend generado habilita CORS para ese origen.

**Segundo: el frontend es 100 % determinista.**
- Se renderiza desde el PSM con Jinja2 (`m2t_service.render_frontend`). No se
  invoca a ningún LLM: todo lo necesario ya está en el PSM (tablas, columnas, tipos,
  claves foráneas, rutas y sus esquemas de entrada).
- Cada archivo se marca `origen=plantilla`. Se conserva así el argumento del
  ADR-010: la mayor parte del código no sale del modelo.

**Tercero: la estructura.**
- Una base estática: router, cliente `fetch`, y componentes genéricos de tabla,
  formulario, detalle y menú.
- Por cada entidad: lista, formulario (crear y editar) y detalle.
  - Una columna FK se muestra como `<select>` que carga la entidad destino.
  - Las rutas que no son CRUD (operaciones OP-N) se muestran como acciones con su
    formulario de entrada.

**Cuarto: la Macro-QA verifica el frontend.** El build del frontend debe terminar
bien y un smoke HTTP debe responder 200 en `/` y en una ruta de entidad.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **HTML + HTMX servido por FastAPI** | Más simple, pero acopla la interfaz al backend y se aleja de lo que se entiende hoy por aplicación. |
| **Next.js** | Es la pila de `mda_ui`, pero es más pesado de plantillar y de dockerizar, y la aplicación generada no necesita renderizado en servidor. |
| **Frontend escrito por el LLM** | Reintroduce los problemas que motivan la tesis (código incompleto, nombres olvidados) en una capa que el PSM ya determina por completo. |

## Consecuencias

- El caso de estudio termina en algo que un usuario de PYME puede usar.
- La Macro-QA suma un contenedor y una etapa de build. El tiempo de la capa DOCKER
  crece.
