"""La reparación en ejecución contada en la revisión humana y en el chat único."""

from __future__ import annotations

from typing import Any

import pytest

from agents.prompts import paquete_generico
from graph import pipeline
from graph import revision as modulo_revision
from graph.pipeline import _code_spec, _pim_spec
from graph.revision import make_revision_node
from schemas.state import LayerName
from services.narracion import narrar_decision, narrar_reparacion
from services.reparacion_en_ejecucion import ronda_por_revisar

RONDA = {
    "ronda": 1,
    "rutas": 13,
    "conformes": 10,
    "tasa_real": 0.7692,
    "reparables": [
        {"operacion": "OP-04", "nombre": "register_purchase", "ruta": "POST /purchases"},
        {"operacion": "OP-07", "nombre": "register_sale", "ruta": "POST /sales"},
    ],
}


def test_la_ronda_por_revisar_es_la_ultima_que_devolvio_cuerpos() -> None:
    assert ronda_por_revisar(None) is None
    assert ronda_por_revisar([]) is None
    # La última ronda quedó conforme: no hay nada reparado que revisar.
    assert ronda_por_revisar([RONDA, {"ronda": 2, "rutas": 13, "conformes": 13, "reparables": []}]) is None
    assert ronda_por_revisar([RONDA]) == {
        "ronda": 1,
        "rutas": 13,
        "conformes": 10,
        "operaciones": ["OP-04 register_purchase", "OP-07 register_sale"],
    }


def test_la_narracion_dice_que_fallo_y_que_se_aprueba() -> None:
    reparacion = ronda_por_revisar([RONDA])
    texto = narrar_reparacion(reparacion)
    assert "ronda 1: 10 de 13 rutas conformes" in texto
    assert "2 cuerpos escritos por el LLM fallaron: OP-04 register_purchase, OP-07 register_sale" in texto
    assert narrar_decision("CODE", "aprobar", reparacion=reparacion) == (
        "Aprobaste CODE con los cuerpos rehechos tras la ronda 1 de la Macro-QA."
    )
    # Sin reparación, la frase de siempre.
    assert narrar_decision("CODE", "aprobar") == "Aprobaste CODE."


class _Pausa(Exception):
    """Corta el nodo en el `interrupt` para mirar lo que pide al revisor."""


def _carga_de_la_revision(spec: Any, estado: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    vista: dict[str, Any] = {}

    def interrupt(carga: dict[str, Any]) -> None:
        vista.update(carga)
        raise _Pausa

    monkeypatch.setattr(modulo_revision, "interrupt", interrupt)
    with pytest.raises(_Pausa):
        make_revision_node(spec)(estado)
    return vista


def test_la_revision_del_code_reparado_lleva_la_ronda(monkeypatch: pytest.MonkeyPatch) -> None:
    spec = _code_spec(paquete_generico(LayerName.CODE))
    carga = _carga_de_la_revision(spec, {"rondas_en_ejecucion": [RONDA], "code": {}}, monkeypatch)
    assert carga["reparacion"]["ronda"] == 1
    # La primera revisión del CODE (sin rondas) no la lleva.
    assert "reparacion" not in _carga_de_la_revision(spec, {"code": {}}, monkeypatch)
    # Ni otra capa, aunque haya rondas.
    pim = _pim_spec(paquete_generico(LayerName.PIM))
    assert "reparacion" not in _carga_de_la_revision(pim, {"rondas_en_ejecucion": [RONDA]}, monkeypatch)


def test_el_chat_cuenta_la_ronda_una_sola_vez(monkeypatch: pytest.MonkeyPatch) -> None:
    hilo: list[dict[str, Any]] = []
    monkeypatch.setattr(pipeline.state_repository, "get_conversacion", lambda run_id, capa: list(hilo))
    monkeypatch.setattr(pipeline.state_repository, "append_mensaje_chat", lambda run_id, capa, m: hilo.append(m))
    reparacion = ronda_por_revisar([RONDA])
    pipeline._narrar_reparacion("run-x", "CODE", reparacion)
    pipeline._narrar_reparacion("run-x", "CODE", reparacion)
    assert len(hilo) == 1
    assert hilo[0]["rol"] == "sistema" and hilo[0]["ronda_en_ejecucion"] == 1
