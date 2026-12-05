"""Pruebas de los cuerpos derivados del PIM sin modelo de lenguaje (R2-F3)."""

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
from services.m2t_filtros import firma_operacion
from services.m2t_service import ensamblar, escribir_en_disco, puntos_de_extension, render_esqueleto
from services.transformaciones.cuerpos import derivar_cuerpos
from services.transformaciones.ocl_a_python import Acceso, Enlaces, Modelo, NoTraducible, Traductor, Val
from services.transformaciones.pim_a_psm import pim_a_psm


# --------------------------------------------------------------------------
# PIM de inventario: una operacion por cada forma que se deriva
# --------------------------------------------------------------------------


def _cond(texto: str, ocl: str | None) -> dict[str, Any]:
    return {"texto": texto, "ocl": ocl}


def _entrada(nombre: str, tipo: str, obligatorio: bool = True) -> dict[str, Any]:
    return {"nombre": nombre, "tipo_logico": tipo, "obligatorio": obligatorio, "descripcion": f"Dato {nombre}."}


def _op(numero: int, nombre: str, entidad: str, naturaleza: str, entradas: list, pre: list, post: list, **extra: Any) -> dict:
    return {
        "identificador": f"OP-{numero:02d}",
        "nombre": nombre,
        "origen_cim": f"HU-{numero:02d}",
        "entidad_propietaria": entidad,
        "descripcion": f"Operacion {nombre} del inventario de prueba.",
        "entradas": entradas,
        "salida": "La instancia resultante.",
        "naturaleza": naturaleza,
        "precondiciones": pre,
        "postcondiciones": post,
        **extra,
    }


def pim_inventario() -> dict[str, Any]:
    atributo = lambda nombre, tipo, **extra: {  # noqa: E731
        "nombre": nombre, "tipo_logico": tipo, "obligatorio": True,
        "descripcion": f"Atributo {nombre} de prueba.", **extra,
    }
    return {
        "resumen": "Inventario de una tienda: categorias y productos con su existencia.",
        "entidades": [
            {
                "identificador": "category",
                "descripcion": "Agrupacion de productos de la tienda.",
                "atributos": [atributo("name", "texto")],
                "identificador_natural": ["name"],
            },
            {
                "identificador": "product",
                "descripcion": "Articulo que la tienda vende y almacena.",
                "atributos": [
                    atributo("name", "texto"),
                    atributo("price", "decimal"),
                    atributo("stock", "entero"),
                    atributo("minimum_stock", "entero"),
                    atributo("status", "enumeracion", valores_admitidos=["activo", "descontinuado"], valor_inicial="activo"),
                ],
                "identificador_natural": ["name"],
                "invariantes": [
                    {"origen_cim": "RN-01", "texto": "La existencia nunca es negativa.", "ocl": "self.stock >= 0"}
                ],
            },
        ],
        "relaciones": [
            {
                "identificador": "REL-01", "origen": "product", "destino": "category",
                "cardinalidad": "muchos_a_uno", "obligatoria": False,
                "descripcion": "Cada producto pertenece opcionalmente a una categoria.",
            }
        ],
        "operaciones": [
            _op(1, "register_category", "category", "creacion", [_entrada("name", "texto")],
                [_cond("El nombre es obligatorio.", "name <> ''")],
                [_cond("La categoria queda registrada.", "category.allInstances()->exists(c | c.name = name)")]),
            _op(2, "register_product", "product", "creacion",
                [_entrada("name", "texto"), _entrada("price", "decimal"), _entrada("stock", "entero"),
                 _entrada("minimum_stock", "entero"), _entrada("category_id", "referencia", obligatorio=False)],
                [_cond("Nombre y precio validos.", "name <> '' and price > 0"),
                 _cond("No hay otro producto con ese nombre.", "product.allInstances()->forAll(p | p.name <> name)"),
                 _cond("La categoria, si se indica, existe.",
                       "category_id = null or category.allInstances()->exists(c | c = category_id)")],
                [_cond("El producto queda registrado.", "product.allInstances()->exists(p | p.name = name)")]),
            _op(3, "get_product", "product", "consulta", [_entrada("product_id", "referencia")],
                [_cond("El producto existe.", "product.allInstances()->exists(p | p = product_id)")],
                [_cond("Se devuelve el producto.", "product.allInstances()->exists(p | p = product_id)")]),
            _op(4, "list_low_stock_products", "product", "listado", [],
                [_cond("Siempre se puede consultar.", "true")],
                [_cond("Solo los que estan bajo el minimo.", "result->forAll(p | p.stock < p.minimum_stock)")],
                salida_es_coleccion=True),
            _op(5, "list_products_by_category", "product", "listado", [_entrada("category_id", "referencia")],
                [_cond("La categoria existe.", "category.allInstances()->exists(c | c = category_id)")],
                [_cond("Solo los de esa categoria.", "result->forAll(p | p.category = category_id)")],
                salida_es_coleccion=True),
            _op(6, "change_price", "product", "actualizacion",
                [_entrada("product_id", "referencia"), _entrada("new_price", "decimal")],
                [_cond("El precio es positivo.", "new_price > 0")],
                [_cond("El precio queda cambiado.", "self.price = new_price")]),
            _op(7, "decrease_stock", "product", "accion",
                [_entrada("product_id", "referencia"), _entrada("quantity", "entero")],
                [_cond("Hay existencia suficiente.", "quantity > 0 and self.stock >= quantity")],
                [_cond("La existencia disminuye.", "self.stock = self.stock@pre - quantity")]),
            _op(8, "discontinue_product", "product", "eliminacion", [_entrada("product_id", "referencia")],
                [_cond("El producto esta activo.", "self.status = 'activo'")],
                [_cond("El producto queda descontinuado.", "self.status = 'descontinuado'")]),
            _op(9, "delete_category", "category", "eliminacion", [_entrada("category_id", "referencia")],
                [_cond("La categoria no tiene productos.",
                       "category.allInstances()->any(c | c = category_id).product->isEmpty()")],
                [_cond("La categoria deja de existir.",
                       "not category.allInstances()->exists(c | c = category_id)")]),
            _op(10, "get_stock_value", "product", "consulta", [_entrada("product_id", "referencia")],
                [_cond("El producto existe.", "product.allInstances()->exists(p | p = product_id)")],
                [_cond("El valor es precio por existencia.", "result.value = self.price * self.stock")],
                resultado=[
                    {"nombre": "name", "tipo_logico": "texto", "descripcion": "Nombre del producto."},
                    {"nombre": "value", "tipo_logico": "decimal", "descripcion": "Valor de la existencia."},
                ]),
            _op(11, "suggest_reorder", "product", "accion", [_entrada("product_id", "referencia")],
                [_cond("Solo el encargado puede pedirlo.", None)],
                [_cond("Se sugiere un pedido.", None)]),
        ],
    }


def _derivar(estilo: str = "por_capas"):
    pim = pim_inventario()
    psm, _ = pim_a_psm(pim, estilo)
    return pim, psm, derivar_cuerpos(psm, pim)


def test_el_pim_de_prueba_es_valido() -> None:
    PIMArtifact.model_validate(pim_inventario())


# --------------------------------------------------------------------------
# Clasificacion
# --------------------------------------------------------------------------


def test_cada_operacion_se_clasifica_con_su_origen() -> None:
    _, _, derivacion = _derivar()
    origenes = {d.nombre: d.origen for d in derivacion.decisiones}
    assert origenes == {
        "register_category": "plantilla",
        "register_product": "plantilla",
        "get_product": "plantilla",
        "list_low_stock_products": "ocl",
        "list_products_by_category": "ocl",
        "change_price": "ocl",
        "decrease_stock": "ocl",
        "discontinue_product": "ocl",
        "delete_category": "plantilla",
        "get_stock_value": "ocl",
        "suggest_reorder": "llm",
    }
    motivo = next(d.motivo for d in derivacion.decisiones if d.nombre == "suggest_reorder")
    assert "no tiene OCL" in motivo
    assert derivacion.resumen() == {"plantilla": 4, "ocl": 6, "llm": 1}


def test_la_derivacion_es_determinista() -> None:
    assert _derivar()[2].cuerpos == _derivar()[2].cuerpos


def _motivo(pim: dict[str, Any], nombre: str) -> str | None:
    psm, _ = pim_a_psm(pim)
    return next(d.motivo for d in derivar_cuerpos(psm, pim).decisiones if d.nombre == nombre)


def test_una_postcondicion_que_no_es_un_efecto_queda_para_el_agente() -> None:
    pim = pim_inventario()
    pim["operaciones"][6]["postcondiciones"] = [_cond("La existencia baja.", "self.stock < self.stock@pre")]
    assert "no describe un efecto" in _motivo(pim, "decrease_stock")


def test_una_entrada_sin_uso_queda_para_el_agente() -> None:
    pim = pim_inventario()
    pim["operaciones"][6]["entradas"].append(_entrada("motivo", "texto"))
    assert "['motivo']" in _motivo(pim, "decrease_stock")


def test_un_alta_que_no_da_valor_a_una_columna_obligatoria_queda_para_el_agente() -> None:
    pim = pim_inventario()
    pim["operaciones"][1]["entradas"] = [e for e in pim["operaciones"][1]["entradas"] if e["nombre"] != "minimum_stock"]
    assert "minimum_stock" in _motivo(pim, "register_product")


def test_una_operacion_con_estrategia_queda_para_el_agente() -> None:
    pim = pim_inventario()
    psm, _ = pim_a_psm(pim)
    patrones = {"estrategias": [{"regla": "RN-01", "operaciones": ["OP-07"], "aplicar": True}]}
    decision = next(d for d in derivar_cuerpos(psm, pim, patrones).decisiones if d.nombre == "decrease_stock")
    assert decision.origen == "llm" and "Strategy" in decision.motivo


def test_un_pim_con_condiciones_de_texto_no_rompe_la_derivacion() -> None:
    pim = pim_inventario()
    pim["operaciones"][2]["precondiciones"] = ["El producto existe."]
    assert "no tiene OCL" in _motivo(pim, "get_product")


# --------------------------------------------------------------------------
# Codigo generado
# --------------------------------------------------------------------------


def _cuerpo(derivacion, nombre: str) -> str:
    identificador = {d.nombre: d.operacion for d in derivacion.decisiones}[nombre]
    return next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == identificador)


def test_el_codigo_carga_la_instancia_por_su_clave_y_traduce_las_guardas() -> None:
    _, _, derivacion = _derivar()
    codigo = _cuerpo(derivacion, "decrease_stock")
    assert "product = session.get(Product, product_id)" in codigo
    assert "if not (quantity > 0 and product.stock >= quantity):" in codigo
    assert "stock_previo = product.stock" in codigo
    assert "product.stock = stock_previo - quantity" in codigo


def test_la_unicidad_se_consulta_y_no_recorre_la_tabla() -> None:
    _, _, derivacion = _derivar()
    codigo = _cuerpo(derivacion, "register_product")
    assert "select(Product).filter_by(name=name)).first() is None" in codigo
    assert "category = session.get(Category, category_id) if category_id is not None else None" in codigo


def test_la_hexagonal_usa_la_unidad_de_trabajo() -> None:
    _, _, derivacion = _derivar("hexagonal")
    codigo = _cuerpo(derivacion, "decrease_stock")
    assert "uow.products.obtener(product_id)" in codigo
    assert "uow.products.actualizar(product)" in codigo and "uow.commit()" in codigo
    assert "session" not in codigo


# --------------------------------------------------------------------------
# Traductor OCL -> Python
# --------------------------------------------------------------------------


def _traductor(**entradas: str) -> Traductor:
    pim = pim_inventario()
    psm, _ = pim_a_psm(pim)
    modelo = Modelo.de(pim, psm)
    variables = {nombre: (nombre, Val(tipo)) for nombre, tipo in entradas.items()}
    return Traductor(modelo, Acceso(False, modelo), Enlaces(set(entradas)), variables)


@pytest.mark.parametrize(
    ("ocl", "esperado"),
    [
        ("price > 0 and name <> ''", "price > 0 and name != ''"),
        ("price * 1.5 > 3", 'price * Decimal("1.5") > 3'),
        ("name = null", "name is None"),
        ("not (price > 0 or name = 'x')", "not (price > 0 or name == 'x')"),
        ("price > 0 implies name <> ''", "not price > 0 or name != ''"),
        ("price - (price - 1) > 0", "price - (price - 1) > 0"),
    ],
)
def test_traduccion_de_expresiones(ocl: str, esperado: str) -> None:
    assert _traductor(price="decimal", name="texto").condicion(ocl) == esperado


def test_comparar_fecha_con_texto_no_se_traduce() -> None:
    """Fecha contra fecha y hora si se traduce desde M2 (el dia calendario): test_cuerpos_m2."""
    with pytest.raises(NoTraducible, match="tipos distintos"):
        _traductor(dia="fecha", nombre="texto").condicion("dia < nombre")


def test_pre_fuera_de_una_postcondicion_no_se_traduce() -> None:
    with pytest.raises(NoTraducible):
        _traductor(product_id="referencia").condicion(
            "product.allInstances()->any(p | p = product_id).stock@pre > 0"
        )


def test_una_instancia_por_clave_se_protege_contra_su_ausencia() -> None:
    traductor = _traductor(product_id="referencia")
    condicion = traductor.condicion("product.allInstances()->any(p | p = product_id).stock > 0")
    assert condicion == "product is not None and product.stock > 0"
    assert [e.variable for e in traductor.enlaces.lista] == ["product"]


def test_comparar_un_rol_con_una_referencia_usa_la_clave_foranea() -> None:
    traductor = _traductor(category_id="referencia")
    condicion = traductor.condicion("product.allInstances()->exists(p | p.category = category_id)")
    assert condicion == "session.scalars(select(Product).filter_by(category_id=category_id)).first() is not None"


# --------------------------------------------------------------------------
# El proyecto generado funciona (SQLite, los dos estilos)
# --------------------------------------------------------------------------


def _proyecto(estilo: str) -> list[dict[str, Any]]:
    pim, psm, derivacion = _derivar(estilo)
    parametro = "uow" if estilo == "hexagonal" else "session"
    op = next(o for o in pim["operaciones"] if o["nombre"] == "suggest_reorder")
    stub = {
        "origen_pim": op["identificador"],
        "codigo": f"{firma_operacion(op, estilo)}\n    raise NotImplementedError({parametro}, product_id)\n",
        "imports": [],
    }
    archivos = ensamblar(
        render_esqueleto(psm, pim, None, None, derivacion.derivadas),
        derivacion.cuerpos + [stub],
        puntos_de_extension(psm, pim),
    )
    CodeArtifact.model_validate(
        {"pila": psm["pila"], "estilo_arquitectonico": estilo, "archivos": archivos,
         "cuerpos": [d.como_dict() for d in derivacion.decisiones]},
        context=contexto_code(psm, pim),
    )
    return archivos


_CLIENTE = textwrap.dedent(
    """
    import json, sys
    from fastapi.testclient import TestClient
    from app.core.database import Base, engine
    import {modelos}  # registra las tablas
    from app.main import app

    Base.metadata.create_all(engine)
    c = TestClient(app)
    r = {{}}
    r["categoria"] = c.post("/categories", json={{"name": "Bebidas"}})
    cat = r["categoria"].json()["id"]
    r["alta"] = c.post("/products", json={{"name": "Agua", "price": "0.50", "stock": 3, "minimum_stock": 5, "category_id": cat}})
    pid = r["alta"].json()["id"]
    r["duplicado"] = c.post("/products", json={{"name": "Agua", "price": "0.50", "stock": 3, "minimum_stock": 5}})
    r["categoria_inexistente"] = c.post("/products", json={{"name": "Pan", "price": "1", "stock": 1, "minimum_stock": 1, "category_id": 999}})
    r["consulta"] = c.get(f"/products/{{pid}}")
    r["inexistente"] = c.get("/products/999")
    r["bajo_minimo"] = c.get("/products")
    r["por_categoria"] = c.get("/products/list-products-by-category", params={{"category_id": cat}})
    r["precio"] = c.put(f"/products/{{pid}}", json={{"product_id": pid, "new_price": "0.75"}})
    r["precio_invalido"] = c.put(f"/products/{{pid}}", json={{"product_id": pid, "new_price": "-1"}})
    r["descuento_stock"] = c.post(f"/products/{{pid}}/decrease-stock", json={{"product_id": pid, "quantity": 2}})
    r["sin_stock"] = c.post(f"/products/{{pid}}/decrease-stock", json={{"product_id": pid, "quantity": 9}})
    r["valor"] = c.get(f"/products/{{pid}}/get-stock-value")
    r["categoria_con_productos"] = c.request("DELETE", f"/categories/{{cat}}", json={{"category_id": cat}})
    r["descontinuar"] = c.request("DELETE", f"/products/{{pid}}", json={{"product_id": pid}})
    r["descontinuar_otra_vez"] = c.request("DELETE", f"/products/{{pid}}", json={{"product_id": pid}})
    vacia = c.post("/categories", json={{"name": "Vacia"}}).json()["id"]
    r["borrar_categoria"] = c.request("DELETE", f"/categories/{{vacia}}", json={{"category_id": vacia}})
    r["categoria_borrada"] = c.request("DELETE", f"/categories/{{vacia}}", json={{"category_id": vacia}})
    print(json.dumps({{k: [v.status_code, v.json()] for k, v in r.items()}}))
    """
)


@pytest.mark.parametrize("estilo", ["por_capas", "hexagonal"])
def test_la_api_generada_cumple_los_contratos(estilo: str, tmp_path: Path) -> None:
    destino = escribir_en_disco(_proyecto(estilo), estilo, tmp_path)
    modelos = "app.adapters.outbound.persistence.models" if estilo == "hexagonal" else "app.models"
    (destino / "cliente.py").write_text(_CLIENTE.format(modelos=modelos), encoding="utf-8")
    entorno = {**os.environ, "DATABASE_URL": f"sqlite:///{(destino / 'app.db').as_posix()}"}
    salida = subprocess.run(
        [sys.executable, "cliente.py"], cwd=destino, env=entorno, capture_output=True, text=True, timeout=120
    )
    assert salida.returncode == 0, salida.stderr[-3000:]
    r = json.loads(salida.stdout.strip().splitlines()[-1])
    estados = {k: v[0] for k, v in r.items()}

    assert estados["categoria"] == 201 and estados["alta"] == 201
    assert r["alta"][1]["status"] == "activo"  # valor inicial del PIM
    assert estados["duplicado"] == 422 and "otro producto" in r["duplicado"][1]["detail"]
    assert estados["categoria_inexistente"] == 422
    assert estados["consulta"] == 200 and r["consulta"][1]["name"] == "Agua"
    assert estados["inexistente"] == 422 and "No existe product" in r["inexistente"][1]["detail"]
    assert [p["name"] for p in r["bajo_minimo"][1]] == ["Agua"]
    assert [p["name"] for p in r["por_categoria"][1]] == ["Agua"]
    assert estados["precio"] == 200 and float(r["precio"][1]["price"]) == 0.75
    assert estados["precio_invalido"] == 422
    assert estados["descuento_stock"] == 200 and r["descuento_stock"][1]["stock"] == 1
    assert estados["sin_stock"] == 422 and "suficiente" in r["sin_stock"][1]["detail"]
    assert estados["valor"] == 200 and float(r["valor"][1]["value"]) == 0.75
    assert r["valor"][1]["name"] == "Agua"
    assert estados["categoria_con_productos"] == 422
    assert estados["descontinuar"] == 200 and r["descontinuar"][1]["status"] == "descontinuado"
    assert estados["descontinuar_otra_vez"] == 422
    assert estados["borrar_categoria"] == 200 and estados["categoria_borrada"] == 422


# --------------------------------------------------------------------------
# Agente de codigo: solo recibe lo que el PIM no especifica
# --------------------------------------------------------------------------


def test_si_todo_se_deriva_no_se_llama_al_modelo() -> None:
    from agents.code_agent import generate_code
    from tests.dobles import LLMQueFalla

    pim = pim_inventario()
    pim["operaciones"] = pim["operaciones"][:-1]  # sin suggest_reorder
    psm, _ = pim_a_psm(pim)
    llm = LLMQueFalla()
    resultado = generate_code(psm, pim, llm=llm)

    assert resultado.artifact is not None, resultado.errors
    assert llm.llamadas == 0
    assert resultado.token_usage["total"] == 0
    origenes = {c["origen"] for c in resultado.artifact["cuerpos"]}
    assert origenes == {"plantilla", "ocl"}
    # Ningun archivo lo escribio el modelo.
    assert {a["origen"] for a in resultado.artifact["archivos"]} == {"plantilla"}


def test_el_modelo_solo_recibe_las_operaciones_no_derivadas() -> None:
    from agents.code_agent import generate_code
    from tests.dobles import LLMSimulado

    pim = pim_inventario()
    psm, _ = pim_a_psm(pim)
    op = next(o for o in pim["operaciones"] if o["nombre"] == "suggest_reorder")
    cuerpo = f"{firma_operacion(op)}\n    \"\"\"Sugiere reponer.\"\"\"\n    raise ValueError('sin datos')\n"
    intruso = {"origen_pim": "OP-07", "codigo": "def decrease_stock(session, product_id, quantity):\n    return {}\n"}
    llm = LLMSimulado([{"cuerpos": [{"origen_pim": op["identificador"], "codigo": cuerpo}, intruso]}])
    resultado = generate_code(psm, pim, llm=llm)

    assert resultado.artifact is not None, resultado.errors
    peticion = str(llm.invocaciones[0][-1].content)
    assert "suggest_reorder" in peticion and "decrease_stock" not in peticion
    archivo = next(a for a in resultado.artifact["archivos"] if a["ruta"] == "app/services/decrease_stock.py")
    # El cuerpo que el modelo envio para una operacion derivada se ignora.
    assert "stock_previo" in archivo["contenido"] and archivo["origen"] == "plantilla"
    reorden = next(a for a in resultado.artifact["archivos"] if a["ruta"] == "app/services/suggest_reorder.py")
    assert reorden["origen"] == "mixto"


def test_copiar_el_pim_no_lo_altera() -> None:
    original = pim_inventario()
    copia = copy.deepcopy(original)
    _derivar()
    assert original == copia


@pytest.mark.parametrize("estilo", ["por_capas", "hexagonal"])
def test_el_filtro_de_un_listado_carga_la_instancia_que_nombra(estilo: str) -> None:
    """Una instancia en el filtro de un listado se carga antes de usarse (antes daba NameError)."""
    pim = pim_inventario()
    pim["operaciones"].append(
        _op(12, "list_products_of_category", "product", "listado", [_entrada("category_id", "referencia")],
            [_cond("La categoria existe.", "category.allInstances()->select(c | c = category_id)->notEmpty()")],
            [_cond("Solo los productos de esa categoria.",
                   "result->forAll(r | product.allInstances()->select(p | p.category = "
                   "category.allInstances()->any(c | c = category_id))->exists(p | p.name = r.name))")],
            salida_es_coleccion=True))
    psm, _ = pim_a_psm(pim, estilo)
    derivacion = derivar_cuerpos(psm, pim)
    assert next(d.origen for d in derivacion.decisiones if d.operacion == "OP-12") == "ocl"
    codigo = next(c["codigo"] for c in derivacion.cuerpos if c["origen_pim"] == "OP-12")
    assert "category.id" in codigo
    assert codigo.index("category = ") < codigo.index("category.id")
