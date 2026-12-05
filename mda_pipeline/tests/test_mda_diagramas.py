"""Diagramas UML (Mermaid) del PIM y del PSM (M4b, A3)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from services.mda.diagramas import atributo_uml, diagrama_pim, diagrama_psm, multiplicidades, operacion_uml
from services.transformaciones.cim_a_pim import ensamblar_pim
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.fixtures.artefactos import cim_valido, pim_valido
from tests.test_cabecera_detalle import pim_comercio

REGRESION_M4 = Path(__file__).resolve().parents[2] / "evaluacion" / "regresion" / "M4"
# Los mismos casos los prueba la interfaz (`mda_ui/src/__tests__/modelo-visual.test.ts`).
CASOS_MULTIPLICIDAD = json.loads(
    (Path(__file__).resolve().parent / "fixtures" / "multiplicidades.json").read_text(encoding="utf-8")
)


def _pares() -> list[tuple[dict[str, Any], dict[str, Any]]]:
    pim = ensamblar_pim(pim_valido(), cim_valido())
    pares = [(pim, pim_a_psm(pim)[0]), (pim_comercio(), pim_a_psm(pim_comercio())[0])]
    for ruta in sorted(REGRESION_M4.glob("*/c*/pim.json")):
        pares.append(
            (
                json.loads(ruta.read_text(encoding="utf-8")),
                json.loads((ruta.parent / "psm.json").read_text(encoding="utf-8")),
            )
        )
    return pares


@pytest.mark.parametrize("caso", CASOS_MULTIPLICIDAD, ids=lambda c: c["nombre"])
def test_multiplicidades(caso: dict[str, Any]) -> None:
    compuestas = {tuple(p) for p in caso["composiciones"]}
    assert list(multiplicidades(caso["relacion"], compuestas)) == caso["esperado"]


@pytest.mark.parametrize(("pim", "psm"), _pares())
def test_el_diagrama_del_pim_tiene_todas_las_entidades_y_relaciones(pim: dict[str, Any], psm: dict[str, Any]) -> None:
    texto = diagrama_pim(pim, psm.get("politicas"))
    assert texto.startswith("classDiagram\n")
    for entidad in pim["entidades"]:
        assert f"class {entidad['identificador']} {{" in texto
        for atributo in entidad["atributos"]:
            assert atributo_uml(atributo) in texto
    for operacion in pim["operaciones"]:
        assert operacion_uml(operacion) in texto
    for relacion in pim["relaciones"]:
        assert f": {relacion['identificador']}\n" in texto
        assert f"{relacion['origen']} \"" in texto


@pytest.mark.parametrize(("pim", "psm"), _pares())
def test_el_diagrama_del_psm_tiene_todas_las_tablas_y_claves(pim: dict[str, Any], psm: dict[str, Any]) -> None:
    texto = diagrama_psm(psm)
    assert texto.startswith("erDiagram\n")
    for tabla in psm["tablas"]:
        assert f"  {tabla['nombre']} {{" in texto
        for clave in tabla["claves_foraneas"]:
            assert f"{clave['tabla_referenciada']} : \"{clave['columna']}\"" in texto


def test_la_cabecera_detalle_es_una_composicion() -> None:
    texto = diagrama_pim(pim_comercio())
    # La venta recibe sus lineas como lista: composicion, con la cabecera obligatoria.
    assert 'sale "1" *-- ' in texto and " sale_line : " in texto
    assert "<<entity>>" in texto


def test_las_invariantes_van_como_notas_y_las_politicas_como_estereotipo() -> None:
    pim = pim_comercio()
    con_invariante = next(e for e in pim["entidades"] if e.get("invariantes"))
    operacion = next(o for o in pim["operaciones"] if o["entidad_propietaria"] == con_invariante["identificador"])
    texto = diagrama_pim(pim, [{"regla": "RN-01", "operaciones": [operacion["identificador"]]}])
    assert f'note for {con_invariante["identificador"]} "inv ' in texto
    assert "<<entity, strategy>>" in texto
