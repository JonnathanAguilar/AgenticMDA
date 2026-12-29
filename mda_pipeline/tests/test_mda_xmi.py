"""Exportacion e importacion de modelos en XMI (M4b, A2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pyecore.resources import URI, ResourceSet

from services.mda.ecore import CAPAS, URIEnMemoria
from services.mda.xmi import a_xmi, desde_xmi
from services.transformaciones.cim_a_pim import ensamblar_pim
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.fixtures.artefactos import cim_valido, pim_valido, psm_hexagonal, psm_valido
from tests.test_cabecera_detalle import pim_comercio

METAMODELOS = Path(__file__).resolve().parents[1] / "metamodelos"
REGRESION_M4 = Path(__file__).resolve().parents[2] / "evaluacion" / "regresion" / "M4"


def _pim_completo() -> dict[str, Any]:
    return _normalizado("pim", ensamblar_pim(pim_valido(), cim_valido()))


def _fixtures() -> list[tuple[str, dict[str, Any]]]:
    pim = _pim_completo()
    comercio = _normalizado("pim", pim_comercio())
    artefactos = [
        ("cim", cim_valido()),
        ("pim", pim),
        ("pim", comercio),
        ("psm", pim_a_psm(pim)[0]),
        ("psm", pim_a_psm(comercio)[0]),
        ("psm", psm_valido()),
        ("psm", psm_hexagonal()),
    ]
    # Como los guarda el pipeline: normalizados por su esquema.
    return [(capa, _normalizado(capa, a)) for capa, a in artefactos]


def _corridas() -> list[Path]:
    return sorted(REGRESION_M4.glob("*/c*/cim.json"))


def _normalizado(capa: str, artefacto: dict[str, Any]) -> dict[str, Any]:
    return CAPAS[capa].model_validate(artefacto).model_dump(mode="json")


def _sin_vacios(valor: Any) -> Any:
    """Sin los None ni las colecciones vacias: el XMI no escribe lo que no tiene valor."""
    if isinstance(valor, dict):
        return {k: _sin_vacios(v) for k, v in valor.items() if v is not None and v != [] and v != {}}
    if isinstance(valor, list):
        return [_sin_vacios(v) for v in valor]
    return valor


@pytest.mark.parametrize(("capa", "artefacto"), _fixtures())
def test_el_viaje_json_xmi_json_devuelve_el_mismo_artefacto(capa: str, artefacto: dict[str, Any]) -> None:
    vuelta = desde_xmi(capa, a_xmi(capa, artefacto))
    assert _sin_vacios(vuelta) == _sin_vacios(artefacto)
    assert _normalizado(capa, vuelta) == artefacto


@pytest.mark.skipif(not REGRESION_M4.is_dir(), reason="sin las corridas de la regresion de M4")
@pytest.mark.parametrize("corrida", _corridas(), ids=lambda p: f"{p.parent.parent.name}-{p.parent.name}")
def test_el_viaje_sobre_las_corridas_de_m4(corrida: Path) -> None:
    """Tambien las tres que una regla posterior a su corrida rechazaria (medio c1, c3 y c4)."""
    for capa in CAPAS:
        ruta = corrida.parent / f"{capa}.json"
        if not ruta.is_file():
            continue
        artefacto = json.loads(ruta.read_text(encoding="utf-8"))
        vuelta = desde_xmi(capa, a_xmi(capa, artefacto))
        assert _sin_vacios(vuelta) == _sin_vacios(_categorias_de_2023(artefacto)), capa


def _categorias_de_2023(artefacto: dict[str, Any]) -> dict[str, Any]:
    """Las corridas de M4 usan los nombres de ISO/IEC 25010:2011; el XMI, los de 2023."""
    from schemas.layers.requisitos import CATEGORIAS_2011

    return {
        **artefacto,
        "requisitos_no_funcionales": [
            {**r, "categoria": CATEGORIAS_2011[r["categoria"]].value if r.get("categoria") in CATEGORIAS_2011 else r.get("categoria")}
            for r in artefacto.get("requisitos_no_funcionales", [])
        ],
    } if "requisitos_no_funcionales" in artefacto else artefacto


def test_lo_que_el_metamodelo_no_admite_no_se_exporta() -> None:
    pim = _pim_completo()
    with pytest.raises(ValueError, match="'binario' no es un literal de TipoLogico"):
        a_xmi("pim", {**pim, "entidades": [{**pim["entidades"][0], "atributos": [
            {**pim["entidades"][0]["atributos"][0], "tipo_logico": "binario"}]}, *pim["entidades"][1:]]})
    with pytest.raises(ValueError, match=r"no declara \['color'\]"):
        a_xmi("pim", {**pim, "color": "rojo"})
    with pytest.raises(ValueError, match="PIMCompleto.resumen es obligatorio"):
        a_xmi("pim", {**pim, "resumen": None})
    with pytest.raises(ValueError, match="no es de tipo EBoolean"):
        a_xmi("pim", {**pim, "relaciones": [{**pim["relaciones"][0], "obligatoria": "si"}]})


def test_el_xmi_se_carga_contra_los_ecore_confirmados() -> None:
    """Con un ResourceSet nuevo que solo conoce los `.ecore` del repo, como Eclipse."""
    pim = _pim_completo()
    for capa, artefacto in (("pim", pim), ("psm", pim_a_psm(pim)[0]), ("cim", cim_valido())):
        conjunto = ResourceSet()
        for c in CAPAS:
            paquete = conjunto.get_resource(URI(str(METAMODELOS / f"{c}.ecore"))).contents[0]
            conjunto.metamodel_registry[paquete.nsURI] = paquete
        recurso = conjunto.get_resource(URIEnMemoria(f"{capa}.xmi", a_xmi(capa, artefacto).encode("utf-8")))
        raiz = recurso.contents[0]
        assert raiz.eClass.name == CAPAS[capa].__name__
        if capa == "pim":
            relacion = raiz.relaciones[0]
            # La referencia es al objeto entidad, no a su identificador.
            assert relacion.origen.eClass.name == "EntidadLogica"
            assert relacion.origen.identificador == pim["relaciones"][0]["origen"]


def test_el_xmi_declara_su_metamodelo_y_usa_referencias() -> None:
    pim = _pim_completo()
    xmi = a_xmi("pim", pim)
    assert 'xsi:schemaLocation="http://ucuenca.edu.ec/agenticmda/pim pim.ecore"' in xmi
    assert 'origen="//@entidades.' in xmi
    psm = a_xmi("psm", pim_a_psm(pim)[0])
    assert 'tabla_referenciada="//@tablas.' in psm


def test_una_referencia_rota_no_se_exporta() -> None:
    pim = _pim_completo()
    psm = pim_a_psm(pim)[0]
    psm["modelo_logico"]["relaciones"][0]["origen"] = "fantasma"
    with pytest.raises(ValueError, match="'fantasma' no es ningun EntidadLogica"):
        a_xmi("psm", psm)


def test_un_xmi_de_otra_capa_se_rechaza() -> None:
    with pytest.raises(ValueError, match="no es un modelo PSM"):
        desde_xmi("psm", a_xmi("cim", cim_valido()))
