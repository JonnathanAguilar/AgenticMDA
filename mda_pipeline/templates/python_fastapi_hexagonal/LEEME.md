# Plantillas de la arquitectura hexagonal (FastAPI + PostgreSQL)

Este directorio **hereda** de `templates/python_fastapi/` (ADR-020).

- Una plantilla con el mismo nombre que en `python_fastapi` **sustituye** a la de ese
  directorio. Es el caso de `app/main.py`, del router, de la operación (aquí, un caso
  de uso) y de los `__init__` que enumeran módulos.
- Las demás **se heredan**: la configuración, la base de datos, el modelo ORM, los
  esquemas de las rutas, el DDL, las dependencias y la prueba de humo.
- El nombre de la plantilla describe su **papel**, no su destino. El destino de cada
  archivo lo decide `services/disposicion.py`: por ejemplo, el «servicio» de una
  operación se escribe en `app/application/use_cases/<operación>.py`.

## Árbol generado

```
app/
  main.py                                 composición: incluye los routers de entrada
  core/                                   configuración y motor de base de datos
  domain/
    entities/<entidad>.py                 dataclasses puras, una por tabla
    ports/repositorio.py                  protocolo genérico Repositorio[E]
    ports/unidad_de_trabajo.py            protocolo UnidadDeTrabajo: un repositorio por tabla
  application/
    use_cases/<operación>.py              un caso de uso por operación del PIM (cuerpo del LLM)
  adapters/
    inbound/api/<entidad>.py              routers de FastAPI
    inbound/api/schemas/<entidad>.py      contratos de entrada y salida
    outbound/persistence/models/<tabla>.py          modelos ORM (clase <Entidad>Orm)
    outbound/persistence/repositorio_sqlalchemy.py  adaptador genérico del puerto Repositorio
    outbound/persistence/unidad_de_trabajo.py       adaptador del puerto UnidadDeTrabajo
```

**Regla de dependencia.** `domain/` y `application/` no importan SQLAlchemy, FastAPI,
`app.adapters` ni `app.core.database`. La verifica el Micro-QA del código.
