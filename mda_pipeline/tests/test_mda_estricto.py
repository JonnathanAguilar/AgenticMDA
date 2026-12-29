"""MDA estricto (ADR-039): cada transformacion lee solo la capa anterior."""

from __future__ import annotations

import inspect

from agents.code_agent import build_user_prompt, generar_candidato, generate_code, puntos_para_el_modelo
from graph.pipeline import build_layer_registry
from schemas.state import LayerName
from services.transformaciones.cim_a_pim import desensamblar_pim, ensamblar_pim
from services.transformaciones.pim_a_psm import pim_a_psm
from services.vista_psm import permisos_del_psm
from tests.fixtures.artefactos import pim_valido
from tests.test_cim_schema import cim_valido


def _registro(**kwargs):
    from agents.prompts import AGENTES, paquete_generico

    return build_layer_registry(
        macro_qa=False, prompts={a: paquete_generico(a) for a in AGENTES}, **kwargs
    )


# --------------------------------------------------------------------------
# La cadena de capas
# --------------------------------------------------------------------------


def test_las_marcas_sobre_el_pim_se_deciden_antes_del_psm() -> None:
    """ARQ y PATRONES marcan el PIM; la transformacion al PSM las aplica."""
    orden = [spec.layer for spec in _registro(omitir_arq=False, omitir_patrones=False)]

    assert orden.index(LayerName.PIM) < orden.index(LayerName.ARQ) < orden.index(LayerName.PSM)
    assert orden.index(LayerName.PIM) < orden.index(LayerName.PATRONES) < orden.index(LayerName.PSM)
    assert orden.index(LayerName.PSM) == orden.index(LayerName.CODE) - 1


def test_el_codigo_solo_recibe_el_psm() -> None:
    """Las entradas publicas del CODE no aceptan el PIM, el CIM ni PATRONES."""
    prohibidos = {"pim", "cim", "patrones"}
    for funcion in (generar_candidato, generate_code, build_user_prompt, puntos_para_el_modelo):
        parametros = set(inspect.signature(funcion).parameters)
        assert not parametros & prohibidos, f"{funcion.__name__} recibe {parametros & prohibidos}"


def test_el_nodo_del_codigo_no_lee_otras_capas_del_estado(monkeypatch) -> None:
    """El nodo pasa al generador el PSM y nada mas del estado."""
    from graph import nodes

    recibidos: dict = {}

    def generar(**kwargs):
        recibidos.update(kwargs)
        raise RuntimeError("basta con ver los argumentos")

    import agents.code_agent as code_agent

    monkeypatch.setattr(code_agent, "generar_candidato", generar)
    spec = next(s for s in _registro() if s.layer is LayerName.CODE)
    nodo = nodes.make_code_node(spec)
    estado = {"run_id": "", "psm": {"pila": "x"}, "pim": {"no": "leer"}, "cim": {"no": "leer"}, "attempts": {}}
    try:
        nodo(estado)
    except RuntimeError:
        pass

    assert recibidos["psm"] == {"pila": "x"}
    assert not {"pim", "cim", "patrones"} & set(recibidos)


def test_el_contexto_de_validacion_del_codigo_sale_del_psm() -> None:
    from graph.pipeline import contexto_de_capa

    psm, _ = pim_a_psm(ensamblar_pim(pim_valido(), cim_valido()))
    contexto = contexto_de_capa(LayerName.CODE, {"psm": psm, "pim": {"otro": True}})

    assert contexto["pim"]["operaciones"] == psm["modelo_logico"]["operaciones"]


# --------------------------------------------------------------------------
# Lo que el PIM deriva del CIM y lo que el PSM lleva al codigo
# --------------------------------------------------------------------------


def test_el_pim_ensamblado_trae_el_acceso_y_el_vocabulario_del_cim() -> None:
    cim, pim = cim_valido(), pim_valido()

    completo = ensamblar_pim(pim, cim)

    assert completo["dominio"] == cim["dominio"]
    terminos = {t["identificador"]: t["termino"] for t in cim["glosario"]}
    assert completo["terminos"] == {e["identificador"]: terminos[e["identificador"]] for e in pim["entidades"] if e["identificador"] in terminos}
    assert desensamblar_pim(completo) == pim


def test_el_psm_lleva_los_contratos_el_acceso_y_las_etiquetas() -> None:
    cim, pim = cim_valido(), pim_valido()
    completo = ensamblar_pim(pim, cim)

    psm, _ = pim_a_psm(completo)

    assert [o["identificador"] for o in psm["modelo_logico"]["operaciones"]] == [
        o["identificador"] for o in pim["operaciones"]
    ]
    assert psm["presentacion"]["dominio"] == cim["dominio"]
    assert psm["presentacion"]["etiquetas"] == completo["terminos"]
    if completo["acceso"]:
        assert psm["seguridad"]["roles"] == completo["acceso"]["roles"]
        assert permisos_del_psm(psm).identificadores == [r["identificador"] for r in completo["acceso"]["roles"]]


def test_las_politicas_strategy_viajan_en_el_psm() -> None:
    pim = pim_valido()
    operacion = pim["operaciones"][0]["identificador"]
    patrones = {
        "estrategias": [
            {"regla": "RN-01", "operaciones": [operacion], "enunciado": "Regla", "aplicar": True},
            {"regla": "RN-02", "operaciones": [operacion], "aplicar": False},
        ]
    }

    psm, _ = pim_a_psm(pim, patrones=patrones)

    assert psm["politicas"] == [
        {"regla": "RN-01", "operaciones": [operacion], "enunciado": "Regla", "variantes": []}
    ]


def test_el_codigo_desde_el_psm_es_identico_al_de_antes_de_m1() -> None:
    """M1 cambia de donde lee el M2T, no lo que genera: mismo proyecto, archivo por archivo."""
    from services.m2t_service import render_esqueleto
    from services.transformaciones.cuerpos import derivar_cuerpos

    cim, pim = cim_valido(), pim_valido()
    operacion = pim["operaciones"][0]["identificador"]
    patrones = {"estrategias": [{"regla": "RN-01", "operaciones": [operacion], "enunciado": "Regla", "aplicar": True}]}
    psm, _ = pim_a_psm(ensamblar_pim(pim, cim), patrones=patrones)

    solo_psm = render_esqueleto(psm, derivadas=derivar_cuerpos(psm).derivadas)
    # Antes de M1: un PSM sin las secciones nuevas, y el PIM, el CIM y PATRONES aparte.
    nuevas = ("modelo_logico", "seguridad", "presentacion", "politicas")
    psm_anterior = {k: v for k, v in psm.items() if k not in nuevas}
    como_antes = render_esqueleto(
        psm_anterior, pim, patrones, cim, derivar_cuerpos(psm_anterior, pim, patrones).derivadas
    )

    assert solo_psm.keys() == como_antes.keys()
    distintos = [ruta for ruta in solo_psm if solo_psm[ruta] != como_antes[ruta]]
    assert distintos == []


def test_los_check_de_las_invariantes_los_agrega_la_transformacion() -> None:
    """D8: el validador del PSM ya no modifica el modelo; solo comprueba."""
    import pytest
    from pydantic import ValidationError

    from schemas.layers.psm import PSMArtifact, contexto_psm

    pim = pim_valido()
    producto = next(e for e in pim["entidades"] if e["identificador"] == "product")
    producto["invariantes"] = [{"texto": "El stock no es negativo.", "ocl": "self.stock_quantity >= 0", "origen_cim": "RN-01"}]
    psm, _ = pim_a_psm(pim)
    de_invariantes = [
        r for t in psm["tablas"] for r in t.get("restricciones", []) if r.get("origen_cim") == "RN-01"
    ]
    assert de_invariantes and de_invariantes[0]["expresion"] == "stock_quantity >= 0"

    for tabla in psm["tablas"]:
        tabla["restricciones"] = [r for r in tabla.get("restricciones", []) if r.get("origen_cim") != "RN-01"]
    with pytest.raises(ValidationError, match="no tienen su CHECK"):
        PSMArtifact.model_validate(psm, context=contexto_psm(pim))
