"""Metamodelos Ecore derivados de los esquemas Pydantic (M4b, A1)."""

from __future__ import annotations

import typing
from pathlib import Path

import pytest
from pydantic import BaseModel
from pyecore.ecore import EAttribute, EClass, EEnum, EReference
from pyecore.resources import URI, ResourceSet

from services.mda.ecore import (
    ANOTACION_TRAZA,
    CAPAS,
    ENTRADA_DE_MAPA,
    REFERENCIAS,
    TRAZAS,
    metamodelo,
    nombre_de_clase,
    textos_ecore,
)

METAMODELOS = Path(__file__).resolve().parents[1] / "metamodelos"


def _clases_alcanzables(raiz: type[BaseModel]) -> set[type[BaseModel]]:
    """Las clases de Pydantic que un artefacto de la capa puede contener."""
    vistas: set[type[BaseModel]] = set()
    pendientes = [raiz]
    while pendientes:
        cls = pendientes.pop()
        if cls in vistas:
            continue
        vistas.add(cls)
        pendientes += [b for b in cls.__bases__ if issubclass(b, BaseModel) and b is not BaseModel]
        for campo in cls.model_fields.values():
            pila = [campo.annotation]
            while pila:
                tipo = pila.pop()
                if isinstance(tipo, type) and issubclass(tipo, BaseModel):
                    pendientes.append(tipo)
                pila += list(typing.get_args(tipo))
    return vistas


def test_los_ecore_confirmados_coinciden_con_los_derivados() -> None:
    """Si falla, un esquema cambio: `python scripts/generar_ecore.py` y confirmar."""
    for nombre, texto in textos_ecore().items():
        confirmado = (METAMODELOS / nombre).read_text(encoding="utf-8")
        assert confirmado == texto, f"metamodelos/{nombre} esta desincronizado con los esquemas"


@pytest.mark.parametrize("capa", list(CAPAS))
def test_cada_campo_de_pydantic_tiene_su_elemento_ecore(capa: str) -> None:
    for cls in _clases_alcanzables(CAPAS[capa]):
        eclase = next(
            (p.getEClassifier(nombre_de_clase(cls)) for p in map(metamodelo, CAPAS) if p.getEClassifier(nombre_de_clase(cls))),
            None,
        )
        assert isinstance(eclase, EClass), cls.__name__
        nombres = {f.name for f in eclase.eAllStructuralFeatures()}
        assert set(cls.model_fields) == nombres, cls.__name__


def test_la_raiz_de_cada_capa_es_concreta_y_sus_bases_abstractas() -> None:
    assert not metamodelo("pim").getEClassifier("PIMCompleto").abstract
    assert metamodelo("pim").getEClassifier("PIMArtifact").abstract
    assert metamodelo("pim").getEClassifier("PIMArtifact") in metamodelo("pim").getEClassifier("PIMCompleto").eSuperTypes
    assert metamodelo("cim").getEClassifier("NucleoNegocio").abstract
    funcional = metamodelo("cim").getEClassifier("RequisitoFuncional")
    assert [s.name for s in funcional.eSuperTypes] == ["RequisitoFuncionalAprobado"]


def test_tipos_multiplicidades_y_enumeraciones() -> None:
    pim = metamodelo("pim")
    atributo = pim.getEClassifier("Atributo")
    tipo = atributo.findEStructuralFeature("tipo_logico")
    assert isinstance(tipo, EAttribute) and isinstance(tipo.eType, EEnum)
    assert "mes" in [l.name for l in tipo.eType.eLiterals]
    assert tipo.lowerBound == 1
    # `valor_inicial: str | None`: opcional.
    assert atributo.findEStructuralFeature("valor_inicial").lowerBound == 0
    # `atributos: list[Atributo] = Field(min_length=1)`: contencion 1..*.
    atributos = pim.getEClassifier("EntidadLogica").findEStructuralFeature("atributos")
    assert isinstance(atributos, EReference) and atributos.containment
    assert (atributos.lowerBound, atributos.upperBound) == (1, -1)
    # `longitud: int | None`: el tipo objeto, que admite nulo.
    longitud = metamodelo("psm").getEClassifier("Columna").findEStructuralFeature("longitud")
    assert longitud.eType.name == "EIntegerObject"
    # Un literal con espacio cambia de nombre y conserva su valor en una anotacion.
    accion = metamodelo("psm").getEClassifier("AccionIntegridad")
    assert "SET_NULL" in [l.name for l in accion.eLiterals]


def test_las_referencias_por_identificador_son_referencias_mof() -> None:
    for (clase, campo), (destino, _) in REFERENCIAS.items():
        eclase = next(p.getEClassifier(clase) for p in map(metamodelo, CAPAS) if p.getEClassifier(clase))
        propiedad = eclase.findEStructuralFeature(campo)
        assert isinstance(propiedad, EReference) and not propiedad.containment, (clase, campo)
        assert propiedad.eType.name == destino


def test_las_trazas_entre_capas_quedan_anotadas() -> None:
    for (clase, campo), (capa, elemento) in TRAZAS.items():
        eclase = next(p.getEClassifier(clase) for p in map(metamodelo, CAPAS) if p.getEClassifier(clase))
        anotacion = eclase.findEStructuralFeature(campo).getEAnnotation(ANOTACION_TRAZA)
        assert anotacion is not None and anotacion.details["capa"] == capa
        assert anotacion.details["elemento"] == elemento


def test_los_mapas_siguen_la_convencion_de_emf() -> None:
    terminos = metamodelo("pim").getEClassifier("PIMCompleto").findEStructuralFeature("terminos")
    assert terminos.containment and terminos.upperBound == -1
    assert terminos.eType.instanceClassName == ENTRADA_DE_MAPA
    assert {f.name for f in terminos.eType.eStructuralFeatures} == {"key", "value"}


def test_el_psm_usa_las_clases_del_pim_sin_copiarlas() -> None:
    entidades = metamodelo("psm").getEClassifier("ModeloLogicoPSM").findEStructuralFeature("entidades")
    assert entidades.eType is metamodelo("pim").getEClassifier("EntidadLogica")
    assert metamodelo("psm").getEClassifier("EntidadLogica") is None
    assert 'href="pim.ecore#//EntidadLogica"' in textos_ecore()["psm.ecore"]


def test_los_ecore_confirmados_se_cargan_con_pyecore() -> None:
    conjunto = ResourceSet()
    psm = conjunto.get_resource(URI(str(METAMODELOS / "psm.ecore"))).contents[0]
    entidades = psm.getEClassifier("ModeloLogicoPSM").findEStructuralFeature("entidades")
    # La referencia a pim.ecore se resuelve al cargarlo.
    assert entidades.eType.name == "EntidadLogica"
    assert {p.name for p in (conjunto.get_resource(URI(str(METAMODELOS / f"{c}.ecore"))).contents[0] for c in CAPAS)} == set(CAPAS)
