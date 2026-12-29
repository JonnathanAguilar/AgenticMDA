"""Pruebas de la calidad por emparejamiento de nombres canonicos (OE3)."""

from __future__ import annotations

import copy

import pytest

from benchmarks.metricas import (
    Puntaje,
    Resolutor,
    asociacion_canonica,
    canon,
    evaluar_artefacto,
    puntuar,
    resolutor_de,
    ruta_normalizada,
    termino_objeto,
)
from tests.fixtures.artefactos import cim_valido, pim_valido, psm_valido


@pytest.fixture
def refs():
    return {"cim": cim_valido(), "pim": pim_valido(), "psm": psm_valido()}


# --------------------------------------------------------------------------
# Piezas
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [("Línea de Venta", "linea_de_venta"), ("invoice-number", "invoice_number"), ("  Año  ", "ano")],
)
def test_canon(texto: str, esperado: str) -> None:
    assert canon(texto) == esperado


def test_el_resolutor_solo_aplica_alias_declarados() -> None:
    resolver = Resolutor({"Comprobante": "invoice"})

    assert resolver("comprobante") == "invoice"
    assert resolver("recibo") == "recibo"  # sin alias no hay parecido que valga


def test_puntuar_es_por_multiconjunto() -> None:
    puntaje = puntuar(["a", "a", "b", "x"], ["a", "b", "c"])

    assert (puntaje.generados, puntaje.referencia, puntaje.aciertos) == (4, 3, 2)
    assert puntaje.precision == 0.5
    assert puntaje.recall == pytest.approx(2 / 3)


def test_casos_limite_de_precision_y_recall() -> None:
    assert Puntaje(0, 0, 0).f1 == 1.0  # nada que producir y nada producido
    assert Puntaje(0, 3, 0).precision == 0.0
    assert Puntaje(2, 0, 0).recall == 0.0


def test_el_termino_objeto_tolera_el_plural_regular() -> None:
    cim = cim_valido()
    resolver = resolutor_de(cim)

    assert termino_objeto("Quiero anular las facturas del mes", cim["glosario"], resolver) == "invoice"
    assert termino_objeto("Quiero ver el comprobante", cim["glosario"], resolver) == "invoice"
    # Gana el que aparece primero.
    assert termino_objeto("Registrar productos de un cliente", cim["glosario"], resolver) == "product"
    assert termino_objeto("Quiero cerrar la caja", cim["glosario"], resolver) == ""


def test_una_relacion_y_su_inversa_son_la_misma() -> None:
    assert asociacion_canonica("invoice", "customer", "muchos_a_uno") == asociacion_canonica(
        "customer", "invoice", "uno_a_muchos"
    )


def test_la_ruta_se_normaliza() -> None:
    assert ruta_normalizada("/Invoices/{invoice_number}/") == "/invoices/{param}"
    assert ruta_normalizada("/invoices/{id}") == "/invoices/{param}"


# --------------------------------------------------------------------------
# Evaluacion de artefactos
# --------------------------------------------------------------------------


@pytest.mark.parametrize("agente", ["CIM", "PIM", "PSM"])
def test_la_referencia_frente_a_si_misma_puntua_uno(agente: str, refs) -> None:
    resultado = evaluar_artefacto(agente, refs[agente.lower()], refs)

    assert resultado["total"]["f1"] == 1.0
    assert all(p["f1"] == 1.0 for p in resultado["por_tipo"].values())


def test_una_entidad_inventada_baja_la_precision_y_no_el_recall(refs) -> None:
    pim = copy.deepcopy(refs["pim"])
    extra = copy.deepcopy(pim["entidades"][0])
    extra["identificador"] = "supplier"
    pim["entidades"].append(extra)

    clases = evaluar_artefacto("PIM", pim, refs)["por_tipo"]["clases"]

    assert clases["recall"] == 1.0
    assert clases["precision"] == 0.75


def test_una_ruta_omitida_baja_el_recall_y_no_la_precision(refs) -> None:
    psm = copy.deepcopy(refs["psm"])
    psm["rutas"] = psm["rutas"][:2]

    rutas = evaluar_artefacto("PSM", psm, refs)["por_tipo"]["rutas"]

    assert rutas["precision"] == 1.0
    assert rutas["recall"] == pytest.approx(2 / 3, abs=1e-4)


def test_la_cardinalidad_forma_parte_de_la_clave_de_la_asociacion(refs) -> None:
    pim = copy.deepcopy(refs["pim"])
    pim["relaciones"][0]["cardinalidad"] = "muchos_a_muchos"

    resultado = evaluar_artefacto("PIM", pim, refs)

    assert resultado["por_tipo"]["asociaciones"]["aciertos"] == 1
    # Relaciono los mismos pares, pero uno con otra multiplicidad.
    assert resultado["acierto_multiplicidad"] == 0.5


def test_un_sinonimo_del_glosario_empareja_un_termino_renombrado(refs) -> None:
    cim = copy.deepcopy(refs["cim"])
    cim["glosario"][0]["identificador"] = "comprobante"

    sin_tabla = evaluar_artefacto("CIM", cim, refs)["por_tipo"]["glosario"]

    # 'comprobante' es sinonimo declarado de 'invoice' en el glosario de referencia.
    assert sin_tabla["aciertos"] == 3


def test_la_tabla_explicita_empareja_lo_que_el_glosario_no_declara(refs) -> None:
    pim = copy.deepcopy(refs["pim"])
    pim["entidades"][1]["atributos"][1]["nombre"] = "price"

    sin = evaluar_artefacto("PIM", pim, refs)["por_tipo"]["atributos"]["aciertos"]
    con = evaluar_artefacto("PIM", pim, refs, {"price": "unit_price"})["por_tipo"]["atributos"]["aciertos"]

    assert con == sin + 1


def test_la_historia_anotada_en_la_referencia_usa_su_clave(refs) -> None:
    ref = copy.deepcopy(refs)
    ref["cim"]["historias_usuario"][2]["_clave_objeto"] = "invoice"

    resultado = evaluar_artefacto("CIM", refs["cim"], ref)["por_tipo"]["historias"]

    # La generada extrae 'ninguno' de "ver el total vendido"; la referencia anota 'invoice'.
    assert resultado["aciertos"] == 2


def test_el_code_no_se_mide_con_f1(refs) -> None:
    with pytest.raises(ValueError, match="Macro-QA|P/R/F1"):
        evaluar_artefacto("CODE", {}, refs)
