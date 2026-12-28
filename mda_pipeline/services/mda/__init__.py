"""Capa de conformidad con la pila de la OMG (M4b, ADR-043).

El nucleo del pipeline describe sus metamodelos con Pydantic y guarda los modelos en
JSON, porque es lo que los LLM generan y el Micro-QA verifica. Este modulo no cambia
eso: deriva de los mismos esquemas los metamodelos en Ecore (EMOF), exporta cada
modelo en XMI y lo dibuja en UML, de modo que la conformidad con MOF, XMI y UML se
puede comprobar con las herramientas de la OMG y de Eclipse EMF.

- `ecore`: metamodelos `cim`, `pim` y `psm` derivados de Pydantic;
- `xmi`: exportacion e importacion de modelos sobre esos metamodelos;
- `diagramas`: diagramas UML (Mermaid) del PIM y del PSM.
"""
