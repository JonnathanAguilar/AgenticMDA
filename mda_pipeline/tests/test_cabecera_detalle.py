"""Pruebas del patron cabecera–detalle: contrato de las lineas, cuerpo derivado y sondas (C2)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from schemas.layers.code import CodeArtifact, contexto_code
from services.m2t_service import ensamblar, escribir_en_disco, puntos_de_extension, render_esqueleto
from services.transformaciones.cuerpos import derivar_cuerpos
from services.transformaciones.detalle import elemento_de
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.test_cuerpos import _cond, _entrada, _op


def _atributo(nombre: str, tipo: str, **extra: Any) -> dict[str, Any]:
    return {"nombre": nombre, "tipo_logico": tipo, "obligatorio": True, "descripcion": f"Atributo {nombre}.", **extra}


def _lista(nombre: str, elemento: str) -> dict[str, Any]:
    return {**_entrada(nombre, "lista"), "tipo_elemento": elemento}


def _relacion(numero: int, origen: str, destino: str, cardinalidad: str) -> dict[str, Any]:
    return {
        "identificador": f"REL-{numero:02d}", "origen": origen, "destino": destino,
        "cardinalidad": cardinalidad, "obligatoria": True, "descripcion": f"{origen} con {destino}.",
    }


_STOCK = "product.allInstances()->any(p | p = l.product)"


def pim_comercio() -> dict[str, Any]:
    """Ventas y compras con lineas sobre el mismo inventario: los dos sentidos del stock."""
    return {
        "resumen": "Tienda que compra a proveedores y vende al mostrador.",
        "entidades": [
            {
                "identificador": "product", "descripcion": "Articulo que se compra y se vende.",
                "atributos": [
                    _atributo("name", "texto"), _atributo("price", "decimal"), _atributo("stock", "entero"),
                    _atributo("low_stock_level", "entero", valor_inicial="0"),
                    _atributo("needs_restock", "booleano", valor_inicial="false"),
                ],
                "identificador_natural": ["name"],
                "invariantes": [{"origen_cim": "RN-01", "texto": "La existencia nunca es negativa.", "ocl": "self.stock >= 0"}],
            },
            {
                "identificador": "supplier", "descripcion": "Empresa que nos vende mercaderia.",
                "atributos": [_atributo("name", "texto")], "identificador_natural": ["name"],
            },
            {
                "identificador": "sale", "descripcion": "Venta del mostrador.",
                "atributos": [
                    _atributo("sale_datetime", "fecha_hora", valor_inicial="ahora"),
                    _atributo("subtotal", "decimal"),
                    _atributo("discount_percentage", "decimal", valor_inicial="0"),
                    _atributo("total", "decimal"),
                    _atributo("status", "enumeracion", valores_admitidos=["registrada", "anulada"], valor_inicial="registrada"),
                ],
                "invariantes": [{"origen_cim": "RN-02", "texto": "El descuento no supera el 10%.", "ocl": "self.discount_percentage <= 10"}],
            },
            {
                "identificador": "sale_line", "descripcion": "Producto y cantidad de una venta.",
                "atributos": [_atributo("quantity", "entero"), _atributo("unit_price", "decimal"), _atributo("line_amount", "decimal")],
                "invariantes": [
                    {"origen_cim": "RN-03", "texto": "La cantidad es positiva.", "ocl": "self.quantity > 0"},
                    {"origen_cim": "RN-04", "texto": "El monto es cantidad por precio.", "ocl": "self.line_amount = self.quantity * self.unit_price"},
                ],
            },
            {
                "identificador": "purchase", "descripcion": "Compra a un proveedor.",
                "atributos": [_atributo("purchase_datetime", "fecha_hora", valor_inicial="ahora"), _atributo("total", "decimal")],
            },
            {
                "identificador": "purchase_line", "descripcion": "Producto, cantidad y costo de una compra.",
                "atributos": [_atributo("quantity", "entero"), _atributo("unit_cost", "decimal"), _atributo("line_total", "decimal")],
                "invariantes": [
                    {"origen_cim": "RN-05", "texto": "El total de la linea es cantidad por costo.", "ocl": "self.line_total = self.quantity * self.unit_cost"},
                ],
            },
        ],
        "relaciones": [
            _relacion(1, "sale", "sale_line", "uno_a_muchos"),
            _relacion(2, "sale_line", "product", "muchos_a_uno"),
            _relacion(3, "purchase", "purchase_line", "uno_a_muchos"),
            _relacion(4, "purchase_line", "product", "muchos_a_uno"),
            _relacion(5, "purchase", "supplier", "muchos_a_uno"),
        ],
        "operaciones": [
            _op(1, "register_product", "product", "creacion",
                [_entrada("name", "texto"), _entrada("price", "decimal"), _entrada("stock", "entero"),
                 _entrada("low_stock_level", "entero")],
                [_cond("Precio positivo.", "price > 0")],
                [_cond("Queda registrado.", "product.allInstances()->exists(p | p.name = name)")]),
            _op(2, "register_supplier", "supplier", "creacion", [_entrada("name", "texto")],
                [_cond("Nombre obligatorio.", "name <> ''")],
                [_cond("Queda registrado.", "supplier.allInstances()->exists(s | s.name = name)")]),
            _op(3, "register_sale", "sale", "creacion",
                [_lista("lines", "sale_line"), _entrada("discount_percentage", "decimal", obligatorio=False)],
                [_cond("La venta tiene al menos un producto.", "lines->size() > 0"),
                 _cond("Cada cantidad es positiva.", "lines->forAll(l | l.quantity > 0)"),
                 _cond("El descuento no supera el 10%.", "discount_percentage = null or discount_percentage <= 10"),
                 _cond("No se vende mas de lo que hay.", f"lines->forAll(l | {_STOCK}.stock >= l.quantity)")],
                [_cond("El subtotal suma las lineas.", "self.subtotal = lines->collect(l | l.line_amount)->sum()"),
                 _cond("El descuento queda guardado.", "self.discount_percentage = discount_percentage"),
                 _cond("El total descuenta el porcentaje.", "self.total = self.subtotal - self.subtotal * discount_percentage / 100"),
                 _cond("Queda registrada.", "self.status = 'registrada'"),
                 _cond("La existencia baja.", f"lines->forAll(l | {_STOCK}.stock = {_STOCK}.stock@pre - l.quantity)"),
                 _cond("Se senala la reposicion.",
                       f"lines->forAll(l | {_STOCK}.stock < {_STOCK}.low_stock_level implies {_STOCK}.needs_restock = true)")]),
            _op(4, "register_purchase", "purchase", "creacion",
                [_entrada("supplier_id", "referencia"), _lista("lines", "purchase_line")],
                [_cond("La compra tiene al menos un producto.", "lines->size() >= 1"),
                 _cond("El proveedor existe.", "supplier.allInstances()->exists(s | s = supplier_id)")],
                [_cond("El total suma las lineas.", "self.total = lines->collect(l | l.line_total)->sum()"),
                 _cond("Es del proveedor.", "self.supplier = supplier_id"),
                 _cond("La existencia sube.", f"lines->forAll(l | {_STOCK}.stock = {_STOCK}.stock@pre + l.quantity)")]),
        ],
    }


def _derivar(estilo: str = "por_capas", subtotal: str | None = None):
    pim = pim_comercio()
    if subtotal is not None:
        venta = next(o for o in pim["operaciones"] if o["nombre"] == "register_sale")
        venta["postcondiciones"][0]["ocl"] = subtotal
    psm, _ = pim_a_psm(pim, estilo)
    return pim, psm, derivar_cuerpos(psm, pim)


def _operacion(pim: dict[str, Any], nombre: str) -> dict[str, Any]:
    return next(o for o in pim["operaciones"] if o["nombre"] == nombre)


# --------------------------------------------------------------------------
# Contrato de los elementos
# --------------------------------------------------------------------------


def test_el_pim_de_prueba_es_valido() -> None:
    from schemas.layers.pim import PIMArtifact

    PIMArtifact.model_validate(pim_comercio())


def test_un_alta_que_deja_un_obligatorio_sin_valor_se_rechaza() -> None:
    """Regresión C2, medio c1: `sale.document_type` obligatorio sin valor al crear la venta."""
    from pydantic import ValidationError

    from schemas.layers.pim import PIMArtifact

    pim = pim_comercio()
    venta = next(e for e in pim["entidades"] if e["identificador"] == "sale")
    venta["atributos"].append(
        _atributo("document_type", "enumeracion", valores_admitidos=["factura", "ticket"])
    )
    with pytest.raises(ValidationError, match=r"register_sale.*\['document_type'\]"):
        PIMArtifact.model_validate(pim)


def test_un_alta_con_una_postcondicion_sin_ocl_se_rechaza() -> None:
    """Regresión C3, medio c1: «queda registrada con su fecha y hora» sin OCL impedía derivar la venta."""
    from pydantic import ValidationError

    from schemas.layers.pim import PIMArtifact

    pim = pim_comercio()
    _operacion(pim, "register_sale")["postcondiciones"].append(
        {"texto": "La venta queda registrada con su fecha y hora.", "ocl": None}
    )
    with pytest.raises(ValidationError, match=r"postcondiciones sin OCL[\s\S]*register_sale"):
        PIMArtifact.model_validate(pim)

    # Un alta escrita entera en texto (PIM anterior a OCL) se sigue admitiendo.
    for condicion in _operacion(pim, "register_sale")["postcondiciones"]:
        condicion["ocl"] = None
    for condicion in _operacion(pim, "register_sale")["precondiciones"]:
        condicion["ocl"] = None
    PIMArtifact.model_validate(pim)


def test_la_linea_trae_la_clave_del_producto_y_no_la_de_la_cabecera() -> None:
    pim = pim_comercio()
    psm, _ = pim_a_psm(pim)
    op = _operacion(pim, "register_sale")
    contrato = elemento_de(op, op["entradas"][0], pim, psm)
    campos = {c.nombre: (c.origen, c.obligatorio) for c in contrato.campos}

    assert campos == {
        "product_id": ("foranea", True),
        "quantity": ("atributo", True),
        # Se llama como el precio del producto: si no llega, se copia.
        "unit_price": ("de_referencia", False),
    }
    assert contrato.foranea_cabecera == "sale_id"
    assert [c.nombre for c in contrato.calculados] == ["line_amount"]


def test_el_costo_de_una_compra_es_obligatorio() -> None:
    """`unit_cost` no se llama como ningun atributo del producto: lo da el usuario."""
    pim = pim_comercio()
    psm, _ = pim_a_psm(pim)
    op = _operacion(pim, "register_purchase")
    contrato = elemento_de(op, op["entradas"][1], pim, psm)
    assert {c.nombre: c.obligatorio for c in contrato.campos} == {"product_id": True, "quantity": True, "unit_cost": True}


def test_el_esquema_tipa_las_lineas_y_el_router_las_pasa_como_dicts() -> None:
    pim, psm, derivacion = _derivar()
    archivos = render_esqueleto(psm, pim, None, None, derivacion.derivadas)
    esquema = archivos["app/schemas/sale.py"]
    assert "class RegisterSaleLinesElemento(BaseModel):" in esquema
    assert "lines: list[RegisterSaleLinesElemento]" in esquema
    assert "unit_price: Decimal | None = None" in esquema
    router = archivos["app/routers/sale.py"]
    assert "lines=[elemento.model_dump() for elemento in datos.lines]" in router


def test_el_agente_de_codigo_recibe_el_contrato_de_las_lineas() -> None:
    pim, psm, _ = _derivar()
    punto = next(p for p in puntos_de_extension(psm, pim) if p.nombre == "register_sale")
    assert punto.elementos[0]["entrada"] == "lines"
    assert [c["nombre"] for c in punto.elementos[0]["campos"]] == ["product_id", "quantity", "unit_price"]


# --------------------------------------------------------------------------
# Cuerpo derivado
# --------------------------------------------------------------------------


def test_ventas_y_compras_con_lineas_salen_del_pim() -> None:
    _, _, derivacion = _derivar()
    origenes = {d.nombre: (d.origen, d.motivo) for d in derivacion.decisiones}
    assert origenes["register_sale"][0] == "ocl", origenes["register_sale"]
    assert origenes["register_purchase"][0] == "ocl", origenes["register_purchase"]


def test_la_cabecera_queda_con_las_lineas_recibidas() -> None:
    """`self.sale_line = lines` (regresión C2, medio c2) es lo que hace crear las líneas."""
    pim = pim_comercio()
    _operacion(pim, "register_sale")["postcondiciones"].append(
        _cond("La venta queda con las lineas indicadas.", "self.sale_line = lines")
    )
    psm, _ = pim_a_psm(pim)
    decision = next(d for d in derivar_cuerpos(psm, pim).decisiones if d.nombre == "register_sale")
    assert decision.origen == "ocl", decision.motivo


def test_otra_coleccion_igualada_a_las_lineas_no_se_deriva() -> None:
    pim = pim_comercio()
    _operacion(pim, "register_sale")["postcondiciones"].append(
        _cond("Las lineas son las de otra venta.", "self.sale_line = sale.allInstances()->any(s | s.total > 0).sale_line")
    )
    psm, _ = pim_a_psm(pim)
    decision = next(d for d in derivar_cuerpos(psm, pim).decisiones if d.nombre == "register_sale")
    assert decision.origen == "llm"


def test_en_la_hexagonal_la_cabecera_detalle_tambien_se_deriva() -> None:
    """OE4: la venta y la compra del caso salian del LLM porque solo se derivaban por capas."""
    _, _, derivacion = _derivar("hexagonal")
    decision = next(d for d in derivacion.decisiones if d.nombre == "register_sale")
    assert getattr(decision.origen, "value", decision.origen) in ("ocl", "plantilla"), decision.motivo
    codigo = next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == decision.operacion)
    assert "uow.sale_lines.agregar(linea)" in codigo
    assert "uow.products.actualizar(product)" in codigo
    assert "session" not in codigo


def test_una_lista_que_no_es_el_detalle_de_un_alta_queda_para_el_agente() -> None:
    pim = pim_comercio()
    pim["operaciones"].append(
        _op(5, "check_availability", "product", "consulta", [_lista("lines", "sale_line")],
            [_cond("Hay lineas.", "lines->size() > 0")], [_cond("Nada cambia.", "true")])
    )
    psm, _ = pim_a_psm(pim)
    motivo = next(d.motivo for d in derivar_cuerpos(psm, pim).decisiones if d.nombre == "check_availability")
    assert "recibe la lista 'lines'" in motivo


def test_el_codigo_completa_las_lineas_y_aplica_el_efecto_en_el_stock() -> None:
    _, _, derivacion = _derivar()
    codigo = next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == "OP-03")
    assert "raise ValueError(f\"No existe product con identificador {elemento['product_id']}.\")" in codigo
    assert 'elemento["unit_price"] = product.price' in codigo
    assert 'elemento["line_amount"] = elemento.get("quantity") * elemento.get("unit_price")' in codigo
    assert "sale_id=sale.id" in codigo
    assert 'product.stock = product_stock_previo - elemento.get("quantity")' in codigo
    # Lo condicionado va despues de lo que modifica el estado que lee.
    assert codigo.index("product.stock = ") < codigo.index("if product.stock < product.low_stock_level")
    # La entrada opcional toma el valor inicial de su atributo.
    assert 'discount_percentage = Decimal("0")' in codigo


# --------------------------------------------------------------------------
# El sistema generado, ejecutado contra SQLite
# --------------------------------------------------------------------------


_CLIENTE = textwrap.dedent(
    """
    import json
    from fastapi.testclient import TestClient
    from app.core.database import Base, SessionLocal, engine
    import app.models  # registra las tablas
    from app.models.product import Product
    from app.models.sale_line import SaleLine
    from app.main import app

    Base.metadata.create_all(engine)
    c = TestClient(app)
    r = {}
    agua = c.post("/products", json={"name": "Agua", "price": "0.50", "stock": 10, "low_stock_level": 5}).json()["id"]
    pan = c.post("/products", json={"name": "Pan", "price": "0.20", "stock": 4, "low_stock_level": 1}).json()["id"]
    prov = c.post("/suppliers", json={"name": "Distribuidora"}).json()["id"]
    venta = {"lines": [{"product_id": agua, "quantity": 6}, {"product_id": pan, "quantity": 2, "unit_price": "0.25"}],
             "discount_percentage": "10"}
    r["venta"] = c.post("/sales", json=venta)
    r["sin_lineas"] = c.post("/sales", json={"lines": []})
    r["producto_inexistente"] = c.post("/sales", json={"lines": [{"product_id": 999, "quantity": 1}]})
    r["sin_stock"] = c.post("/sales", json={"lines": [{"product_id": pan, "quantity": 50}]})
    r["sin_producto"] = c.post("/sales", json={"lines": [{"quantity": 1}]})
    r["compra"] = c.post("/purchases", json={"supplier_id": prov, "lines": [{"product_id": agua, "quantity": 20, "unit_cost": "0.30"}]})
    r["compra_sin_costo"] = c.post("/purchases", json={"supplier_id": prov, "lines": [{"product_id": agua, "quantity": 1}]})
    with SessionLocal() as s:
        estado = {
            "agua": [s.get(Product, agua).stock, s.get(Product, agua).needs_restock],
            "pan": [s.get(Product, pan).stock, s.get(Product, pan).needs_restock],
            "lineas": sorted([str(l.line_amount), l.product_id] for l in s.query(SaleLine).all()),
        }
    print(json.dumps({"respuestas": {k: [v.status_code, v.json()] for k, v in r.items()}, "estado": estado}, default=str))
    """
)


@pytest.mark.parametrize(
    "subtotal",
    [
        None,
        # M4 (medio c5): por la relacion con sus lineas. Se calculaba antes de crearlas y
        # la venta quedaba con subtotal y total en 0.
        "self.subtotal = self.sale_line->collect(l | l.line_amount)->sum()",
    ],
    ids=["desde_la_entrada", "desde_la_relacion"],
)
def test_la_venta_y_la_compra_funcionan_contra_la_base(tmp_path: Path, subtotal: str | None) -> None:
    pim, psm, derivacion = _derivar(subtotal=subtotal)
    assert {d.origen for d in derivacion.decisiones} <= {"plantilla", "ocl"}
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
    r, estado = datos["respuestas"], datos["estado"]

    codigo, venta = r["venta"]
    assert codigo == 201, venta
    # 6 x 0.50 (precio del producto) + 2 x 0.25 (precio indicado) = 3.50; menos el 10 %.
    assert float(venta["subtotal"]) == 3.5 and float(venta["total"]) == pytest.approx(3.15)
    assert venta["status"] == "registrada"
    assert estado["lineas"] == [["0.50", 2], ["3.00", 1]]
    # Agua: 10 - 6 + 20 (compra) = 24, y quedo senalada al bajar de 5 tras la venta.
    assert estado["agua"] == [24, True]
    assert estado["pan"] == [2, False]

    assert r["sin_lineas"][0] == 422 and "al menos un producto" in r["sin_lineas"][1]["detail"]
    assert r["producto_inexistente"][0] == 422 and "No existe product" in r["producto_inexistente"][1]["detail"]
    assert r["sin_stock"][0] == 422 and "No se vende" in r["sin_stock"][1]["detail"]
    # El contrato de la linea exige el producto: lo rechaza FastAPI, no el cuerpo.
    assert r["sin_producto"][0] == 422 and isinstance(r["sin_producto"][1]["detail"], list)
    assert r["compra"][0] == 201 and float(r["compra"][1]["total"]) == 6.0
    assert r["compra_sin_costo"][0] == 422 and isinstance(r["compra_sin_costo"][1]["detail"], list)


# --------------------------------------------------------------------------
# Sondas de la Macro-QA
# --------------------------------------------------------------------------


def test_la_sonda_de_la_venta_envia_el_producto_de_cada_linea() -> None:
    from agents.qa_agent import planificar_sondas

    pim, psm, _ = _derivar()
    sondas = planificar_sondas(psm, pim)
    venta = next(s for s in sondas if s.ruta == "/sales")
    rutas = [s.ruta for s in sondas]
    assert rutas.index("/products") < rutas.index("/sales")
    assert venta.dependencia_faltante({}) == "product.id"
    linea = venta.cuerpo({"product": {"id": 7}})["lines"][0]
    assert linea["product_id"] == 7 and linea["quantity"] > 0
    assert "unit_price" not in linea  # opcional: se ejerce el valor que completa el sistema
    compra = next(s for s in sondas if s.ruta == "/purchases").cuerpo({"product": {"id": 7}, "supplier": {"id": 3}})
    assert compra["lines"][0]["unit_cost"] and compra["supplier_id"] == 3


def test_una_referencia_opcional_que_no_llega_no_se_exige() -> None:
    """M5b (medio c1): la factura a consumidor final, sin cliente, se rechazaba con «No existe customer»."""
    pim = pim_comercio()
    compra = _operacion(pim, "register_purchase")
    compra["entradas"][0]["obligatorio"] = False
    compra["precondiciones"] = [compra["precondiciones"][0]]
    compra["postcondiciones"][1]["ocl"] = "supplier_id <> null implies self.supplier = supplier_id"
    compra["postcondiciones"].append(_cond(
        "La compra guarda el nombre del proveedor si llega.",
        "supplier_id <> null implies self.supplier_name = supplier.allInstances()->any(s | s = supplier_id).name",
    ))
    cabecera = next(e for e in pim["entidades"] if e["identificador"] == "purchase")
    cabecera["atributos"].append(_atributo("supplier_name", "texto", obligatorio=False))
    psm, _ = pim_a_psm(pim)
    derivacion = derivar_cuerpos(psm, pim)
    codigo = next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == compra["identificador"])
    assert "if supplier_id is not None else None" in codigo
    assert "if supplier_id is not None and supplier is None:" in codigo


def test_un_obligatorio_asignado_solo_con_una_condicion_se_rechaza() -> None:
    """M5b (medio c1): `customer_id <> null implies self.buyer_name = ...` y nada mas: NOT NULL al facturar sin cliente."""
    import pytest
    from pydantic import ValidationError

    from schemas.layers.pim import PIMArtifact

    pim = pim_comercio()
    compra = _operacion(pim, "register_purchase")
    compra["entradas"][0]["obligatorio"] = False
    compra["precondiciones"] = [compra["precondiciones"][0]]
    compra["postcondiciones"][1]["ocl"] = "supplier_id <> null implies self.supplier = supplier_id"
    compra["postcondiciones"].append(_cond(
        "La compra guarda el nombre del proveedor si llega.",
        "supplier_id <> null implies self.supplier_name = supplier.allInstances()->any(s | s = supplier_id).name",
    ))
    cabecera = next(e for e in pim["entidades"] if e["identificador"] == "purchase")
    cabecera["atributos"].append(_atributo("supplier_name", "texto"))
    with pytest.raises(ValidationError, match=r"da valor a 'supplier_name' solo si se cumple una condicion"):
        PIMArtifact.model_validate(pim)

    compra["postcondiciones"].append(_cond(
        "Sin proveedor, la compra queda a nombre de un proveedor ocasional.",
        "supplier_id = null implies self.supplier_name = 'Proveedor ocasional'",
    ))
    PIMArtifact.model_validate(pim)
    psm, _ = pim_a_psm(pim)
    derivacion = derivar_cuerpos(psm, pim)
    decision = next(d for d in derivacion.decisiones if d.nombre == "register_purchase")
    assert decision.origen == "ocl", decision.motivo
    codigo = next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == compra["identificador"])
    assert "'Proveedor ocasional'" in codigo


def test_una_precondicion_que_pide_ser_distinto_de_si_mismo_se_rechaza() -> None:
    """M5b (farmacia c1): el lote de la linea esta entre los lotes que la precondicion recorre."""
    import pytest
    from pydantic import ValidationError

    from schemas.layers.pim import PIMArtifact

    pim = pim_comercio()
    venta = _operacion(pim, "register_sale")
    venta["precondiciones"].append(_cond(
        "No se repite el nombre del producto.",
        "lines->forAll(l | product.allInstances()->forAll(p | p.name <> l.product.name or p.price <> l.product.price))",
    ))
    with pytest.raises(ValidationError, match=r"es siempre falsa: l\.product es una de las instancias de 'product'"):
        PIMArtifact.model_validate(pim)

    venta["precondiciones"][-1]["ocl"] = (
        "lines->forAll(l | product.allInstances()->forAll(p | p <> l.product implies p.name <> l.product.name))"
    )
    PIMArtifact.model_validate(pim)


def test_el_calculo_de_la_linea_en_una_postcondicion_y_el_numero_de_lineas_se_derivan() -> None:
    """M5b (complejo c1, kardex c1): `lines->forAll(l | l.a = l.b * l.c)` y `self.x_line->size() = lines->size()`."""
    pim = pim_comercio()
    linea = next(e for e in pim["entidades"] if e["identificador"] == "purchase_line")
    linea["invariantes"] = []
    compra = _operacion(pim, "register_purchase")
    compra["postcondiciones"] += [
        _cond("Cada linea con su total.", "lines->forAll(l | l.line_total = l.quantity * l.unit_cost)"),
        _cond("Tantas lineas como las recibidas.", "self.purchase_line->size() = lines->size()"),
    ]
    psm, _ = pim_a_psm(pim)
    derivacion = derivar_cuerpos(psm, pim)
    decision = next(d for d in derivacion.decisiones if d.nombre == "register_purchase")
    assert decision.origen == "ocl", decision.motivo
    codigo = next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == compra["identificador"])
    assert 'elemento["line_total"] = elemento.get("quantity") * elemento.get("unit_cost")' in codigo


def test_las_lineas_de_una_cabecera_no_se_siembran() -> None:
    """M5b3 (kardex): sembrar `purchase_line` arrastraba un producto, una compra y una venta."""
    from agents.qa_agent import entidades_sin_alta, planificar_sondas

    pim = pim_comercio()
    psm, _ = pim_a_psm(pim)
    sin_alta = entidades_sin_alta(psm, pim, planificar_sondas(psm, pim))
    assert "sale_line" not in sin_alta and "purchase_line" not in sin_alta


def test_una_invariante_de_no_nulo_que_la_operacion_no_cumple_se_rechaza() -> None:
    """M5b3 (medio c1): «anulada implica fecha de anulacion» y una anulacion sin la fecha: CHECK."""
    import pytest
    from pydantic import ValidationError

    from schemas.layers.pim import PIMArtifact

    pim = pim_comercio()
    venta = next(e for e in pim["entidades"] if e["identificador"] == "sale")
    venta["atributos"].append(_atributo("voidance_datetime", "fecha_hora", obligatorio=False))
    venta["invariantes"].append({
        "origen_cim": "RN-06", "texto": "Una venta anulada tiene su fecha de anulacion.",
        "ocl": "self.status = 'anulada' implies self.voidance_datetime <> null",
    })
    anular = _op(5, "void_sale", "sale", "accion", [_entrada("sale_id", "referencia")],
                 [_cond("La venta esta registrada.", "self.status = 'registrada'")],
                 [_cond("La venta queda anulada.", "self.status = 'anulada'")])
    pim["operaciones"].append(anular)
    with pytest.raises(ValidationError, match=r"impide OP-05 \(void_sale\), que deja status = 'anulada' sin dar valor a 'voidance_datetime'"):
        PIMArtifact.model_validate(pim)

    anular["entradas"].append(_entrada("voidance_datetime", "fecha_hora"))
    anular["postcondiciones"].append(_cond("Guarda la fecha.", "self.voidance_datetime = voidance_datetime"))
    PIMArtifact.model_validate(pim)


def test_la_siembra_cumple_las_invariantes_simples() -> None:
    """M5b5 (medio): el descuento de ejemplo 10.50 incumplia `<= 10` y la venta no se insertaba."""
    import re

    from agents.qa_agent import sql_de_siembra

    pim = pim_comercio()
    psm, _ = pim_a_psm(pim)
    sin_pim, _ = sql_de_siembra(psm, ["sale"])
    con_pim, _ = sql_de_siembra(psm, ["sale"], pim)

    def descuento(sql: str) -> float:
        insercion = next(l for l in sql.splitlines() if l.startswith("INSERT INTO sales"))
        columnas = re.search(r"\(([^)]*)\) VALUES", insercion).group(1).split(", ")
        valores = re.search(r"VALUES \((.*)\);", insercion).group(1).split(", ")
        return float(valores[columnas.index("discount_percentage")])

    assert descuento(sin_pim) > 10
    assert descuento(con_pim) <= 10
