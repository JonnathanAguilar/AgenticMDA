"""Pruebas del instrumento de mutacion del contrato (OE1)."""

from __future__ import annotations

import pytest

from benchmarks.mutaciones import (
    CATALOGO,
    ClaseDefecto,
    MutacionInaplicable,
    evaluar,
    referencias_de_prueba,
    resumir,
    validar,
)


@pytest.fixture(scope="module")
def refs():
    return referencias_de_prueba()


def test_los_identificadores_son_unicos() -> None:
    identificadores = [m.identificador for m in CATALOGO]
    assert len(identificadores) == len(set(identificadores))


def test_hay_mutaciones_de_cada_clase_en_cada_capa() -> None:
    celdas = {(m.capa, m.clase) for m in CATALOGO}
    for capa in ("CIM", "PIM", "PSM", "CODE"):
        for clase in (ClaseDefecto.ESTRUCTURAL, ClaseDefecto.COHERENCIA, ClaseDefecto.SEMANTICA):
            assert (capa, clase) in celdas, (capa, clase)


@pytest.mark.parametrize("mutacion", CATALOGO, ids=lambda m: m.identificador)
def test_cada_mutacion_altera_su_referencia(mutacion, refs) -> None:
    mutacion.aplicar(refs[mutacion.capa.lower()])


def test_una_mutacion_que_no_altera_nada_es_inaplicable(refs) -> None:
    from benchmarks.mutaciones import Mutacion

    nula = Mutacion("X-00", "CIM", ClaseDefecto.ESTRUCTURAL, "no hace nada", lambda a: None)
    with pytest.raises(MutacionInaplicable):
        nula.aplicar(refs["cim"])


def test_el_contrato_no_tiene_falsos_negativos(refs) -> None:
    resumen = resumir(evaluar(refs))

    assert resumen["falsos_negativos"] == []
    assert resumen["esperadas"]["tasa"] == 1.0


@pytest.mark.parametrize(
    "mutacion",
    [m for m in CATALOGO if m.clase is ClaseDefecto.SEMANTICA and m.capa == "CIM"],
    ids=lambda m: m.identificador,
)
def test_las_mutaciones_semanticas_del_cim_son_artefactos_validos(mutacion, refs) -> None:
    """El CIM es lenguaje natural: su significado no se comprueba sin un modelo (limite declarado)."""
    mutado = mutacion.aplicar(refs[mutacion.capa.lower()])

    assert validar(mutacion.capa, mutado, refs) is None


@pytest.mark.parametrize(
    "mutacion",
    [m for m in CATALOGO if m.clase is ClaseDefecto.SEMANTICA and m.capa == "CODE"],
    ids=lambda m: m.identificador,
)
def test_las_mutaciones_semanticas_del_codigo_se_detectan(mutacion, refs) -> None:
    """R4: el codigo no devuelve antes de hacer nada ni escribe sin confirmar."""
    mutado = mutacion.aplicar(refs[mutacion.capa.lower()])

    assert validar(mutacion.capa, mutado, refs) is not None


@pytest.mark.parametrize(
    "mutacion",
    [m for m in CATALOGO if m.clase is ClaseDefecto.SEMANTICA and m.capa == "PSM"],
    ids=lambda m: m.identificador,
)
def test_las_mutaciones_semanticas_de_un_psm_derivado_se_detectan(mutacion, refs) -> None:
    """R4: un PSM derivado del PIM se compara con su derivacion con las mismas marcas."""
    from services.transformaciones.cim_a_pim import ensamblar_pim
    from services.transformaciones.pim_a_psm import pim_a_psm

    pim = ensamblar_pim(refs["pim"], refs["cim"])
    psm, _ = pim_a_psm(pim)
    derivadas = {**refs, "pim": pim, "psm": psm, "psm_a_mano": False}
    assert validar("PSM", psm, derivadas) is None
    try:
        mutado = mutacion.aplicar(psm)
    except StopIteration:
        pytest.skip("la mutacion no se aplica a este PSM")
    assert validar("PSM", mutado, derivadas) is not None
