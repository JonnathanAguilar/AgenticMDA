"""Pruebas del arnes de ensayos por agente, con motores dobles y sin red."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from benchmarks.arnes import (
    ConfigEnsayo,
    Entradas,
    cargar_referencias,
    ejecutar_ensayo,
    ejecutar_matriz,
    matriz,
)
from benchmarks.modelos import (
    Precio,
    PrecioNoDisponible,
    catalogo,
    costo_o_nada,
    franja_tarifaria,
    precio,
)
from schemas.state import LayerName
from tests.dobles import LLMPorCapa, LLMQueFalla
from tests.fixtures.artefactos import cim_valido, cuerpos_validos, pim_valido, arq_valido, patrones_valido, psm_valido

RESPUESTAS = {
    "CIMArtifact": [cim_valido()],
    "PIMArtifact": [pim_valido()],
    "DecisionArquitectonica": [arq_valido()],
    "DecisionPatrones": [patrones_valido()],
    "PSMArtifact": [psm_valido()],
    "CuerposDeOperaciones": [cuerpos_validos()],
}


@pytest.fixture
def entradas() -> Entradas:
    return Entradas(
        caso="facturacion_tienda",
        version="v1",
        requisitos="Tengo una tienda y necesito facturar.",
        cim=cim_valido(),
        pim=pim_valido(),
        psm=psm_valido(),
    )


class RegistroEnMemoria:
    def __init__(self) -> None:
        self.documentos: list[dict[str, Any]] = []

    def existe(self, clave: dict[str, Any]) -> bool:
        return any(all(d[k] == v for k, v in clave.items()) for d in self.documentos)

    def guardar(self, documento: dict[str, Any]) -> bool:
        self.documentos.append(documento)
        return True


def _config(agente: str, repeticion: int = 1) -> ConfigEnsayo:
    return ConfigEnsayo("prueba", agente, "doble", "facturacion_tienda", repeticion)


@pytest.mark.parametrize("agente", ["CIM", "PIM", "CODE"])
def test_cada_agente_se_ensaya_con_su_entrada_de_referencia(agente: str, entradas: Entradas) -> None:
    documento = ejecutar_ensayo(_config(agente), entradas, LLMPorCapa(RESPUESTAS))

    assert documento["estado"] == "valido", documento.get("detalle_intentos") or documento.get("error")
    assert documento["intentos"] == 1
    assert documento["detalle_intentos"][0]["desenlace"] == "valido"
    assert documento["tokens"]["total"] == 150
    assert documento["artefacto"] is not None
    assert len(documento["hash_entrada"]) == 64


def test_el_pim_recibe_el_cim_de_referencia_y_no_otro(entradas: Entradas) -> None:
    motor = LLMPorCapa(RESPUESTAS)
    ejecutar_ensayo(_config("PIM"), entradas, motor)

    peticion = motor.invocaciones_de("PIMArtifact")[0][1].content
    assert json.dumps(cim_valido()["glosario"][0]["identificador"]) in peticion or "invoice" in peticion


def test_una_reparacion_queda_en_el_detalle_con_su_costo(entradas: Entradas) -> None:
    pim_malo = pim_valido()
    pim_malo["entidades"][0]["identificador"] = "invoices"
    motor = LLMPorCapa({"PIMArtifact": [pim_malo, pim_valido()]})

    documento = ejecutar_ensayo(
        _config("PIM"), entradas, motor, costear=lambda modelo, tokens: tokens["total"] / 1000
    )

    assert documento["estado"] == "valido"
    assert [i["desenlace"] for i in documento["detalle_intentos"]] == ["rechazado", "valido"]
    assert "Value error" in documento["detalle_intentos"][0]["retroalimentacion"]
    assert documento["costo_usd"] == pytest.approx(0.30)
    assert documento["detalle_intentos"][1]["costo_usd"] == pytest.approx(0.15)


def test_un_fallo_de_transporte_persistente_agota_la_cota(entradas: Entradas) -> None:
    documento = ejecutar_ensayo(_config("CIM"), entradas, LLMQueFalla(), max_intentos=2)

    assert documento["estado"] == "agotado"
    assert [i["desenlace"] for i in documento["detalle_intentos"]] == ["transporte", "transporte"]


def test_una_excepcion_del_agente_se_registra_como_error(entradas: Entradas, monkeypatch) -> None:
    import benchmarks.arnes as arnes

    def explota(*args, **kwargs):
        raise RuntimeError("fallo inesperado")

    monkeypatch.setattr(arnes, "invocar_agente", explota)

    documento = ejecutar_ensayo(_config("PIM"), entradas, LLMPorCapa(RESPUESTAS))

    assert documento["estado"] == "error"
    assert "fallo inesperado" in documento["error"]


def test_la_matriz_pone_la_repeticion_en_el_bucle_exterior() -> None:
    configuraciones = matriz("e", ["CIM", "PIM"], ["a", "b"], ["c1"], 2)

    assert len(configuraciones) == 8
    assert [c.repeticion for c in configuraciones] == [1, 1, 1, 1, 2, 2, 2, 2]


def test_la_matriz_se_reanuda_sin_repetir_lo_terminado(entradas: Entradas) -> None:
    registro = RegistroEnMemoria()
    configuraciones = matriz("e", ["CIM", "PIM"], ["doble"], ["facturacion_tienda"], 1)
    construidos: list[str] = []

    def construir(nombre: str) -> LLMPorCapa:
        construidos.append(nombre)
        return LLMPorCapa(RESPUESTAS)

    primera = list(ejecutar_matriz(configuraciones[:1], lambda c: entradas, construir, registro))
    segunda = list(ejecutar_matriz(configuraciones, lambda c: entradas, construir, registro))

    assert len(primera) == 1
    assert [d["agente"] for d in segunda] == ["PIM"]  # el CIM ya estaba
    assert len(registro.documentos) == 2


def test_una_configuracion_invalida_se_rechaza() -> None:
    with pytest.raises(ValueError):
        ConfigEnsayo("e", "DOCKER", "m", "c", 1)


def test_sin_referencias_congeladas_el_error_lo_explica(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="Fase 8b"):
        cargar_referencias("facturacion_tienda", "v1", raiz=tmp_path)


def test_las_referencias_se_cargan_de_su_directorio(tmp_path: Path) -> None:
    directorio = tmp_path / "facturacion_tienda" / "v1"
    directorio.mkdir(parents=True)
    (directorio / "requisitos.txt").write_text("requisitos", encoding="utf-8")
    for nombre, artefacto in (("cim", cim_valido()), ("pim", pim_valido()), ("psm", psm_valido())):
        (directorio / f"{nombre}.json").write_text(json.dumps(artefacto), encoding="utf-8")

    cargadas = cargar_referencias("facturacion_tienda", "v1", raiz=tmp_path)

    assert cargadas.requisitos == "requisitos"
    assert cargadas.pim == pim_valido()


# --------------------------------------------------------------------------
# Catalogo y precios
# --------------------------------------------------------------------------


def test_el_catalogo_tiene_los_siete_modelos_acordados() -> None:
    """Catalogo v5 (M0): los modelos actuales de Claude reemplazan a los heredados."""
    assert sorted(catalogo()) == sorted(
        ["gpt-6-luna", "gpt-6.1-sol", "claude-haiku-5-5", "claude-sonnet-5-5",
         "claude-opus-5-5", "deepseek-flash", "deepseek-v4-pro"]
    )


def test_los_modelos_del_piloto_conservan_su_precio() -> None:
    """oe3-piloto.json se costeo con ellos: sacarlos del catalogo no borra su tarifa."""
    for nombre in ("gpt-6-sol", "claude-sonnet-5", "claude-opus-5"):
        assert precio(nombre).entrada > 0


def test_los_modelos_tienen_precio_con_fuente_y_fecha() -> None:
    """Un costo sin procedencia no es reproducible: la tesis lo citaria sin poder rastrearlo."""
    for nombre in catalogo():
        p = precio(nombre)
        assert p.entrada > 0 and p.salida > 0, nombre
        assert p.fuente and p.fuente.startswith("http"), nombre
        assert p.fecha, nombre


def test_sin_precio_no_hay_costo_y_no_se_inventa() -> None:
    tabla = {"version": 0, "precios": {"m": {"entrada": None, "salida": None}}}

    with pytest.raises(PrecioNoDisponible):
        precio("m", tabla)
    assert costo_o_nada("m", {"input": 10, "output": 10}, tabla) is None


def test_el_costo_cobra_la_cache_a_su_precio() -> None:
    p = Precio(entrada=2.0, salida=8.0, cache_lectura=0.5, fuente="x", fecha="2026-09-22")

    costo = p.costo({"input": 1_000_000, "output": 500_000, "cache_read": 400_000})

    # 600k de entrada normal a 2, 400k de cache a 0,5 y 500k de salida a 8.
    assert costo == pytest.approx(1.2 + 0.2 + 4.0)


# --------------------------------------------------------------------------
# Franja tarifaria
# --------------------------------------------------------------------------


def _utc(dia: int, hora: int) -> datetime:
    """Septiembre de 2026: el 21 es lunes y el 26, sabado."""
    return datetime(2026, 9, dia, hora, 30, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("momento", "esperada"),
    [
        (_utc(22, 2), "pico"),        # martes, dentro de 01-04
        (_utc(22, 7), "pico"),        # martes, dentro de 06-10
        (_utc(22, 5), "fuera_de_pico"),  # martes, en el hueco entre ambas franjas
        (_utc(22, 23), "fuera_de_pico"),
        (_utc(26, 2), "fuera_de_pico"),  # sabado: el fin de semana entero es barato
    ],
)
def test_la_franja_sigue_el_horario_del_proveedor(momento: datetime, esperada: str) -> None:
    assert franja_tarifaria(momento) == esperada


def test_en_hora_pico_deepseek_cuesta_el_doble() -> None:
    """El CPAV de un modelo con tarifa horaria depende de cuando se corrio el ensayo."""
    tokens = {"input": 1_000_000, "output": 1_000_000}

    barato = costo_o_nada("deepseek-flash", tokens, momento=_utc(22, 23))
    caro = costo_o_nada("deepseek-flash", tokens, momento=_utc(22, 2))

    assert caro == pytest.approx(2 * barato)


def test_un_modelo_sin_tarifa_horaria_no_cambia_de_precio() -> None:
    tokens = {"input": 1_000_000, "output": 1_000_000}

    assert costo_o_nada("gpt-6-sol", tokens, momento=_utc(22, 2)) == costo_o_nada(
        "gpt-6-sol", tokens, momento=_utc(22, 23)
    )


def test_la_fuente_del_precio_no_cambia_con_la_franja() -> None:
    """La procedencia es de la fila, no de la tarifa: se cita el mismo documento."""
    assert precio("deepseek-flash", momento=_utc(22, 2)).fuente == precio(
        "deepseek-flash", momento=_utc(22, 23)
    ).fuente


def test_el_ensayo_registra_la_version_y_el_hash_del_prompt(entradas: Entradas) -> None:
    from services.prompts_repository import resolver_juego

    documento = ejecutar_ensayo(_config("PIM"), entradas, LLMPorCapa(RESPUESTAS))

    esperado = resolver_juego()[LayerName.PIM]
    assert documento["prompt"] == {"version": 1, "estado": "publicada", "hash": esperado.hash}


def test_un_experimento_no_corre_con_un_borrador(entradas: Entradas) -> None:
    from services.prompts_repository import crear_borrador, resolver_juego

    crear_borrador("PIM")
    juego = resolver_juego({"PIM": "borrador"})
    with pytest.raises(ValueError, match="publicados"):
        ejecutar_ensayo(_config("PIM"), entradas, LLMPorCapa(RESPUESTAS), prompts=juego)
