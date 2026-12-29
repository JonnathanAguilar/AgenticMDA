"""Pruebas de la agregacion de ensayos y de la regla de seleccion (OE2, OE3)."""

from __future__ import annotations

from typing import Any

import pytest

from benchmarks.finops import (
    ReglaSeleccion,
    bootstrap_media,
    clasificar_rechazo,
    economia_unitaria,
    frontera_de_pareto,
    percentil,
    resumir,
    resumir_celda,
    seleccionar,
    wilson,
)


def _intento(desenlace: str, costo: float | None = 0.01, tokens: int = 100, texto: str = "") -> dict:
    return {
        "desenlace": desenlace,
        "tokens": {"input": tokens // 2, "output": tokens // 2, "total": tokens},
        "segundos": 1.0,
        "costo_usd": costo,
        "retroalimentacion": texto,
    }


def _ensayo(
    agente: str = "PIM",
    modelo: str = "m1",
    estado: str = "valido",
    intentos: list[dict] | None = None,
    f1: float | None = 0.9,
    caso: str = "c1",
    segundos: float = 10.0,
    **extra: Any,
) -> dict:
    intentos = intentos or [_intento("valido")]
    costos = [i["costo_usd"] for i in intentos]
    return {
        "agente": agente,
        "modelo": modelo,
        "caso": caso,
        "estado": estado,
        "intentos": len(intentos),
        "detalle_intentos": intentos,
        "tokens": {"total": sum(i["tokens"]["total"] for i in intentos)},
        "costo_usd": None if None in costos else sum(costos),
        "segundos": segundos,
        "calidad": {"f1": f1} if estado == "valido" else {},
        **extra,
    }


# --------------------------------------------------------------------------
# Estadistica
# --------------------------------------------------------------------------


def test_wilson_es_asimetrico_cerca_de_uno() -> None:
    bajo, alto = wilson(10, 10)
    assert alto == pytest.approx(1.0)
    assert bajo == pytest.approx(0.7225, abs=1e-3)


def test_wilson_sin_datos_es_todo_el_intervalo() -> None:
    assert wilson(0, 0) == (0.0, 1.0)


def test_el_bootstrap_es_reproducible() -> None:
    valores = [0.5, 0.7, 0.9, 0.6]
    assert bootstrap_media(valores) == bootstrap_media(valores)
    media, bajo, alto = bootstrap_media(valores)
    assert bajo <= media <= alto


def test_percentil() -> None:
    assert percentil([1, 2, 3, 4], 0.5) == 2.5
    assert percentil([], 0.5) is None


def test_clasificacion_de_rechazos() -> None:
    assert clasificar_rechazo("- Campo 'x': Field required") == "forma"
    assert clasificar_rechazo("- Campo '(raiz)': Value error, Estas entidades...") == "regla"


# --------------------------------------------------------------------------
# Resumen de una celda
# --------------------------------------------------------------------------


def test_el_resumen_separa_primer_intento_reparacion_y_agotamiento() -> None:
    ensayos = [
        _ensayo(),  # valido al primer intento
        _ensayo(intentos=[_intento("rechazado", texto="Value error"), _intento("valido")]),
        _ensayo(estado="agotado", intentos=[_intento("rechazado", texto="Field required")] * 3),
        _ensayo(intentos=[_intento("transporte"), _intento("valido")]),
    ]

    celda = resumir_celda(ensayos)

    assert celda["validos"] == 3
    assert celda["exito_final"] == 0.75
    assert celda["exito_primer_intento"] == 0.25
    assert celda["ganancia_del_bucle"] == 0.5
    assert celda["tasa_reparacion"] == pytest.approx(2 / 3, abs=1e-4)
    assert celda["agotamiento"] == 0.25
    assert celda["ensayos_con_fallo_de_transporte"] == 1
    assert celda["taxonomia_rechazos"] == {"regla": 1, "forma": 3, "transporte": 1}
    assert celda["intentos_distribucion"] == {1: 1, 2: 2, 3: 1}


def test_el_cpav_reparte_el_costo_de_los_fracasos() -> None:
    ensayos = [
        _ensayo(intentos=[_intento("valido", costo=0.10)]),
        _ensayo(estado="agotado", intentos=[_intento("rechazado", costo=0.10)] * 3),
    ]

    celda = resumir_celda(ensayos)

    assert celda["costo_total_usd"] == pytest.approx(0.40)
    # Un solo artefacto valido cargo con el costo de los dos ensayos.
    assert celda["cpav_usd"] == pytest.approx(0.40)
    assert celda["desperdicio"] == 0.75
    assert celda["sobrecosto_reparacion"] == 0.5


def test_sin_precio_no_se_inventa_el_costo() -> None:
    celda = resumir_celda([_ensayo(intentos=[_intento("valido", costo=None)])])

    assert celda["costo_total_usd"] is None
    assert celda["cpav_usd"] is None


def test_la_estabilidad_mide_la_dispersion_de_la_f1_por_caso() -> None:
    ensayos = [_ensayo(f1=0.8), _ensayo(f1=1.0), _ensayo(f1=0.5, caso="c2")]

    assert resumir_celda(ensayos)["estabilidad_f1_desviacion"] == 0.1


def test_el_resumen_agrupa_por_agente_y_modelo() -> None:
    filas = resumir([_ensayo(), _ensayo(modelo="m2"), _ensayo()])

    assert [(f["modelo"], f["ensayos"]) for f in filas] == [("m1", 2), ("m2", 1)]


# --------------------------------------------------------------------------
# Seleccion
# --------------------------------------------------------------------------


def _fila(modelo: str, exito: float, f1: float, cpav: float | None, p95: float = 10.0, agente: str = "PIM") -> dict:
    """Celda con la tasa de exito observada y su intervalo, como si fueran 15 ensayos."""
    return {
        "agente": agente,
        "modelo": modelo,
        "exito_final": exito,
        "exito_final_ic95": [round(x, 4) for x in wilson(round(exito * 15), 15)],
        "f1_media": f1,
        "cpav_usd": cpav,
        "latencia_p95_s": p95,
        "macro_qa": None,
    }


def test_la_regla_filtra_fiabilidad_luego_calidad_y_elige_el_mas_barato() -> None:
    filas = [
        _fila("caro_bueno", 0.95, 0.92, 0.50),
        _fila("barato_bueno", 0.93, 0.89, 0.05),
        _fila("baratisimo_flojo", 0.95, 0.70, 0.01),
        _fila("poco_fiable", 0.60, 0.95, 0.02),
    ]

    decision = seleccionar(filas, ReglaSeleccion(0.90, 0.05))["agentes"]["PIM"]

    assert decision["ganador"] == "barato_bueno"
    assert decision["exito_final"] == 0.93
    assert decision["exito_final_ic95"][0] < 0.90  # el intervalo se informa, no filtra
    assert "fiabilidad" in decision["descartes"]["poco_fiable"]
    assert "calidad" in decision["descartes"]["baratisimo_flojo"]
    assert "caro_bueno" not in decision["descartes"]


def test_la_latencia_desempata_a_igual_cpav() -> None:
    filas = [_fila("lento", 0.95, 0.9, 0.1, p95=30), _fila("rapido", 0.95, 0.9, 0.1, p95=5)]

    assert seleccionar(filas)["agentes"]["PIM"]["ganador"] == "rapido"


def test_un_modelo_sin_precio_no_puede_ganar() -> None:
    decision = seleccionar([_fila("sin_precio", 0.95, 0.95, None)])["agentes"]["PIM"]

    assert decision["ganador"] is None
    assert decision["descartes"]["sin_precio"].startswith("sin precio")


def test_la_frontera_de_pareto_excluye_a_los_dominados() -> None:
    filas = [_fila("a", 1, 0.9, 0.10), _fila("b", 1, 0.8, 0.05), _fila("dominado", 1, 0.8, 0.20)]

    assert frontera_de_pareto(filas) == ["a", "b"]


def test_el_code_se_selecciona_por_la_conformidad_de_la_macro_qa() -> None:
    filas = [
        {**_fila("m1", 0.95, None, 0.10, agente="CODE"), "macro_qa": {"conformidad_media": 1.0}},
        {**_fila("m2", 0.95, None, 0.05, agente="CODE"), "macro_qa": {"conformidad_media": 0.6}},
    ]

    assert seleccionar(filas)["agentes"]["CODE"]["ganador"] == "m1"


def test_la_economia_unitaria_compara_con_las_asignaciones_homogeneas() -> None:
    filas = [
        _fila("m1", 0.95, 0.9, 0.10, agente="CIM"),
        _fila("m2", 0.95, 0.9, 0.02, agente="CIM"),
        _fila("m1", 0.95, 0.9, 0.05, agente="PIM"),
        _fila("m2", 0.95, 0.5, 0.01, agente="PIM"),
    ]
    decision = seleccionar(filas)

    economia = economia_unitaria(filas, decision)

    assert economia["asignacion"] == {"CIM": "m2", "PIM": "m1"}
    assert economia["costo_por_proyecto_usd"] == pytest.approx(0.07)
    assert economia["costo_1000_proyectos_usd"] == pytest.approx(70.0)
    assert economia["homogeneas_por_proyecto_usd"] == {"m1": 0.15, "m2": 0.03}


def test_el_umbral_mira_la_tasa_observada_y_no_el_limite_del_intervalo() -> None:
    """Enmienda de la Fase 9a: con el limite inferior, ni un modelo perfecto pasaba."""
    perfecto = _fila("impecable", 1.0, 0.9, 0.10)

    assert perfecto["exito_final_ic95"][0] < 0.90
    decision = seleccionar([perfecto], ReglaSeleccion(0.90, 0.05))["agentes"]["PIM"]

    assert decision["ganador"] == "impecable"


def test_un_fallo_de_quince_deja_al_modelo_fuera() -> None:
    """El umbral sigue siendo exigente: 14/15 es 0,933, por debajo de 0,95."""
    filas = [_fila("con_un_fallo", 14 / 15, 0.95, 0.01), _fila("impecable", 1.0, 0.95, 0.50)]

    decision = seleccionar(filas, ReglaSeleccion(0.95, 0.05))["agentes"]["PIM"]

    assert decision["ganador"] == "impecable"
    assert "fiabilidad" in decision["descartes"]["con_un_fallo"]
    assert "IC95" in decision["descartes"]["con_un_fallo"]
