"""Pruebas de la proyeccion de contexto por capa (gestion de contexto, fase C; R1-F8)."""

from __future__ import annotations

from agents.code_agent import _clases, _punto
from agents.pim_agent import build_user_prompt as pim_prompt
from agents.pim_agent import proyectar_cim
from agents.prompts import AGENTES, juego_generico
from schemas.state import LayerName
from services.m2t_service import puntos_de_extension
from tests.fixtures.artefactos import cim_valido, pim_valido, psm_valido

JUEGO = juego_generico()


def test_el_pim_no_recibe_los_requisitos_no_funcionales() -> None:
    proyectado = proyectar_cim(cim_valido())
    assert "requisitos_no_funcionales" not in proyectado
    assert proyectado["requisitos_funcionales"] == cim_valido()["requisitos_funcionales"]
    assert "RNF-01" not in pim_prompt(cim_valido(), JUEGO[LayerName.PIM])


def test_el_psm_no_tiene_prompts_porque_no_invoca_a_un_modelo() -> None:
    """Desde R2-F2 el PSM se deriva del PIM sin LLM (ADR-029): no hay contexto que proyectar."""
    assert LayerName.PSM not in AGENTES
    assert LayerName.PSM not in JUEGO


def test_cada_operacion_nombra_su_modulo_de_datos() -> None:
    puntos = {p.identificador: p for p in puntos_de_extension(psm_valido(), pim_valido())}
    # register_sale recibe una lista de productos: su modulo son facturas y productos,
    # mas lo que facturas referencia (clientes).
    assert puntos["OP-01"].tablas_relacionadas == ["invoices", "customers", "products"]
    assert puntos["OP-02"].tablas_relacionadas == ["invoices", "customers"]


def test_el_codigo_ve_cada_modelo_una_vez_y_el_modulo_de_cada_operacion() -> None:
    clases = _clases(psm_valido())
    assert [c["tabla"] for c in clases] == [t["nombre"] for t in psm_valido()["tablas"]]
    puntos = [_punto(p) for p in puntos_de_extension(psm_valido(), pim_valido())]
    assert ["invoices", "customers", "products"] in [p["tablas"] for p in puntos]
