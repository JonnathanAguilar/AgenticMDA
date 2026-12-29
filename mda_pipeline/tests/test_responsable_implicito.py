"""El responsable implícito y su atribución en hexagonal (lote de verificación del 21-oct)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from agents.qa_agent import archivos_de_la_traza, atribuir_por_cuerpo
from schemas.layers.docker import Atribucion
from schemas.layers.pim import PIMArtifact
from services.transformaciones.cuerpos import derivar_cuerpos
from services.transformaciones.pim_a_psm import claves_foraneas, pim_a_psm

PIM = json.loads((Path(__file__).parent / "fixtures" / "pim_responsable_implicito.json").read_text(encoding="utf-8"))
QUE_REGISTRAN = ("OP-03", "OP-06", "OP-07")  # compra, salida y baja: cada una deja un movimiento


def _con_quien_registra(pim: dict) -> dict:
    """El PIM como lo corrige el agente al leer el Micro-QA: el responsable llega como entrada."""
    nuevo = copy.deepcopy(pim)
    nuevo["operaciones"] = [o for o in nuevo["operaciones"] if o["identificador"] != "OP-14"]
    nuevo["acceso"]["permisos"].pop("OP-14", None)
    for operacion in nuevo["operaciones"]:
        if operacion["identificador"] in QUE_REGISTRAN:
            operacion["entradas"].append({
                "nombre": "staff_member_id", "tipo_logico": "referencia", "tipo_elemento": None,
                "obligatorio": True, "descripcion": "Quien registra el movimiento.",
            })
    return nuevo


def test_las_claves_foraneas_son_las_que_tendra_la_base() -> None:
    psm, _ = pim_a_psm(PIM)
    claves = claves_foraneas(PIM)
    for tabla in psm["tablas"]:
        no_nulas = {c["nombre"] for c in tabla["columnas"] if not c["nulable"]}
        foraneas = {f["columna"] if "columna" in f else f["columnas"][0] for f in tabla.get("claves_foraneas", [])}
        obligatorias = {columna for columna, obligatoria in claves[tabla["origen_pim"]].values() if obligatoria}
        assert obligatorias == foraneas & no_nulas, tabla["nombre"]


def test_un_movimiento_sin_quien_lo_registra_no_supera_el_micro_qa() -> None:
    with pytest.raises(ValidationError) as error:
        PIMArtifact.model_validate(PIM)
    texto = str(error.value)
    assert "referencia obligatoria que nadie les da" in texto
    for operacion in QUE_REGISTRAN:
        assert f"{operacion} (" in texto.split("nadie les da", 1)[1].split("Una referencia", 1)[0]
    assert "exige un 'staff_member' (staff_member_id)" in texto
    # Los reportes que recorren las compras con `select(... self ...)` no crean filas.
    assert "OP-04 (calculate_purchase_total)" not in texto
    assert "No la deduzcas eligiendo un registro cualquiera" in texto


def test_recibido_como_entrada_lo_llena_la_sesion_y_el_motor_deriva_la_compra() -> None:
    corregido = _con_quien_registra(PIM)
    PIMArtifact.model_validate(corregido)  # supera todas las reglas
    psm, _ = pim_a_psm(corregido)
    # M6g: el bodeguero es un registro de staff_member; la sesion pone su id.
    assert psm["seguridad"]["duenos"]["warehouse_keeper"]["entradas"]["OP-03"] == ["staff_member_id"]
    derivacion = derivar_cuerpos(psm)
    origen = {d.operacion: d.origen for d in derivacion.decisiones}
    assert str(getattr(origen["OP-03"], "value", origen["OP-03"])) == "ocl"
    codigo = next(c["codigo"] for c in derivacion.cuerpos if "StockMovement(" in c["codigo"] and "purchase_id" in c["codigo"])
    assert "staff_member_id=staff_member_id" in codigo


def test_antes_el_motor_no_sabia_quien_registraba() -> None:
    decisiones = {d.operacion: d for d in derivar_cuerpos(pim_a_psm(PIM)[0]).decisiones}
    assert "staff_member_id" in (decisiones["OP-03"].motivo or "")


TRAZA_HEXAGONAL = """Traceback (most recent call last):
  File "/app/app/adapters/inbound/api/purchase.py", line 40, in crear
    return register_purchase(uow, **datos)
  File "/app/app/application/use_cases/register_purchase.py", line 61, in register_purchase
    uow.stock_movements.agregar(movimiento)
  File "/app/app/adapters/outbound/persistence/repositorio_sqlalchemy.py", line 30, in agregar
    self.session.flush()
sqlalchemy.exc.IntegrityError: (psycopg.errors.NotNullViolation) null value in column "staff_member_id" of relation "stock_movements" violates not-null constraint
"""


def test_la_traza_da_los_archivos_del_proyecto_del_mas_profundo_al_primero() -> None:
    assert archivos_de_la_traza(TRAZA_HEXAGONAL) == [
        "app/adapters/outbound/persistence/repositorio_sqlalchemy.py",
        "app/application/use_cases/register_purchase.py",
        "app/adapters/inbound/api/purchase.py",
    ]
    assert archivos_de_la_traza("sin traza") == []


@pytest.mark.parametrize(("origen", "esperada"), [("llm", Atribucion.MODELO), ("ocl", Atribucion.DERIVADO)])
def test_la_fila_que_la_base_rechaza_en_la_persistencia_es_del_cuerpo_que_la_armo(origen: str, esperada: Atribucion) -> None:
    excepcion = TRAZA_HEXAGONAL.strip().splitlines()[-1]
    atribucion = atribuir_por_cuerpo(
        Atribucion.PLANTILLA,
        "app/adapters/outbound/persistence/repositorio_sqlalchemy.py",
        excepcion,
        "OP-03",
        {"OP-03": ("register_purchase", origen)},
        archivos_de_la_traza(TRAZA_HEXAGONAL),
    )
    assert atribucion is esperada


def test_un_defecto_propio_de_la_plantilla_sigue_siendo_de_la_plantilla() -> None:
    # No es un rechazo de la base: la plantilla fallo por si misma.
    atribucion = atribuir_por_cuerpo(
        Atribucion.PLANTILLA,
        "app/adapters/outbound/persistence/repositorio_sqlalchemy.py",
        "AttributeError: 'NoneType' object has no attribute 'flush'",
        "OP-03",
        {"OP-03": ("register_purchase", "llm")},
        archivos_de_la_traza(TRAZA_HEXAGONAL),
    )
    assert atribucion is Atribucion.PLANTILLA
