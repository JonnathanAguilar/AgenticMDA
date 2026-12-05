"""ADR-061: revision semantica del CIM frente a los requisitos aprobados (con un doble del modelo)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from services.verificacion_cim import verificar_cim

REQUISITOS = {"requisitos_funcionales": [
    {"identificador": "RF-01", "enunciado": "El sistema debe registrar ventas", "criterios_aceptacion": ["x"]},
]}
CIM = {"historias_usuario": [{"identificador": "HU-01", "necesidad": "registrar ventas", "requisitos": ["RF-01"]}],
       "reglas_negocio": []}


class Doble:
    def __init__(self, respuesta: str) -> None:
        self.respuesta = respuesta
        self.pedidos: list[Any] = []

    def invoke(self, mensajes: Any) -> Any:
        self.pedidos.append(mensajes)
        return SimpleNamespace(content=self.respuesta, usage_metadata={"input_tokens": 10, "output_tokens": 2, "total_tokens": 12})


def test_sin_hallazgos_no_rechaza_y_cuenta_los_tokens() -> None:
    rechazo, tokens = verificar_cim(CIM, REQUISITOS, Doble('{"historias": [], "reglas": []}'))
    assert rechazo is None and tokens["total"] == 12


def test_una_historia_incoherente_rechaza_con_su_motivo() -> None:
    doble = Doble('```json\n{"historias": [{"identificador": "HU-01", "motivo": "habla de proveedores"}], "reglas": []}\n```')
    rechazo, _ = verificar_cim(CIM, REQUISITOS, doble)
    assert rechazo and "HU-01" in rechazo and "proveedores" in rechazo
    assert "RF-01" in doble.pedidos[0][1][1]  # recibe los requisitos aprobados


def test_una_respuesta_ilegible_o_un_fallo_no_rechazan() -> None:
    assert verificar_cim(CIM, REQUISITOS, Doble("no se"))[0] is None

    class Roto:
        def invoke(self, _: Any) -> Any:
            raise TimeoutError("sin red")

    assert verificar_cim(CIM, REQUISITOS, Roto()) == (None, {})


def test_sin_requisitos_no_llama_al_modelo() -> None:
    doble = Doble("{}")
    assert verificar_cim(CIM, {}, doble) == (None, {}) and not doble.pedidos
