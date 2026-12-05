"""Informes con valores por fila y totales que se repiten (P5): se derivan sin LLM."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

from schemas.layers.code import CodeArtifact, contexto_code
from schemas.layers.pim import PIMArtifact
from services.m2t_filtros import firma_operacion
from services.m2t_service import ensamblar, escribir_en_disco, puntos_de_extension, render_esqueleto
from services.transformaciones.cuerpos import derivar_cuerpos
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.test_cuerpos import _cond, _op, pim_inventario


def pim_con_informe() -> dict[str, Any]:
    pim = pim_inventario()
    pim["operaciones"].append(
        _op(12, "inventory_report", "product", "listado", [],
            [_cond("Siempre se puede consultar.", "true")],
            [
                _cond("Cada fila trae el valor de su existencia.",
                      "result->forAll(r | r.stock_value = r.stock * product.allInstances()->any(p | p.name = r.name).price)"),
                _cond("Cada fila repite el total de unidades del inventario.",
                      "result->forAll(r | r.total_units = product.allInstances()->collect(p | p.stock)->sum())"),
            ],
            salida_es_coleccion=True,
            resultado=[
                {"nombre": "name", "tipo_logico": "texto", "descripcion": "Nombre del producto."},
                {"nombre": "stock", "tipo_logico": "entero", "descripcion": "Existencia del producto."},
                {"nombre": "stock_value", "tipo_logico": "decimal", "descripcion": "Valor de la existencia."},
                {"nombre": "total_units", "tipo_logico": "entero", "descripcion": "Unidades de todo el inventario."},
            ]),
    )
    return pim


def _derivacion():
    pim = pim_con_informe()
    psm, _ = pim_a_psm(pim)
    return pim, psm, derivar_cuerpos(psm, pim)


def test_el_pim_con_el_informe_es_valido() -> None:
    PIMArtifact.model_validate(pim_con_informe())


def test_el_informe_se_deriva_con_el_valor_de_cada_fila_y_el_total() -> None:
    _, _, derivacion = _derivacion()
    decision = next(d for d in derivacion.decisiones if d.nombre == "inventory_report")
    assert decision.origen == "ocl"
    codigo = next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == decision.operacion)
    # La fila es el propio producto: la busqueda por su nombre (identificador natural) no recorre nada.
    assert '"stock_value": elemento.stock * elemento.price' in codigo
    assert '"total_units": sum([p.stock for p in ' in codigo


_CLIENTE = textwrap.dedent(
    """
    import json
    from fastapi.testclient import TestClient
    from app.core.database import Base, engine
    import app.models  # registra las tablas
    from app.main import app

    Base.metadata.create_all(engine)
    c = TestClient(app)
    c.post("/products", json={"name": "Agua", "price": "0.50", "stock": 4, "minimum_stock": 1})
    c.post("/products", json={"name": "Pan", "price": "2.00", "stock": 3, "minimum_stock": 1})
    print(json.dumps(c.get(RUTA).json()))
    """
)


def test_la_api_generada_devuelve_el_informe(tmp_path: Path) -> None:
    pim, psm, derivacion = _derivacion()
    op = next(o for o in pim["operaciones"] if o["nombre"] == "suggest_reorder")
    stub = {
        "origen_pim": op["identificador"],
        "codigo": f"{firma_operacion(op, 'por_capas')}\n    raise NotImplementedError(session, product_id)\n",
        "imports": [],
    }
    puntos = puntos_de_extension(psm, pim)
    archivos = ensamblar(render_esqueleto(psm, pim, None, None, derivacion.derivadas), derivacion.cuerpos + [stub], puntos)
    CodeArtifact.model_validate(
        {"pila": psm["pila"], "estilo_arquitectonico": "por_capas", "archivos": archivos,
         "cuerpos": [d.como_dict() for d in derivacion.decisiones]},
        context=contexto_code(psm, pim),
    )
    ruta = next(r["ruta"] for r in psm["rutas"] if r["origen_pim"] == "OP-12")
    destino = escribir_en_disco(archivos, "por_capas", tmp_path)
    (destino / "cliente.py").write_text(_CLIENTE.replace("RUTA", repr(ruta)), encoding="utf-8")
    entorno = {**os.environ, "DATABASE_URL": f"sqlite:///{(destino / 'app.db').as_posix()}"}
    salida = subprocess.run([sys.executable, "cliente.py"], cwd=destino, env=entorno, capture_output=True, text=True, timeout=120)
    assert salida.returncode == 0, salida.stderr[-3000:]
    filas = {f["name"]: f for f in json.loads(salida.stdout.strip().splitlines()[-1])}
    assert float(filas["Agua"]["stock_value"]) == 2.0 and float(filas["Pan"]["stock_value"]) == 6.0
    assert filas["Agua"]["total_units"] == filas["Pan"]["total_units"] == 7


def test_la_baja_escrita_con_excludes_self_se_deriva_con_su_guarda() -> None:
    """M5b: `E.allInstances()->excludes(self)` es la baja, igual que `not E->exists(e | e = clave)`."""
    pim = pim_inventario()
    baja = next(o for o in pim["operaciones"] if o["nombre"] == "delete_category")
    baja["precondiciones"] = [_cond("La categoria no tiene productos.", "product.allInstances()->forAll(p | p.category <> self)")]
    baja["postcondiciones"] = [_cond("La categoria deja de existir.", "category.allInstances()->excludes(self)")]
    psm, _ = pim_a_psm(pim)
    derivacion = derivar_cuerpos(psm, pim)
    decision = next(d for d in derivacion.decisiones if d.nombre == "delete_category")
    assert decision.origen == "plantilla"
    codigo = next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == decision.operacion)
    assert "filter_by(category_id=category.id)).first() is None" in codigo
    assert "session.delete(category)" in codigo


def test_una_identidad_de_cada_fila_no_filtra_el_listado() -> None:
    """M5b (kardex c2): `e.movement_amount = e.quantity * e.unit_cost` escondia movimientos."""
    from tests.test_cabecera_detalle import pim_comercio

    pim = pim_comercio()
    pim["operaciones"].append(
        _op(5, "list_sale_lines", "sale_line", "listado", [],
            [_cond("Siempre se puede consultar.", "true")],
            [_cond("Cada linea con su monto y mas de una unidad.",
                   "result->forAll(l | l.line_amount = l.quantity * l.unit_price and l.quantity > 1)")],
            salida_es_coleccion=True,
            resultado=[{"nombre": "quantity", "tipo_logico": "entero", "descripcion": "Cantidad vendida."},
                       {"nombre": "line_amount", "tipo_logico": "decimal", "descripcion": "Monto de la linea."}]),
    )
    psm, _ = pim_a_psm(pim)
    derivacion = derivar_cuerpos(psm, pim)
    decision = next(d for d in derivacion.decisiones if d.nombre == "list_sale_lines")
    assert decision.origen == "ocl"
    codigo = next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == decision.operacion)
    assert "elemento.quantity > 1" in codigo
    assert "elemento.line_amount ==" not in codigo


def test_la_clave_natural_con_el_prefijo_de_la_entidad_es_la_propia_fila() -> None:
    """M5b (mascotas c1): `product.allInstances()->any(p | p.name = r.product_name)`."""
    pim = pim_inventario()
    pim["operaciones"].append(
        _op(12, "stock_report", "product", "listado", [],
            [_cond("Siempre se puede consultar.", "true")],
            [_cond("Cada fila trae el valor de su existencia.",
                   "result->forAll(r | r.stock_value = r.stock * product.allInstances()->any(p | p.name = r.product_name).price)")],
            salida_es_coleccion=True,
            resultado=[
                {"nombre": "product_name", "tipo_logico": "texto", "descripcion": "Nombre del producto."},
                {"nombre": "stock", "tipo_logico": "entero", "descripcion": "Existencia del producto."},
                {"nombre": "stock_value", "tipo_logico": "decimal", "descripcion": "Valor de la existencia."},
            ]),
    )
    psm, _ = pim_a_psm(pim)
    derivacion = derivar_cuerpos(psm, pim)
    decision = next(d for d in derivacion.decisiones if d.nombre == "stock_report")
    assert decision.origen == "ocl", decision.motivo
    codigo = next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == decision.operacion)
    assert '"stock_value": elemento.stock * elemento.price' in codigo


REGRESIONES = Path(__file__).resolve().parents[2] / "evaluacion" / "regresion"


def test_una_consulta_que_recibe_la_clave_de_su_instancia_no_es_un_informe_global() -> None:
    """M5b3 (complejo c1): `get_movement(movement_id)` sin `self` salia con `"quantity": .quantity`."""
    import pytest

    ruta = REGRESIONES / "M5b3" / "complejo" / "c1" / "estado_final.json"
    if not ruta.is_file():
        pytest.skip("sin la corrida M5b3 de complejo")
    estado = json.loads(ruta.read_text(encoding="utf-8"))
    derivacion = derivar_cuerpos(estado["psm"])
    codigo = next(c["codigo"] for c in derivacion.cuerpos if "def get_movement(" in c["codigo"])
    assert '"quantity": movement.quantity' in codigo


def test_todo_cuerpo_derivado_de_las_corridas_guardadas_compila() -> None:
    """Un cuerpo derivado que no compila agota CODE sin que el LLM pueda hacer nada (M5b3)."""
    import ast

    import pytest

    estados = sorted(REGRESIONES.glob("M5*/*/c*/estado_final.json"))
    if not estados:
        pytest.skip("sin corridas guardadas")
    for ruta in estados:
        estado = json.loads(ruta.read_text(encoding="utf-8"))
        if not estado.get("psm"):
            continue
        for cuerpo in derivar_cuerpos(estado["psm"]).cuerpos:
            try:
                ast.parse(cuerpo["codigo"])
            except SyntaxError as error:  # pragma: no cover - el mensaje dice cual
                pytest.fail(f"{ruta.parent} {cuerpo['origen_pim']}: {error}")
