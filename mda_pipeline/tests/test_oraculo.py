"""Pruebas del oraculo OCL: las postcondiciones del PIM evaluadas en la base (R2-F3b)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from agents.qa_agent import verificar_postcondiciones
from services.m2t_service import escribir_en_disco
from services.oraculo import Contrato, Postcondicion, contratos, programa_oraculo
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.test_cuerpos import _proyecto, pim_inventario

RAIZ = Path(__file__).resolve().parents[1]


def _contrato(nombre: str) -> Contrato:
    pim = pim_inventario()
    psm, _ = pim_a_psm(pim)
    identificador = next(o["identificador"] for o in pim["operaciones"] if o["nombre"] == nombre)
    return next(c for c in contratos(psm, pim) if c.identificador == identificador)


def test_las_postcondiciones_se_traducen_o_dicen_por_que_no() -> None:
    assert _contrato("decrease_stock").postcondiciones[0].codigo == "product.stock == stock_previo - e.get(\"quantity\")"
    assert _contrato("decrease_stock").previos == {"stock_previo": "product.stock"}
    assert "result.get(\"value\")" in _contrato("get_stock_value").postcondiciones[0].codigo
    sin_ocl = _contrato("suggest_reorder").postcondiciones[0]
    assert sin_ocl.codigo is None and sin_ocl.motivo == "sin OCL"


def test_el_programa_compila_en_los_dos_estilos() -> None:
    pim = pim_inventario()
    for estilo in ("por_capas", "hexagonal"):
        psm, _ = pim_a_psm(pim, estilo)
        compile(programa_oraculo(psm, pim), "oraculo.py", "exec")


_CLIENTE = textwrap.dedent(
    """
    import json, os, sys
    sys.path.append(os.environ["MDA_RAIZ"])
    from fastapi.testclient import TestClient
    from app.core.database import Base, engine
    import {modelos}
    from app.main import app
    from services.oraculo import OraculoProceso

    Base.metadata.create_all(engine)
    c = TestClient(app)
    oraculo = OraculoProceso([sys.executable, "-u", "oraculo.py"], env=dict(os.environ))
    salida = {{}}
    ficha = 0

    def llamar(nombre, op, metodo, ruta, e, **kw):
        global ficha
        ficha += 1
        oraculo.previo(op, e, ficha)
        r = c.request(metodo, ruta, **kw)
        salida[nombre] = [r.status_code, oraculo.verificar(op, e, r.json(), ficha)]
        return r.json()

    cat = llamar("categoria", "OP-01", "POST", "/categories", {{"name": "Bebidas"}}, json={{"name": "Bebidas"}})
    alta = {{"name": "Agua", "price": "0.50", "stock": 3, "minimum_stock": 5, "category_id": cat["id"]}}
    pid = llamar("alta", "OP-02", "POST", "/products", alta, json=alta)["id"]
    llamar("bajo_minimo", "OP-04", "GET", "/products", {{}})
    e = {{"product_id": pid, "quantity": 2}}
    llamar("descuento", "OP-07", "POST", f"/products/{{pid}}/decrease-stock", e, json=e)
    llamar("valor", "OP-10", "GET", f"/products/{{pid}}/get-stock-value", {{"product_id": pid}})
    e = {{"product_id": pid, "new_price": "0.75"}}
    llamar("precio", "OP-06", "PUT", f"/products/{{pid}}", e, json=e)
    oraculo.cerrar()
    print(json.dumps(salida))
    """
)


def _ejecutar(estilo: str, tmp_path: Path, sabotear: bool = False) -> dict[str, Any]:
    archivos = _proyecto(estilo)
    if sabotear:
        # Un cuerpo que responde 200 pero no descuenta la existencia.
        for archivo in archivos:
            if archivo["ruta"].endswith("/decrease_stock.py"):
                archivo["contenido"] = archivo["contenido"].replace("stock_previo - quantity", "stock_previo")
    destino = escribir_en_disco(archivos, estilo, tmp_path)
    pim = pim_inventario()
    psm, _ = pim_a_psm(pim, estilo)
    (destino / "oraculo.py").write_text(programa_oraculo(psm, pim), encoding="utf-8")
    modelos = "app.adapters.outbound.persistence.models" if estilo == "hexagonal" else "app.models"
    (destino / "cliente.py").write_text(_CLIENTE.format(modelos=modelos), encoding="utf-8")
    entorno = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{(destino / 'app.db').as_posix()}",
        "MDA_RAIZ": str(RAIZ),
    }
    salida = subprocess.run(
        [sys.executable, "cliente.py"], cwd=destino, env=entorno, capture_output=True, text=True, timeout=120
    )
    assert salida.returncode == 0, salida.stderr[-3000:]
    return json.loads(salida.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("estilo", ["por_capas", "hexagonal"])
def test_el_oraculo_confirma_las_postcondiciones_de_un_cuerpo_correcto(estilo: str, tmp_path: Path) -> None:
    salida = _ejecutar(estilo, tmp_path)
    for nombre, (codigo, resultados) in salida.items():
        assert 200 <= codigo < 300, (nombre, codigo)
        assert resultados and all(cumple is True for _, cumple, _ in resultados), (nombre, resultados)


def test_el_oraculo_detecta_un_200_que_no_cumple_su_postcondicion(tmp_path: Path) -> None:
    salida = _ejecutar("por_capas", tmp_path, sabotear=True)
    codigo, resultados = salida["descuento"]
    assert codigo == 200
    assert resultados == [[0, False, None]]
    assert all(c is True for _, c, _ in salida["alta"][1])


class _OraculoFijo:
    error = None

    def __init__(self, resultados: list[list[Any]] | None) -> None:
        self.resultados = resultados

    def previo(self, op: str, e: dict[str, Any], ficha: int) -> None: ...

    def verificar(self, op: str, e: dict[str, Any], result: Any, ficha: int) -> list[list[Any]] | None:
        return self.resultados

    def cerrar(self) -> None: ...


def test_la_verificacion_incluye_las_postcondiciones_no_evaluables() -> None:
    contrato = Contrato(
        "OP-01",
        postcondiciones=[
            Postcondicion(0, "Queda confirmada.", "self.status = 'x'", codigo="True"),
            Postcondicion(1, "Se avisa al cliente.", None, motivo="sin OCL"),
        ],
    )
    verificadas = verificar_postcondiciones(_OraculoFijo([[0, False, None]]), contrato, {}, {}, 1)
    assert [(v.cumple, v.detalle) for v in verificadas] == [(False, None), (None, "sin OCL")]
    sin_respuesta = verificar_postcondiciones(_OraculoFijo(None), contrato, {}, {}, 1)
    assert sin_respuesta[0].cumple is None and "oraculo" in sin_respuesta[0].detalle


# --------------------------------------------------------------------------
# M5b: formas de postcondicion que la linea base de M5 evaluaba mal o no evaluaba
# --------------------------------------------------------------------------

REGRESION_M5 = RAIZ.parent / "evaluacion" / "regresion" / "M5"


def _artefactos_m5(caso: str, corrida: str) -> tuple[dict[str, Any], dict[str, Any]]:
    carpeta = REGRESION_M5 / caso / corrida
    return (
        json.loads((carpeta / "psm.json").read_text(encoding="utf-8")),
        json.loads((carpeta / "pim.json").read_text(encoding="utf-8")),
    )


def _contratos_m5(caso: str, corrida: str) -> dict[str, Contrato]:
    psm, pim = _artefactos_m5(caso, corrida)
    return {c.identificador: c for c in contratos(psm, pim)}


class _Sesion:
    """Lo minimo de una sesion del ORM para evaluar el codigo que genera el oraculo."""

    def __init__(self, filas: dict[type, list[Any]]) -> None:
        self.filas = filas

    def scalars(self, clase: type) -> Any:
        from types import SimpleNamespace

        return SimpleNamespace(all=lambda: list(self.filas[clase]))

    def get(self, clase: type, clave: Any) -> Any:
        return next((f for f in self.filas[clase] if f.id == clave), None)


def _evaluar_postcondicion(codigo: str, sesion: _Sesion, **variables: Any) -> bool:
    from decimal import Decimal

    entorno = {"session": sesion, "select": lambda clase: clase, "Decimal": Decimal, **variables}
    return eval(codigo, entorno)  # noqa: S307 - codigo generado por el traductor, en una prueba


requiere_m5 = pytest.mark.skipif(not REGRESION_M5.is_dir(), reason="sin las corridas de la regresion M5")


@requiere_m5
def test_un_listado_filtrado_se_compara_por_id_y_por_la_clave_foranea_de_la_fila() -> None:
    from types import SimpleNamespace

    posts = [p.codigo for p in _contratos_m5("simple", "c2")["OP-05"].postcondiciones]
    assert posts == [
        'all(p.get("category_id") == e.get("category_id") for p in result)',
        'all(any(elemento.get("id") == p.id for elemento in result) for p in '
        '[p for p in session.scalars(select(Product)).all() if p.category_id == e.get("category_id")])',
    ]
    Product = type("Product", (), {})  # noqa: N806 - el nombre de la clase del ORM
    sesion = _Sesion({Product: [SimpleNamespace(id=1, category_id=7), SimpleNamespace(id=2, category_id=7),
                                SimpleNamespace(id=3, category_id=8)]})
    completo = [{"id": 1, "category_id": 7}, {"id": 2, "category_id": 7}]
    for codigo in posts:
        assert _evaluar_postcondicion(codigo, sesion, Product=Product, e={"category_id": 7}, result=completo)
    # Falta un producto de la categoria, o sobra uno de otra: cada postcondicion lo detecta.
    assert not _evaluar_postcondicion(posts[1], sesion, Product=Product, e={"category_id": 7}, result=completo[:1])
    con_otra = [*completo, {"id": 3, "category_id": 8}]
    assert not _evaluar_postcondicion(posts[0], sesion, Product=Product, e={"category_id": 7}, result=con_otra)


REGRESION_M6V2 = RAIZ.parent / "evaluacion" / "regresion" / "M6v2"


@pytest.mark.skipif(not REGRESION_M6V2.is_dir(), reason="sin las corridas de la regresion M6v2")
def test_un_listado_sin_id_se_compara_por_el_identificador_natural_o_no_es_evaluable() -> None:
    """M6v2 simple: la salida del listado declara solo algunos campos, sin `id`."""
    from types import SimpleNamespace

    carpeta = REGRESION_M6V2 / "simple" / "c1"
    psm, pim = (json.loads((carpeta / f"{n}.json").read_text(encoding="utf-8")) for n in ("psm", "pim"))
    por_operacion = {c.identificador: c for c in contratos(psm, pim)}
    # Productos: la fila trae `product_code`, su identificador natural.
    incluye = por_operacion["OP-04"].postcondiciones[1].codigo
    assert incluye == (
        'all(any(elemento.get("product_code") == p.product_code for elemento in result) for p in '
        '[p for p in session.scalars(select(Product)).all() if p.category_id == e.get("category_id")])'
    )
    Product = type("Product", (), {})  # noqa: N806 - el nombre de la clase del ORM
    sesion = _Sesion({Product: [SimpleNamespace(id=1, product_code="A", category_id=7),
                                SimpleNamespace(id=2, product_code="B", category_id=7),
                                SimpleNamespace(id=3, product_code="C", category_id=8)]})
    completo = [{"product_code": "A", "name": "x"}, {"product_code": "B", "name": "y"}]
    assert _evaluar_postcondicion(incluye, sesion, Product=Product, e={"category_id": 7}, result=completo)
    assert not _evaluar_postcondicion(incluye, sesion, Product=Product, e={"category_id": 7}, result=completo[:1])
    # Movimientos: sin id ni identificador natural en la fila, no se sabe cuál es cuál.
    movimientos = por_operacion["OP-05"].postcondiciones[1]
    assert movimientos.codigo is None
    assert "no traen el id ni el identificador natural de 'movement'" in (movimientos.motivo or "")


@requiere_m5
def test_el_pre_de_la_instancia_de_cada_linea_se_lee_de_una_foto_previa() -> None:
    from types import SimpleNamespace

    contrato = _contratos_m5("complejo", "c1")["OP-03"]
    codigo = contrato.postcondiciones[4].codigo
    assert codigo is not None and "previo_material_stock_quantity_por_id" in codigo
    Material = type("Material", (), {})  # noqa: N806
    material = SimpleNamespace(id=1, stock_quantity=10)
    sesion = _Sesion({Material: [material]})
    foto = eval(contrato.previos["previo_material_stock_quantity_por_id"],  # noqa: S307
                {"session": sesion, "select": lambda clase: clase, "Material": Material})
    assert foto == {1: 10}
    material.stock_quantity = 15  # la compra sumo 5
    lineas = {"lines": [{"material_id": 1, "quantity": 5}]}
    variables = {"Material": Material, "e": lineas, "previo_material_stock_quantity_por_id": foto}
    assert _evaluar_postcondicion(codigo, sesion, **variables)
    material.stock_quantity = 14
    assert not _evaluar_postcondicion(codigo, sesion, **variables)


@requiere_m5
def test_any_con_predicado_y_fecha_contra_mes_en_el_oraculo() -> None:
    codigo = _contratos_m5("complejo", "c1")["OP-14"].postcondiciones[0].codigo
    assert codigo is not None
    assert "next((s for s in" in codigo
    # Fecha contra mes: la comparacion convierte las dos, no un filter_by de igualdad.
    assert "filter_by" not in codigo and codigo.count("strftime('%Y-%m')") == 2


@requiere_m5
def test_fuera_del_oraculo_el_any_general_sigue_sin_traduccion_unica() -> None:
    from services.oraculo import _modelo_orm
    from services.transformaciones.ocl_a_python import Acceso, Enlaces, NoTraducible, Traductor, Val

    psm, pim = _artefactos_m5("complejo", "c1")
    modelo, _ = _modelo_orm(pim, psm)
    ocl = "supplier.allInstances()->any(s | s.company_name = nombre)"

    def traductor(oraculo: bool) -> Traductor:
        variables = {"nombre": ('e.get("nombre")', Val("texto"))}
        return Traductor(modelo, Acceso(False, modelo), Enlaces(set()), variables, postcondicion=True, oraculo=oraculo)

    with pytest.raises(NoTraducible, match="traduccion unica"):
        cuerpo = traductor(False)
        cuerpo.traducir(cuerpo.arbol(ocl))
    oraculo = traductor(True)
    assert oraculo.traducir(oraculo.arbol(ocl)).codigo.startswith("next((s for s in")


def test_los_campos_de_las_lineas_se_tipan_como_en_la_entidad_del_elemento() -> None:
    """Farmacia v5, OP-19: la peticion trae el precio de cada linea como texto."""
    from decimal import Decimal

    base = RAIZ / "benchmarks" / "referencias" / "farmacia" / "v5"
    pim = json.loads((base / "pim.json").read_text(encoding="utf-8"))
    psm = json.loads((base / "psm.json").read_text(encoding="utf-8"))
    programa = programa_oraculo(psm, pim)
    tipos = json.loads(programa.split("TIPOS = ", 1)[1].split("\n\n\ndef _valor", 1)[0])["OP-19"]["e"]
    assert tipos["lines"] == "lista"
    assert tipos["unit_price"] == "decimal"
    assert tipos["product_id"] == "referencia"

    # Las funciones de tipado del programa, tal como correran junto al sistema generado.
    fuente = "def _valor" + programa.split("def _valor", 1)[1].split("def _evaluar", 1)[0]
    espacio: dict[str, Any] = {}
    exec("from datetime import date, datetime\nfrom decimal import Decimal\n" + fuente, espacio)  # noqa: S102
    e = espacio["_tipar"]({"lines": [{"quantity": 1, "unit_price": "10.00", "product_id": "2"}]}, tipos)
    linea = e["lines"][0]
    assert linea["unit_price"] == Decimal("10.00")
    assert linea["product_id"] == 2


def _funciones_de_la_cabecera() -> dict:
    """Las funciones auxiliares del programa del oraculo, sin sus importaciones del sistema generado."""
    from datetime import date, datetime
    from decimal import Decimal

    from services.oraculo import _CABECERA

    codigo = _CABECERA[_CABECERA.index("def _valor"):].replace("{{", "{").replace("}}", "}")
    espacio = {"Decimal": Decimal, "date": date, "datetime": datetime}
    exec(codigo, espacio)  # noqa: S102 - codigo propio del oraculo
    return espacio


def test_un_campo_que_asigna_el_sistema_no_se_evalua_desde_la_peticion() -> None:
    # Humo OE4 8c7570: la compra guarda line_amount = quantity * unit_cost, pero la peticion no lo envia.
    f = _funciones_de_la_cabecera()
    e = f["_tipar"]({"lines": [{"product_id": 1, "quantity": "2", "unit_cost": "1.50"}]},
                    {"quantity": "decimal", "unit_cost": "decimal", "line_amount": "decimal"})
    indice, cumple, detalle = f["_evaluar"](
        1, lambda: all(l.get("line_amount") == l.get("quantity") * l.get("unit_cost") for l in e.get("lines")))
    assert (indice, cumple) == (1, None) and "line_amount" in detalle and "no evaluable" in detalle


def test_una_condicion_sobre_lo_enviado_se_sigue_evaluando() -> None:
    f = _funciones_de_la_cabecera()
    e = f["_tipar"]({"lines": [{"product_id": 1, "quantity": "2", "unit_cost": "1.50"}]},
                    {"quantity": "decimal", "unit_cost": "decimal"})
    assert f["_evaluar"](0, lambda: all(l.get("quantity") > 0 for l in e.get("lines"))) == [0, True, None]
    assert f["_evaluar"](0, lambda: all(l.get("quantity") > 5 for l in e.get("lines"))) == [0, False, None]
