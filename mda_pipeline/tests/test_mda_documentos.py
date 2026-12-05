"""Los documentos de conformidad con la OMG siguen al codigo (M4b, A4-A6)."""

from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest

from services.ocl.comprobador import OPERACIONES
from services.ocl.sintaxis import GRAMATICA

DOCS = Path(__file__).resolve().parents[1] / "docs"
OCL = (DOCS / "mda" / "ocl.md").read_text(encoding="utf-8")
QVT = (DOCS / "mda" / "qvt-pim-psm.md").read_text(encoding="utf-8")


def _ebnf() -> str:
    return re.search(r"```ebnf\n(.*?)```", OCL, re.S).group(1)


def test_cada_terminal_de_la_gramatica_esta_en_el_ebnf() -> None:
    terminales = set(re.findall(r'"([^"]+)"', GRAMATICA))
    faltan = sorted(t for t in terminales if f'"{t}"' not in _ebnf())
    assert not faltan, f"ocl.md no transcribe estos terminales de GRAMATICA: {faltan}"


def test_las_reglas_de_la_gramatica_estan_en_el_ebnf() -> None:
    reglas = set(re.findall(r"^\??(\w+):", GRAMATICA, re.M)) - {"start"}
    definidas = set(re.findall(r"^(\w+)\s+::=", _ebnf(), re.M))
    assert reglas <= definidas, sorted(reglas - definidas)


def test_cada_operacion_de_coleccion_admitida_esta_documentada() -> None:
    faltan = sorted(o for o in OPERACIONES if f"`{o}`" not in OCL and f"->{o}" not in OCL)
    assert not faltan, faltan


def _implementaciones() -> list[str]:
    return [
        ruta
        for linea in QVT.splitlines()
        if linea.startswith("**Implementa:**")
        for ruta in re.findall(r"`([\w.]+)`", linea)
    ]


@pytest.mark.parametrize("ruta", _implementaciones())
def test_cada_relacion_qvt_nombra_una_funcion_que_existe(ruta: str) -> None:
    modulo, _, nombre = ruta.rpartition(".")
    assert callable(getattr(importlib.import_module(modulo), nombre, None)), ruta


def test_estan_las_relaciones_del_plan() -> None:
    for relacion in (
        "EntidadATabla", "AtributoAColumna", "RelacionAClaveForanea", "InvarianteACheck",
        "OperacionARuta", "AccesoASeguridad", "PoliticaStrategy", "MarcaDeColumna",
    ):
        assert re.search(rf"relation {relacion}\b", QVT), relacion
    # Cada relacion lleva su implementacion inmediatamente despues.
    assert len(_implementaciones()) >= len(re.findall(r"\brelation \w+", QVT))


@pytest.mark.parametrize(
    "documento",
    [DOCS / "mda" / "ocl.md", DOCS / "mda" / "qvt-pim-psm.md", DOCS / "mda" / "conformidad-omg.md",
     DOCS / "decisiones" / "ADR-043-conformidad-omg.md"],
    ids=lambda p: p.name,
)
def test_los_enlaces_relativos_existen(documento: Path) -> None:
    texto = documento.read_text(encoding="utf-8")
    rotos = [
        destino
        for destino in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", texto)
        if not destino.startswith("http") and not (documento.parent / destino).exists()
    ]
    assert not rotos, rotos
