# ADR-037 — Contratos cumplibles, informes derivados y carpeta de proyectos

**Estado:** Aceptado (implementado el 11 de octubre de 2026, fase C7)
**Fecha:** 11 de octubre de 2026
**Origen:** plan de corrección, fase C7; fallas F04, F06, F10 y F11 del
diagnóstico.

---

## Contexto

Desde C2, casi todos los 5xx venían de informes con cuerpos del LLM que devolvían algo que su esquema no aceptaba.
La causa estaba aguas arriba: el PIM prometía campos que no sabía calcular. Por ejemplo, `top_products` era un
campo de texto que en realidad debía ser una lista, y `report_month` era un período que ninguna condición usaba.
El CODE no podía cumplir esos contratos, y la Macro-QA veía el resultado como 500.

## Decisión

1. **El Micro-QA del PIM rechaza los contratos que el código no puede cumplir**, con el CIM en el contexto (es
   decir, en el pipeline). Las operaciones escritas solo en texto (PIM anteriores a OCL) quedan fuera. Reglas:
   - naturaleza obligatoria, y colección justo en los listados (F04);
   - entradas de consultas y listados usadas en el OCL;
   - campos del resultado obtenibles;
   - precondición de stock cuando se resta a un atributo con mínimo (F10).
2. **El compilador deriva los informes globales** (suma y conteo con filtros) y los campos de un listado que vienen
   de la entidad o de una relacionada (F11).
3. **Carpeta de proyectos en lugar del zip.** Lo decidió el usuario: cada proyecto generado queda en
   `mda_proyectos/<dominio>-<id>`, con su `docker-compose.yml` autónomo y su `LEEME.md`. La carpeta de trabajo de
   la Macro-QA (`generated/<run_id>`) sigue aparte.

## Consecuencias

- Un PIM incompleto vuelve a su capa con un mensaje que dice qué falta, en lugar de producir un 500 en Docker.
  Puede costar un intento más en el PIM, pero el CODE ya no se agota por esos contratos.
- `PIM-S02b` deja de ser una mutación semántica: ahora la detecta el Micro-QA.
- El usuario tiene cada proyecto listo para `docker compose up --build`, sin pasar por el pipeline.
