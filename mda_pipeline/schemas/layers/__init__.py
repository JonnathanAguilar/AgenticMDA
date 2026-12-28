"""Validadores de salida estructurada por capa del MDA.

Cada modulo de este paquete define el esquema Pydantic que intercepta la
salida del agente correspondiente (Micro-QA):

* `cim.py` - Glosario, actores e historias de usuario   (Fase 2)
* `pim.py` - Entidades logicas, relaciones y casos de uso (Fase 4)
* `psm.py` - Stack, DDL, rutas de API y estructura fisica (Fase 4)
* `code.py` - Inventario de archivos generados y su procedencia (Fase 5)
* `docker.py` - Informe de la Macro-QA sobre el sistema en ejecucion (Fase 6).
  Unico esquema cuyo artefacto no produce el modelo sino el prototipo.
"""
