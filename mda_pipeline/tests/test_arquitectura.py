"""Pruebas de la capa ARQ: la recomendacion del estilo arquitectonico (ADR-020)."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from agents.arq_agent import build_user_prompt, proyectar_pim
from agents.prompts import paquete_generico
from graph.pipeline import contexto_de_capa, estilo_elegido, validar_artefacto
from schemas.layers.arquitectura import (
    CATALOGO_ESTILOS,
    DecisionArquitectonica,
    contexto_arquitectura,
    metricas_de_tamano,
)
from schemas.layers.psm import EstiloArquitectonico
from schemas.state import LayerName
from tests.fixtures.artefactos import arq_valido, pim_valido
from tests.test_cim_schema import cim_valido


def _validar(datos: dict[str, Any]) -> DecisionArquitectonica:
    return DecisionArquitectonica.model_validate(
        datos, context=contexto_arquitectura(cim_valido(), pim_valido())
    )


# --------------------------------------------------------------------------
# Contrato
# --------------------------------------------------------------------------


def test_una_decision_valida_elige_por_defecto_la_recomendacion() -> None:
    """La eleccion por defecto la completa el ensamblaje, no el validador (M1, D8)."""
    from schemas.layers.arquitectura import ensamblar_arquitectura

    decision = _validar(arq_valido())
    assert decision.estilo_recomendado is EstiloArquitectonico.POR_CAPAS
    assert decision.estilo_elegido is None
    completa = ensamblar_arquitectura(decision.model_dump(mode="json"))
    assert completa["estilo_elegido"] == EstiloArquitectonico.POR_CAPAS.value


def test_el_usuario_puede_elegir_otro_estilo() -> None:
    datos = arq_valido()
    datos["estilo_elegido"] = "hexagonal"
    decision = _validar(datos)
    assert decision.estilo_elegido is EstiloArquitectonico.HEXAGONAL
    assert decision.estilo_recomendado is EstiloArquitectonico.POR_CAPAS


def test_cada_estilo_del_catalogo_se_evalua() -> None:
    datos = arq_valido()
    datos["evaluaciones"] = datos["evaluaciones"][:1]
    with pytest.raises(ValidationError, match="faltan por evaluar: hexagonal"):
        _validar(datos)


def test_un_estilo_no_se_evalua_dos_veces() -> None:
    datos = arq_valido()
    datos["evaluaciones"].append(copy.deepcopy(datos["evaluaciones"][0]))
    with pytest.raises(ValidationError, match="evaluados mas de una vez: por_capas"):
        _validar(datos)


def test_la_recomendacion_es_el_estilo_mejor_evaluado() -> None:
    datos = arq_valido()
    datos["evaluaciones"][1]["adecuacion"] = "alta"
    datos["evaluaciones"][0]["adecuacion"] = "baja"
    with pytest.raises(ValidationError, match="adecuacion es menor"):
        _validar(datos)


def test_un_empate_de_adecuacion_admite_cualquiera_de_los_dos() -> None:
    datos = arq_valido()
    datos["evaluaciones"][1]["adecuacion"] = "alta"
    assert _validar(datos).estilo_recomendado is EstiloArquitectonico.POR_CAPAS


def test_la_recomendacion_se_apoya_en_algun_factor() -> None:
    datos = arq_valido()
    for factor in datos["factores"]:
        factor["favorece"] = "hexagonal"
    with pytest.raises(ValidationError, match="Ningun factor favorece"):
        _validar(datos)


def test_los_factores_citan_elementos_existentes() -> None:
    datos = arq_valido()
    datos["factores"][0]["referencia"] = "HU-99"
    datos["factores"][2]["referencia"] = "supplier"
    with pytest.raises(ValidationError, match=r"\['HU-99', 'supplier'\]"):
        _validar(datos)


def test_los_factores_pueden_citar_operaciones() -> None:
    datos = arq_valido()
    datos["factores"][0]["referencia"] = "OP-01"
    assert _validar(datos)


def test_la_justificacion_debe_argumentar() -> None:
    datos = arq_valido()
    datos["justificacion"] = "Por capas es mejor."
    with pytest.raises(ValidationError, match="justificacion"):
        _validar(datos)


def test_cada_evaluacion_tiene_ventajas_y_desventajas() -> None:
    datos = arq_valido()
    datos["evaluaciones"][1]["desventajas"] = []
    with pytest.raises(ValidationError, match="desventajas"):
        _validar(datos)


# --------------------------------------------------------------------------
# Entrada del agente
# --------------------------------------------------------------------------


def test_el_tamano_se_calcula_y_no_se_estima() -> None:
    metricas = metricas_de_tamano(cim_valido(), pim_valido())
    assert metricas["entidades"] == len(pim_valido()["entidades"])
    assert metricas["operaciones"] == len(pim_valido()["operaciones"])
    assert metricas["historias"] == len(cim_valido()["historias_usuario"])
    assert metricas["reglas"] == len(cim_valido()["reglas_negocio"])


def test_la_peticion_lleva_el_catalogo_el_tamano_y_una_proyeccion() -> None:
    peticion = build_user_prompt(cim_valido(), pim_valido(), paquete_generico(LayerName.ARQ))
    for estilo in CATALOGO_ESTILOS:
        assert f"- {estilo.value}:" in peticion
    assert "- entidades: 3" in peticion
    # La proyeccion del PIM resume las entidades: no incluye sus atributos.
    nombre_atributo = pim_valido()["entidades"][0]["atributos"][0]["nombre"]
    assert f'"{nombre_atributo}"' not in peticion
    assert "RN-01" in peticion and "OP-01" in peticion


def test_la_proyeccion_del_pim_cuenta_atributos() -> None:
    entidad = proyectar_pim(pim_valido())["entidades"][0]
    assert entidad["atributos"] == len(pim_valido()["entidades"][0]["atributos"])


# --------------------------------------------------------------------------
# El PSM recibe la eleccion del usuario
# --------------------------------------------------------------------------


def test_el_psm_se_genera_con_el_estilo_elegido() -> None:
    arq = arq_valido()
    arq["estilo_elegido"] = "hexagonal"
    estado = {"pim": pim_valido(), "arq": arq}

    assert estilo_elegido(estado) is EstiloArquitectonico.HEXAGONAL
    assert contexto_de_capa(LayerName.PSM, estado)["objetivo"]["estilo"] is EstiloArquitectonico.HEXAGONAL


def test_sin_capa_arq_el_estilo_es_el_configurado() -> None:
    assert estilo_elegido({"pim": pim_valido()}) is EstiloArquitectonico.POR_CAPAS


def test_el_psm_derivado_sigue_la_eleccion_del_usuario() -> None:
    """Desde R2-F2 el PSM se deriva con el estilo elegido en la ARQ (ADR-029)."""
    from graph.pipeline import derivar_psm

    arq = arq_valido()
    arq["estilo_elegido"] = "hexagonal"
    psm, _ = derivar_psm({"pim": pim_valido(), "arq": arq})
    assert psm["estilo_arquitectonico"] == "hexagonal"

    arq["estilo_elegido"] = "por_capas"
    assert derivar_psm({"pim": pim_valido(), "arq": arq})[0]["estilo_arquitectonico"] == "por_capas"


def test_la_eleccion_del_usuario_se_valida_como_edicion() -> None:
    """Elegir otro estilo es una edicion de la capa ARQ: pasa por su Micro-QA."""
    arq = arq_valido()
    arq["estilo_elegido"] = "hexagonal"
    valido, errores = validar_artefacto(
        LayerName.ARQ, arq, {"CIM": cim_valido(), "PIM": pim_valido()}
    )
    assert errores is None and valido["estilo_elegido"] == "hexagonal"

    arq["estilo_elegido"] = "microservicios"
    valido, errores = validar_artefacto(
        LayerName.ARQ, arq, {"CIM": cim_valido(), "PIM": pim_valido()}
    )
    assert valido is None and "estilo_elegido" in errores


def test_la_plataforma_informa_que_estilos_tienen_plantillas() -> None:
    from fastapi.testclient import TestClient

    from api.ejecuciones import GestorEjecuciones
    from api.main import create_app

    with TestClient(create_app(lambda: GestorEjecuciones(1))) as cliente:
        cuerpo = cliente.get("/plataforma").json()
    disponibles = {e["estilo"]: e["plantillas"] for e in cuerpo["estilos"]}
    assert disponibles["por_capas"] is True
    assert set(disponibles) == {s.value for s in CATALOGO_ESTILOS}


def test_un_nulo_escrito_como_texto_es_una_eleccion_vacia() -> None:
    """Visto con deepseek-flash: 'null' entre comillas no debe gastar un intento."""
    datos = arq_valido()
    datos["estilo_elegido"] = "null"
    decision = DecisionArquitectonica.model_validate(datos)
    assert decision.estilo_elegido is None
