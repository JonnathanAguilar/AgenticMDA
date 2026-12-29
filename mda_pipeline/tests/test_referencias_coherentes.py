"""Dos referencias que el cliente envia y que se implican tienen que coincidir (lote M6v2)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from schemas.layers.pim import PIMArtifact
from services.transformaciones.cuerpos import derivar_cuerpos
from services.transformaciones.pim_a_psm import pim_a_psm

PIM = json.loads((Path(__file__).parent / "fixtures" / "pim_lote_de_otro_producto.json").read_text(encoding="utf-8"))


def _con_precondicion(pim: dict) -> dict:
    """El PIM como lo corrige el agente al leer el Micro-QA."""
    nuevo = copy.deepcopy(pim)
    compra = next(o for o in nuevo["operaciones"] if o["identificador"] == "OP-09")
    compra["precondiciones"].append({
        "texto": "El lote de cada renglón es del medicamento del renglón.",
        "ocl": "lines->forAll(l | l.batch.product = l.product)",
    })
    return nuevo


def test_una_linea_con_lote_y_medicamento_sin_atarlos_no_supera_el_micro_qa() -> None:
    with pytest.raises(ValidationError) as error:
        PIMArtifact.model_validate(PIM)
    texto = str(error.value)
    assert "aceptan referencias que se pueden contradecir" in texto
    assert ("OP-09 (register_purchase): cada elemento de 'lines' (purchase_line) trae un 'batch' y un 'product', "
            "y el 'batch' ya es de un 'product'") in texto
    assert "anade la precondicion lines->forAll(l | l.batch.product = l.product)" in texto


def test_con_la_precondicion_supera_el_micro_qa_y_el_motor_la_comprueba() -> None:
    corregido = _con_precondicion(PIM)
    PIMArtifact.model_validate(corregido)
    derivacion = derivar_cuerpos(pim_a_psm(corregido)[0])
    assert str(getattr(origen := {d.operacion: d.origen for d in derivacion.decisiones}["OP-09"], "value", origen)) == "ocl"
    compra = next(c["codigo"] for c in derivacion.cuerpos if "PurchaseLine(" in c["codigo"])
    assert "session.get(Batch, l['batch_id']).product_id == session.get(Product, l['product_id']).id" in compra


def test_si_la_referencia_intermedia_es_opcional_no_se_exige() -> None:
    # Con el medicamento del lote opcional, que la linea traiga otro no se contradice.
    pim = copy.deepcopy(PIM)
    next(r for r in pim["relaciones"] if (r["origen"], r["destino"]) == ("batch", "product"))["obligatoria"] = False
    try:
        PIMArtifact.model_validate(pim)
    except ValidationError as error:
        assert "referencias que se pueden contradecir" not in str(error.value)


SIN_PRE = json.loads((Path(__file__).parent / "fixtures" / "pim_suma_sin_pre.json").read_text(encoding="utf-8"))


def test_una_suma_sin_pre_es_una_contradiccion() -> None:
    # Farmacia M6v2i: la compra no sumaba existencia (b.batch_stock = b.batch_stock + l.quantity).
    with pytest.raises(ValidationError) as error:
        PIMArtifact.model_validate(SIN_PRE)
    texto = str(error.value)
    assert "Estas postcondiciones se contradicen" in texto
    assert "postcondicion 4 de OP-06 (register_purchase): 'batch_stock' aparece igual a si mismo + algo" in texto
    # Con @pre la misma postcondicion es correcta.
    corregido = copy.deepcopy(SIN_PRE)
    compra = next(o for o in corregido["operaciones"] if o["identificador"] == "OP-06")
    ocl = compra["postcondiciones"][3]["ocl"]
    cola = ".batch_stock + l.quantity)"
    assert ocl.endswith(cola)
    compra["postcondiciones"][3]["ocl"] = ocl[: -len(cola)] + ".batch_stock@pre + l.quantity)"
    PIMArtifact.model_validate(corregido)
