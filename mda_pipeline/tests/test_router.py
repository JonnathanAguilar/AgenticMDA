"""Pruebas del ruteo condicional."""

from __future__ import annotations

import pytest

from config.settings import get_settings
from graph.router import ABORTAR, AVANZAR, REPARAR, route_after_qa
from schemas.state import LayerName, initial_state


def _estado(is_valid: bool, intentos: int, capa: LayerName = LayerName.CIM):
    estado = initial_state("requisitos de prueba")
    estado["current_layer"] = capa
    estado["is_valid"] = is_valid
    estado["attempts"] = {capa.value: intentos}
    return estado


def test_artefacto_valido_avanza() -> None:
    assert route_after_qa(_estado(is_valid=True, intentos=1)) == AVANZAR


def test_artefacto_valido_avanza_aunque_haya_reparado() -> None:
    """Haber reparado no penaliza: lo que decide es la validez final."""
    assert route_after_qa(_estado(is_valid=True, intentos=3)) == AVANZAR


def test_artefacto_invalido_con_intentos_disponibles_repara() -> None:
    assert route_after_qa(_estado(is_valid=False, intentos=1)) == REPARAR


def test_limite_ultimo_intento_disponible_repara() -> None:
    """Con cota 3 y dos intentos consumidos aun queda uno: debe reparar."""
    cota = get_settings().max_self_healing_attempts
    assert route_after_qa(_estado(is_valid=False, intentos=cota - 1)) == REPARAR


def test_limite_cota_agotada_aborta() -> None:
    """Consumida la cota, el flujo debe cortarse: es lo que evita el bucle infinito."""
    cota = get_settings().max_self_healing_attempts
    assert route_after_qa(_estado(is_valid=False, intentos=cota)) == ABORTAR


def test_intentos_por_encima_de_la_cota_abortan() -> None:
    cota = get_settings().max_self_healing_attempts
    assert route_after_qa(_estado(is_valid=False, intentos=cota + 5)) == ABORTAR


@pytest.mark.parametrize("capa", list(LayerName))
def test_la_cota_se_evalua_por_capa(capa: LayerName) -> None:
    """Una capa agotada no debe consumir la cuota de las demas."""
    estado = _estado(is_valid=False, intentos=0, capa=capa)
    # Otra capa agoto su cota; la capa actual no ha consumido ninguno.
    otra = LayerName.PSM if capa is not LayerName.PSM else LayerName.CIM
    estado["attempts"][otra.value] = 99

    assert route_after_qa(estado) == REPARAR


def test_estado_sin_capa_declarada_asume_cim() -> None:
    """Salvaguarda: el router no debe fallar por una clave ausente."""
    estado = initial_state("requisitos de prueba")
    estado.pop("current_layer", None)
    estado["is_valid"] = True

    assert route_after_qa(estado) == AVANZAR
