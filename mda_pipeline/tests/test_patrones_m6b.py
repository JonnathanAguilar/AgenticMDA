"""Patrones de M6b: formas del PIM que el motor aprende a derivar sin LLM."""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from schemas.layers.code import CodeArtifact, contexto_code
from schemas.layers.pim import PIMArtifact
from services.m2t_service import ensamblar, escribir_en_disco, puntos_de_extension, render_esqueleto
from services.transformaciones.cuerpos import derivar_cuerpos
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.test_cabecera_detalle import _STOCK, _atributo, _relacion, pim_comercio
from tests.test_cuerpos import _cond, _entrada, _op

_MOVIMIENTO_POR_LINEA = (
    f"lines->forAll(l | stock_movement.allInstances()->exists(m | m.product = l.product and "
    f"m.movement_type = 'entrada' and m.quantity = l.quantity and m.balance = {_STOCK}.stock))"
)


def pim_kardex() -> dict[str, Any]:
    """El comercio con un kardex: cada compra y cada merma dejan un movimiento."""
    pim = pim_comercio()
    pim["entidades"].append({
        "identificador": "stock_movement", "descripcion": "Movimiento del kardex de un producto.",
        "atributos": [
            _atributo("movement_datetime", "fecha_hora", valor_inicial="ahora"),
            _atributo("movement_type", "enumeracion", valores_admitidos=["entrada", "salida"]),
            _atributo("quantity", "entero"),
            _atributo("balance", "entero"),
        ],
    })
    pim["relaciones"] += [
        _relacion(6, "stock_movement", "product", "muchos_a_uno"),
        {**_relacion(7, "stock_movement", "purchase_line", "muchos_a_uno"), "obligatoria": False},
    ]
    compra = next(o for o in pim["operaciones"] if o["nombre"] == "register_purchase")
    compra["postcondiciones"].append(_cond("Cada renglon deja su movimiento de entrada.", _MOVIMIENTO_POR_LINEA))
    pim["operaciones"].append(_op(
        5, "register_loss", "product", "actualizacion",
        [_entrada("product_id", "referencia"), _entrada("quantity", "entero")],
        [_cond("Hay existencia.", "quantity > 0 and self.stock >= quantity")],
        [_cond("La existencia baja.", "self.stock = self.stock@pre - quantity"),
         _cond("Queda el movimiento de salida.",
               "stock_movement.allInstances()->exists(m | m.product = self and m.movement_type = 'salida' "
               "and m.quantity = quantity and m.balance = self.stock)")],
    ))
    return pim


def _derivar(pim: dict[str, Any]):
    psm, _ = pim_a_psm(pim)
    return psm, derivar_cuerpos(psm, pim)


def test_el_pim_con_kardex_es_valido() -> None:
    PIMArtifact.model_validate(pim_kardex())


def test_cada_renglon_crea_su_movimiento_sin_llm() -> None:
    _, derivacion = _derivar(pim_kardex())
    origenes = {d.nombre: d.origen for d in derivacion.decisiones}
    assert origenes["register_purchase"] == "ocl"
    assert origenes["register_loss"] == "ocl"
    compra = next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == "OP-04")
    # El movimiento va despues del efecto en la existencia (lee el saldo nuevo) y apunta al renglon.
    assert compra.index("product.stock = ") < compra.index("session.add(StockMovement(")
    assert "movement_type='entrada'" in compra and "purchase_line_id=linea.id" in compra


def test_sin_un_valor_obligatorio_la_fila_queda_para_el_agente() -> None:
    pim = pim_kardex()
    compra = next(o for o in pim["operaciones"] if o["nombre"] == "register_purchase")
    compra["postcondiciones"][-1]["ocl"] = _MOVIMIENTO_POR_LINEA.replace("m.movement_type = 'entrada' and ", "")
    _, derivacion = _derivar(pim)
    decision = next(d for d in derivacion.decisiones if d.nombre == "register_purchase")
    assert decision.origen == "llm"
    assert "al crear cada 'stock_movement' no se sabe que valor toman ['movement_type']" in decision.motivo


_CLIENTE = textwrap.dedent(
    """
    import json
    from fastapi.testclient import TestClient
    from app.core.database import Base, SessionLocal, engine
    import app.models  # registra las tablas
    from app.models.stock_movement import StockMovement
    from app.main import app

    Base.metadata.create_all(engine)
    c = TestClient(app)
    r = {}
    agua = c.post("/products", json={"name": "Agua", "price": "0.50", "stock": 10, "low_stock_level": 5}).json()["id"]
    pan = c.post("/products", json={"name": "Pan", "price": "0.20", "stock": 4, "low_stock_level": 1}).json()["id"]
    prov = c.post("/suppliers", json={"name": "Distribuidora"}).json()["id"]
    r["compra"] = c.post("/purchases", json={"supplier_id": prov, "lines": [
        {"product_id": agua, "quantity": 20, "unit_cost": "0.30"},
        {"product_id": pan, "quantity": 6, "unit_cost": "0.10"},
    ]})
    r["merma"] = c.put(f"/products/{agua}", json={"quantity": 3})
    with SessionLocal() as s:
        movimientos = sorted(
            [m.product_id, m.movement_type, m.quantity, m.balance, m.purchase_line_id is not None]
            for m in s.query(StockMovement).all()
        )
    print(json.dumps({"respuestas": {k: [v.status_code, v.json()] for k, v in r.items()},
                      "movimientos": movimientos, "ids": [agua, pan]}, default=str))
    """
)


def test_el_kardex_queda_escrito_contra_la_base(tmp_path: Path) -> None:
    pim = pim_kardex()
    psm, derivacion = _derivar(pim)
    assert {d.origen for d in derivacion.decisiones} <= {"plantilla", "ocl"}
    merma = next(r for r in psm["rutas"] if r["origen_pim"] == "OP-05")
    assert (merma["metodo"], merma["ruta"]) == ("PUT", "/products/{product_id}")
    archivos = ensamblar(
        render_esqueleto(psm, pim, None, None, derivacion.derivadas), derivacion.cuerpos, puntos_de_extension(psm, pim)
    )
    CodeArtifact.model_validate(
        {"pila": psm["pila"], "estilo_arquitectonico": "por_capas", "archivos": archivos,
         "cuerpos": [d.como_dict() for d in derivacion.decisiones]},
        context=contexto_code(psm, pim),
    )
    destino = escribir_en_disco(archivos, "por_capas", tmp_path)
    (destino / "cliente.py").write_text(_CLIENTE, encoding="utf-8")
    entorno = {**os.environ, "DATABASE_URL": f"sqlite:///{(destino / 'app.db').as_posix()}"}
    salida = subprocess.run(
        [sys.executable, "cliente.py"], cwd=destino, env=entorno, capture_output=True, text=True, timeout=120
    )
    assert salida.returncode == 0, salida.stderr[-3000:]
    datos = json.loads(salida.stdout.strip().splitlines()[-1])
    r = datos["respuestas"]
    assert r["compra"][0] == 201, r["compra"]
    assert r["merma"][0] == 200, r["merma"]
    agua, pan = datos["ids"]
    # Un movimiento de entrada por renglon (con su saldo y su renglon) y uno de salida por la merma.
    assert datos["movimientos"] == sorted([
        [agua, "entrada", 20, 30, True],
        [pan, "entrada", 6, 10, True],
        [agua, "salida", 3, 27, False],
    ])


def test_una_consulta_que_menciona_otra_entidad_no_crea_filas() -> None:
    pim = copy.deepcopy(pim_kardex())
    pim["operaciones"].append(_op(
        6, "has_movements", "product", "consulta", [_entrada("product_id", "referencia")],
        [_cond("Existe.", "product.allInstances()->exists(p | p = product_id)")],
        [_cond("Tiene movimientos.", "result.moved = stock_movement.allInstances()->exists(m | m.product = self)")],
        resultado=[{"nombre": "moved", "tipo_logico": "booleano", "descripcion": "Si tiene movimientos."}],
    ))
    _, derivacion = _derivar(pim)
    codigo = next((c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == "OP-06"), "")
    assert "session.add(" not in codigo


# --------------------------------------------------------------------------
# Condiciones que solo comprueban
# --------------------------------------------------------------------------


def _con_operacion(operacion: dict[str, Any], pim: dict[str, Any] | None = None) -> tuple[dict[str, Any], Any]:
    pim = copy.deepcopy(pim or pim_kardex())
    pim["operaciones"].append(operacion)
    _, derivacion = _derivar(pim)
    decision = next(d for d in derivacion.decisiones if d.operacion == operacion["identificador"])
    codigo = next((c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == operacion["identificador"]), "")
    return decision, codigo


def test_una_condicion_de_marco_no_genera_codigo() -> None:
    # «Las ventas registradas conservan su precio» (kardex y farmacia, M5b5).
    decision, codigo = _con_operacion(_op(
        6, "change_price", "product", "actualizacion",
        [_entrada("product_id", "referencia"), _entrada("price", "decimal")],
        [_cond("Precio positivo.", "price > 0")],
        [_cond("Queda el precio nuevo.", "self.price = price"),
         _cond("Las ventas conservan su precio.", "sale_line.allInstances()->forAll(l | l.unit_price = l.unit_price@pre)")],
    ))
    assert decision.origen == "plantilla"
    assert "unit_price" not in codigo and "product.price = price" in codigo


def test_una_eliminacion_que_conserva_la_instancia_no_la_borra() -> None:
    decision, codigo = _con_operacion(_op(
        6, "delete_movement", "stock_movement", "eliminacion", [_entrada("stock_movement_id", "referencia")],
        [_cond("Un movimiento no se borra.", "false")],
        [_cond("El movimiento sigue igual.", "self.quantity = self.quantity@pre")],
    ))
    assert decision.origen in ("plantilla", "ocl")
    assert "session.delete(" not in codigo


@pytest.mark.parametrize("ocl", [
    "result = product.allInstances()->any(p | p.name = name)",
    "result = self",
])
def test_una_consulta_por_el_identificador_natural_devuelve_la_instancia(ocl: str) -> None:
    decision, codigo = _con_operacion(_op(
        6, "find_product_by_name", "product", "consulta", [_entrada("name", "texto")],
        [_cond("Existe.", "product.allInstances()->exists(p | p.name = name)")],
        [_cond("Se devuelve el producto.", ocl)],
    ))
    assert decision.origen == "plantilla", decision.motivo
    assert "select(Product).filter_by(name=name)).first()" in codigo
    assert "No existe product con identificador {name}" in codigo


def test_la_completitud_de_un_listado_no_lo_manda_al_agente() -> None:
    decision, codigo = _con_operacion(_op(
        6, "list_restock_alerts", "product", "listado", [],
        [_cond("Siempre.", "true")],
        [_cond("Los que estan bajo el minimo.", "result->forAll(p | p.stock < p.low_stock_level)"),
         _cond("No falta ninguno.", "product.allInstances()->forAll(p | p.stock >= p.low_stock_level implies result->excludes(p))")],
        salida_es_coleccion=True,
    ))
    assert decision.origen == "ocl", decision.motivo
    assert "elemento.stock < elemento.low_stock_level" in codigo


def test_dividir_por_una_suma_que_puede_ser_cero_queda_para_el_agente() -> None:
    # complejo (M5): el costo promedio de un material sin compras era un 500.
    decision, _ = _con_operacion(_op(
        6, "get_average_cost", "product", "consulta", [_entrada("product_id", "referencia")],
        [_cond("Existe.", "product.allInstances()->exists(p | p = product_id)")],
        [_cond("Costo promedio.",
               "result.average_cost = purchase_line.allInstances()->select(l | l.product = self)->collect(l | l.line_total)->sum() "
               "/ purchase_line.allInstances()->select(l | l.product = self)->collect(l | l.quantity)->sum()")],
        resultado=[{"nombre": "average_cost", "tipo_logico": "decimal", "descripcion": "Costo promedio."}],
    ))
    assert decision.origen == "llm"
    assert "que puede ser cero" in decision.motivo


# --------------------------------------------------------------------------
# «ahora» en el OCL
# --------------------------------------------------------------------------


def _pim_con_anulacion() -> dict[str, Any]:
    pim = pim_kardex()
    venta = next(e for e in pim["entidades"] if e["identificador"] == "sale")
    venta["atributos"].append({**_atributo("voided_at", "fecha_hora"), "obligatorio": False})
    pim["operaciones"].append(_op(
        6, "void_sale", "sale", "actualizacion", [_entrada("sale_id", "referencia")],
        [_cond("Esta registrada.", "self.status = 'registrada'")],
        [_cond("Queda anulada en este momento.", "self.status = 'anulada' and self.voided_at = ahora")],
    ))
    return pim


def test_ahora_es_el_momento_de_la_operacion() -> None:
    pim = _pim_con_anulacion()
    PIMArtifact.model_validate(pim)
    _, derivacion = _derivar(pim)
    decision = next(d for d in derivacion.decisiones if d.nombre == "void_sale")
    assert decision.origen == "ocl", decision.motivo
    cuerpo = next(c for c in derivacion.cuerpos if c["origen_pim"] == "OP-06")
    assert "sale.voided_at = datetime.now()" in cuerpo["codigo"]
    assert "from datetime import datetime" in cuerpo["imports"]


def test_ahora_no_vale_en_una_invariante() -> None:
    from pydantic import ValidationError

    pim = _pim_con_anulacion()
    producto = next(e for e in pim["entidades"] if e["identificador"] == "sale")
    producto["invariantes"].append({"origen_cim": "RN-09", "texto": "No se registra a futuro.", "ocl": "self.sale_datetime <= ahora"})
    with pytest.raises(ValidationError, match="'ahora' no es una variable visible"):
        PIMArtifact.model_validate(pim)


def test_el_oraculo_acepta_ahora_con_margen() -> None:
    from services.ocl.sintaxis import analizar
    from services.transformaciones.ocl_a_python import Acceso, Enlaces, Modelo, Obj, Traductor

    pim = _pim_con_anulacion()
    psm, _ = pim_a_psm(pim)
    modelo = Modelo.de(pim, psm)
    traductor = Traductor(modelo, Acceso(False, modelo), Enlaces(set()), {"self": ("venta", Obj("sale"))},
                          postcondicion=True, oraculo=True)
    codigo = traductor.traducir(analizar("self.voided_at = ahora")).codigo
    assert codigo == "abs((venta.voided_at - datetime.now()).total_seconds()) <= 300"


# --------------------------------------------------------------------------
# Informe por grupo: un listado de la entidad del grupo con totales por fila
# --------------------------------------------------------------------------


def test_un_informe_por_proveedor_se_deriva_como_listado_del_grupo() -> None:
    # complejo (M5b3 y M5b4): «cuanto le compramos a cada proveedor» sin LLM, una fila por proveedor.
    decision, codigo = _con_operacion(_op(
        6, "list_purchases_by_supplier", "supplier", "listado", [],
        [_cond("Siempre.", "true")],
        [_cond("El total comprado a cada proveedor.",
               "result->forAll(r | r.purchased_amount = purchase.allInstances()->select(p | p.supplier.name = r.name)"
               "->collect(p | p.total)->sum())")],
        salida_es_coleccion=True,
        resultado=[{"nombre": "name", "tipo_logico": "texto", "descripcion": "Nombre del proveedor."},
                   {"nombre": "purchased_amount", "tipo_logico": "decimal", "descripcion": "Total comprado."}],
    ))
    assert decision.origen == "ocl", decision.motivo
    assert "select(Supplier)" in codigo and '"purchased_amount": sum(' in codigo
