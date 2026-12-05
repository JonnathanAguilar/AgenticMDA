"""Pruebas de la seleccion jerarquica de modelos (ADR-023, fase R1-F9a), sin red."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks import finops
from benchmarks.arnes import ConfigEnsayo, Entradas, invocar_agente
from benchmarks.modelos import precio, tabla_de_precios
from agents.prompts import paquete_generico
from schemas.state import LayerName
from tests.dobles import LLMSimulado
from tests.fixtures.artefactos import arq_valido, cim_valido, patrones_valido, pim_valido, psm_valido

UMBRALES = Path(__file__).resolve().parents[1] / "benchmarks" / "umbrales.json"

REGLA = finops.ReglaEscalado(
    umbrales={
        "PSM": finops.Umbral(validez=0.9, calidad=0.65),
        "ARQ": finops.Umbral(validez=0.9),
        "CODE": finops.Umbral(validez=0.9, calidad=0.25),
    }
)


def fila(agente: str, exito: float, f1: float | None = None, conformidad: float | None = None) -> dict:
    return {
        "agente": agente,
        "exito_final": exito,
        "f1_media": f1,
        "macro_qa": {"conformidad_media": conformidad} if conformidad is not None else None,
        "cpav_usd": 0.01,
        "costo_total_usd": 0.03,
    }


def test_un_modelo_cumple_por_sus_umbrales_absolutos_y_no_frente_a_los_demas() -> None:
    assert REGLA.cumple(fila("PSM", 1.0, f1=0.70)) == (True, "cumple los umbrales")
    cumple, motivo = REGLA.cumple(fila("PSM", 1.0, f1=0.60))
    assert not cumple and "calidad 0.6 < 0.65" in motivo
    cumple, motivo = REGLA.cumple(fila("PSM", 0.67, f1=0.90))
    assert not cumple and "validez 0.67 < 0.9" in motivo
    # Sin metrica de calidad registrada (ARQ hasta las referencias v2), basta la validez.
    assert REGLA.cumple(fila("ARQ", 1.0))[0]
    # El CODE se mide por la conformidad de la Macro-QA.
    assert not REGLA.cumple(fila("CODE", 1.0, conformidad=0.185))[0]
    assert not REGLA.cumple(fila("CIM", 1.0, f1=1.0))[0]  # sin umbral para CIM


def test_el_orden_va_del_mas_barato_al_mas_caro_con_las_tarifas_registradas() -> None:
    tabla = tabla_de_precios()
    orden = finops.orden_por_costo(
        ["claude-opus-5", "deepseek-flash", "gpt-6-luna", "deepseek-v4-pro", "sin-precio"],
        lambda nombre: precio(nombre, tabla),
        REGLA,
    )
    assert orden == ["gpt-6-luna", "deepseek-flash", "deepseek-v4-pro", "claude-opus-5", "sin-precio"]


def test_el_escalado_se_detiene_en_el_primero_que_cumple_y_no_paga_los_demas() -> None:
    resultados = {
        "gpt-6-luna": {"exito_final": 0.67, "f1_media": 0.48},
        "deepseek-flash": {"exito_final": 1.0, "f1_media": 0.71},
        "deepseek-v4-pro": {"exito_final": 1.0, "f1_media": 0.80},
    }
    evaluados: list[str] = []

    def evaluar(modelo: str) -> dict:
        evaluados.append(modelo)
        return resultados[modelo]

    decision = finops.escalar("PSM", list(resultados), evaluar, REGLA)
    assert decision["elegido"] == "deepseek-flash"
    assert evaluados == ["gpt-6-luna", "deepseek-flash"]  # deepseek-v4-pro no se ejecuto
    assert [paso["cumple"] for paso in decision["ruta"]] == [False, True]
    assert "validez" in decision["ruta"][0]["motivo"]


def test_si_ninguno_cumple_no_hay_elegido_y_la_ruta_dice_por_que() -> None:
    decision = finops.escalar("PSM", ["a", "b"], lambda m: {"exito_final": 1.0, "f1_media": 0.5}, REGLA)
    assert decision["elegido"] is None and len(decision["ruta"]) == 2


def test_no_se_escala_con_umbrales_solo_propuestos(tmp_path: Path) -> None:
    documento = json.loads(UMBRALES.read_text(encoding="utf-8"))
    assert documento["estado"] == "propuesto"
    with pytest.raises(finops.UmbralesNoRegistrados):
        finops.cargar_regla_escalado(UMBRALES)

    registrados = tmp_path / "umbrales.json"
    registrados.write_text(
        json.dumps({**documento, "estado": "registrado", "fecha_registro": "2026-10-01"}), encoding="utf-8"
    )
    regla, _ = finops.cargar_regla_escalado(registrados)
    assert regla.umbrales["PSM"] == finops.Umbral(validez=0.9, calidad=0.65)
    assert regla.umbrales["ARQ"].calidad is None


def _entradas() -> Entradas:
    psm = psm_valido()
    return Entradas(
        caso="facturacion_tienda", version="v1", requisitos="texto",
        cim=cim_valido(), pim=pim_valido(), psm=psm,
    )


def test_el_arnes_admite_y_ejecuta_arq_y_patrones() -> None:
    ConfigEnsayo("e", "ARQ", "m", "c", 1)
    ConfigEnsayo("e", "PATRONES", "m", "c", 1)

    arq = invocar_agente(
        "ARQ", _entradas(), LLMSimulado([arq_valido()]), 3, paquete_generico(LayerName.ARQ)
    )
    assert arq.artifact is not None and arq.attempts == 1

    patrones = invocar_agente(
        "PATRONES", _entradas(), LLMSimulado([patrones_valido()]), 3,
        paquete_generico(LayerName.PATRONES),
    )
    assert patrones.artifact is not None
