"""Pruebas del generador de tablas de resultados (ADR-023, fase R1-F9b)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import generar_tablas as g  # noqa: E402


@pytest.fixture(scope="module")
def piloto() -> dict:
    return g.cargar("oe3-piloto")


def test_formato_espanol_con_redondeo_a_la_mitad_hacia_arriba() -> None:
    assert g.numero(2435274) == "2 435 274"
    assert g.numero(0.5195, 1, escala=100) == "52,0"  # y no 51,9 por el binario de 51,95
    assert g.porcentaje(None) == "n/a"
    assert g.intervalo([0.7961, 1.0]) == "[79,6 – 100]"
    assert g.veces(7.81) == "7,8×" and g.veces(75.8) == "76×"


def test_los_cocientes_del_piloto_son_los_que_cita_la_prosa(piloto: dict) -> None:
    filas = {f["modelo"]: f for f in g.resumen_por_modelo(piloto)}
    sonnet, pro = filas["claude-sonnet-5"], filas["deepseek-v4-pro"]
    opus, flash, luna = filas["claude-opus-5"], filas["deepseek-flash"], filas["gpt-6-luna"]

    # El «18 veces» de la primera redaccion era 7,8 (reunion 01).
    assert g.veces(sonnet["cpav"] / pro["cpav"]) == "7,8×"
    # El «76 veces» era correcto en costo total y en CPAV: ambos validan 12 de 12.
    assert g.veces(opus["costo"] / flash["costo"]) == "76×"
    assert g.veces(opus["cpav"] / flash["cpav"]) == "76×"
    # Con gpt-6-luna difieren, porque entrega dos artefactos menos.
    assert g.veces(opus["cpav"] / luna["cpav"]) == "91×"
    assert g.veces(opus["costo"] / luna["costo"]) == "109×"


def test_la_f1_promediada_sobre_menos_ensayos_se_marca(piloto: dict) -> None:
    tabla = g.tabla_12(piloto)
    assert "0,480 (1 de 3)†" in tabla  # gpt-6-luna en el PSM
    assert "| `deepseek-flash` | 12 / 12 | — |" in tabla


def test_un_bloque_desconocido_falla() -> None:
    with pytest.raises(KeyError, match="tabla-99"):
        g.regenerar("<!-- generado:inicio tabla-99 -->\nx\n<!-- generado:fin -->")


def test_los_documentos_estan_al_dia_con_los_datos() -> None:
    """Ninguna tabla publicada se aparta de lo que el JSON dice."""
    assert g.main(["--comprobar"]) == 0


def test_las_tablas_del_oe2_tienen_una_fila_por_agente() -> None:
    celda = {
        "agente": "PIM", "ensayos": 5, "validos": 4,
        "exito_primer_intento": 0.4, "exito_primer_intento_ic95": [0.1, 0.8],
        "exito_final": 0.8, "exito_final_ic95": [0.4, 0.96], "ganancia_del_bucle": 0.4,
        "tasa_reparacion": 0.6, "agotamiento": 0.2,
        "intentos_media": 1.8, "intentos_distribucion": {"1": 2, "2": 2, "3": 1},
        "taxonomia_rechazos": {"forma": 1, "regla": 3}, "ensayos_con_fallo_de_transporte": 0,
        "errores": 0, "tokens_totales": 1000, "tokens_reparacion": 400,
        "latencia_p50_s": 10.0, "latencia_p95_s": 20.0,
    }
    datos = {"celdas": [celda, {**celda, "agente": "CIM"}]}

    tabla_07 = g.tabla_07(datos)
    assert "Variante" not in tabla_07
    assert tabla_07.index("**CIM**") < tabla_07.index("**PIM**")
    assert "| **PIM** | 4 / 5 | 40,0 % |" in tabla_07
    assert "| **Total** |" in g.tabla_08(datos) and "| **Total** |" in g.tabla_09(datos)
