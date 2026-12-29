"""CRUD de los catalogos (reunion 03): refinamiento determinista PIM -> PIM, sin LLM."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agents.base import validate_candidate
from schemas.layers.pim import PIMArtifact
from services.transformaciones.cim_a_pim import ensamblar_pim
from services.transformaciones.crud import PREFIJO, completar_crud, maestras
from services.transformaciones.cuerpos import derivar_cuerpos
from services.transformaciones.pim_a_psm import pim_a_psm

REFERENCIAS = Path(__file__).resolve().parents[1] / "benchmarks" / "referencias"
CASOS = ["simple_tienda_barrio", "tienda_mascotas", "facturacion_tienda", "kardex_llantas",
         "inventario_proveedores", "farmacia"]


def _leer(caso: str, nombre: str) -> dict:
    return json.loads((REFERENCIAS / caso / "v4" / f"{nombre}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("caso", CASOS)
def test_cada_catalogo_queda_con_su_gestion_completa(caso: str) -> None:
    pim, cim = _leer(caso, "pim"), _leer(caso, "cim")
    refinado = completar_crud(pim, cim)
    for entidad in maestras(pim):
        naturalezas = {o["naturaleza"] for o in refinado["operaciones"] if o["entidad_propietaria"] == entidad}
        nombres = {o["nombre"] for o in refinado["operaciones"] if o["entidad_propietaria"] == entidad}
        baja_logica = any(n.startswith("deactivate_") for n in nombres)
        assert {"creacion", "listado", "consulta", "actualizacion"} <= naturalezas, (entidad, naturalezas)
        assert "eliminacion" in naturalezas or baja_logica, entidad


@pytest.mark.parametrize("caso", CASOS)
def test_el_refinamiento_pasa_el_micro_qa_y_no_usa_el_llm(caso: str) -> None:
    pim, cim = _leer(caso, "pim"), _leer(caso, "cim")
    refinado = completar_crud(pim, cim)
    _, error = validate_candidate(PIMArtifact, refinado, context={"cim": cim})
    assert error is None, error
    completo = ensamblar_pim(refinado, cim)
    psm, _ = pim_a_psm(completo)
    derivadas = {o["identificador"] for o in refinado["operaciones"] if o["descripcion"].startswith(PREFIJO)}
    origen = {d.operacion: getattr(d.origen, "value", d.origen) for d in derivar_cuerpos(psm, completo).decisiones}
    assert derivadas and all(origen[o] in ("plantilla", "ocl") for o in derivadas)
    # Las operaciones nuevas tienen roles: se trazan a una historia del CIM.
    assert all(completo["acceso"]["permisos"].get(o) for o in derivadas)


@pytest.mark.parametrize("caso", CASOS)
def test_es_idempotente_y_no_toca_lo_del_modelo(caso: str) -> None:
    pim, cim = _leer(caso, "pim"), _leer(caso, "cim")
    refinado = completar_crud(pim, cim)
    assert completar_crud(refinado, cim) == refinado
    # De lo que escribio el modelo solo cambian las precondiciones de sus bajas.
    for antes, despues in zip(pim["operaciones"], refinado["operaciones"]):
        if antes["naturaleza"] == "eliminacion":
            assert despues["precondiciones"][: len(antes["precondiciones"])] == antes["precondiciones"] or                 antes["precondiciones"][0]["ocl"] == "true"
            antes, despues = {**antes, "precondiciones": []}, {**despues, "precondiciones": []}
        assert despues == antes


def test_lineas_cabeceras_y_movimientos_no_son_catalogos() -> None:
    pim = _leer("facturacion_tienda", "pim")
    assert set(maestras(pim)) == {"product", "customer"}  # no sale, sale_line ni invoice
    assert "movement" not in maestras(_leer("simple_tienda_barrio", "pim"))


def test_una_baja_logica_del_modelo_evita_la_baja_fisica() -> None:
    pim, cim = _leer("tienda_mascotas", "pim"), _leer("tienda_mascotas", "cim")
    nombres = {o["nombre"] for o in completar_crud(pim, cim)["operaciones"]}
    assert "deactivate_product" in nombres and "delete_product" not in nombres


def test_la_baja_declara_que_ningun_documento_usa_el_registro() -> None:
    """Sin esta precondicion el RESTRICT de la base rechaza la baja sin traza al PIM (defecto)."""
    pim, cim = _leer("facturacion_tienda", "pim"), _leer("facturacion_tienda", "cim")
    refinado = completar_crud(pim, cim)
    baja = next(o for o in refinado["operaciones"] if o["nombre"] == "delete_customer")
    assert [c["ocl"] for c in baja["precondiciones"]] == ["invoice.allInstances()->select(x | x.customer = self)->isEmpty()"]
    completo = ensamblar_pim(refinado, cim)
    psm, _ = pim_a_psm(completo)
    cuerpo = next(c for c in derivar_cuerpos(psm, completo).cuerpos if c["origen_pim"] == baja["identificador"])
    assert "Ningun registro de invoice usa este customer." in cuerpo["codigo"]


def test_la_baja_que_escribio_el_modelo_tambien_declara_el_uso() -> None:
    """run-20261102-182327-954729: delete_product del LLM sin precondicion; el RESTRICT lo rechazo sin traza."""
    pim, cim = _leer("facturacion_tienda", "pim"), _leer("facturacion_tienda", "cim")
    pim = {**pim, "operaciones": [*pim["operaciones"], {
        **pim["operaciones"][0], "identificador": "OP-99", "nombre": "remove_customer", "naturaleza": "eliminacion",
        "entidad_propietaria": "customer", "entradas": [], "postcondiciones": [],
        "precondiciones": [{"ocl": "true", "texto": "Sin condiciones."}],
    }]}
    baja = next(o for o in completar_crud(pim, cim)["operaciones"] if o["identificador"] == "OP-99")
    assert [c["ocl"] for c in baja["precondiciones"]] == ["invoice.allInstances()->select(x | x.customer = self)->isEmpty()"]


def test_una_precondicion_equivalente_no_se_repite() -> None:
    pim, cim = _leer("tienda_mascotas", "pim"), _leer("tienda_mascotas", "cim")
    baja = next(o for o in completar_crud(pim, cim)["operaciones"] if o["nombre"] == "delete_category")
    assert len(baja["precondiciones"]) == 1
