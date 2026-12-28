"""Comportamiento y prompts del sistema multi-agente.

Modulos previstos por fase:

* `base.py`      - Helpers de prompts, invocacion con reparacion y metricas (Fase 2)
* `requisitos_agent.py` - Lenguaje natural -> requisitos aprobables (ADR-027)
* `cim_agent.py` - Requisitos aprobados -> modelo del negocio (Fase 2, ADR-027)
* `pim_agent.py` - CIM -> entidades logicas y casos de uso (Fase 4)
* (el PSM ya no tiene agente: lo deriva `services/transformaciones/pim_a_psm.py`, ADR-029)
* `code_agent.py`- PSM -> codigo via plantillas M2T (Fase 5)
* `qa_agent.py`  - Micro-QA y Macro-QA (Fases 2 y 6)
"""
