"""Vista previa de prompts con las entradas congeladas v3 (M6c): los 8 agentes."""

from __future__ import annotations

import pytest

from agents.prompts import AGENTES, piezas_genericas
from schemas.state import LayerName
from services.vista_previa_prompts import EntradaNoDisponible, VERSION_ENTRADAS, generar


@pytest.mark.parametrize("agente", AGENTES, ids=[a.value for a in AGENTES])
def test_cada_agente_se_previsualiza_con_la_entrada_de_su_caso(agente: LayerName) -> None:
    vista = generar(agente, piezas_genericas(agente), "facturacion_tienda")
    assert vista.errores == {}, vista.errores
    assert vista.user and vista.tokens_user and vista.tokens_user > 0


def test_la_version_por_defecto_es_la_de_las_entradas_congeladas() -> None:
    assert VERSION_ENTRADAS == "v3"


def test_un_caso_sin_entradas_congeladas_lo_dice() -> None:
    with pytest.raises(EntradaNoDisponible):
        generar(LayerName.PIM, piezas_genericas(LayerName.PIM), "caso_que_no_existe")
