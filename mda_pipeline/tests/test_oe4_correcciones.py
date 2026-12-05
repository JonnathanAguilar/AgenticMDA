"""Correcciones de la plataforma tras la primera corrida del OE4 (caso «Reina del Cisne», 9-nov)."""

from __future__ import annotations

import copy
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from agents.base import validate_candidate
from schemas.layers.pim import PIMArtifact, problema_de_valor, TipoLogico
from services.transformaciones.cim_a_pim import ensamblar_pim
from services.transformaciones.crud import completar_crud, es_baja_logica
from services.transformaciones.cuerpos import derivar_cuerpos
from services.transformaciones.pim_a_psm import pim_a_psm

OE4 = Path(__file__).parent / "fixtures" / "oe4"
DERIVADOS = ("dominio", "resumen_negocio", "terminos", "acceso")


def _leer(nombre: str) -> dict[str, Any]:
    return json.loads((OE4 / f"{nombre}.json").read_text(encoding="utf-8"))


def _logico(pim: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in pim.items() if k not in DERIVADOS}


@pytest.fixture(scope="module")
def cim() -> dict[str, Any]:
    return _leer("cim_corrida1")


@pytest.fixture(scope="module")
def cadena(cim: dict[str, Any]) -> dict[str, Any]:
    """El PIM corregido por la cadena completa, en el estilo de la corrida (hexagonal)."""
    completo = ensamblar_pim(completar_crud(_logico(_leer("pim_corregido")), cim), cim)
    psm, _ = pim_a_psm(completo, estilo="hexagonal")
    derivacion = derivar_cuerpos(psm, completo)
    origen = {d.nombre: getattr(d.origen, "value", d.origen) for d in derivacion.decisiones}
    codigo = {c["origen_pim"]: c["codigo"] for c in derivacion.cuerpos}
    operaciones = {o["nombre"]: o for o in completo["operaciones"]}
    return {"pim": completo, "psm": psm, "origen": origen, "codigo": codigo, "operaciones": operaciones}


def _codigo(cadena: dict[str, Any], nombre: str) -> str:
    return cadena["codigo"][cadena["operaciones"][nombre]["identificador"]]


# --- Micro-QA del PIM ----------------------------------------------------------


def test_el_pim_de_la_corrida_1_se_rechaza_por_f5_y_f8(cim: dict[str, Any]) -> None:
    _, error = validate_candidate(PIMArtifact, _logico(_leer("pim_corrida1")), context={"cim": cim})
    assert error is not None
    assert "'sale_number'" in error and "consecutivo" in error  # F5
    assert "['name', 'size', 'color']" in error and "identificador_natural" in error  # F8


def test_el_pim_corregido_supera_el_micro_qa(cim: dict[str, Any]) -> None:
    _, error = validate_candidate(PIMArtifact, _logico(_leer("pim_corregido")), context={"cim": cim})
    assert error is None, error


def test_un_consecutivo_que_se_lee_no_es_un_atributo_sin_escritura(cim: dict[str, Any]) -> None:
    """Corrida 2 (9-nov): la nota de venta leia sale_number y el Micro-QA lo daba por nunca escrito."""
    pim = _logico(_leer("pim_corregido"))
    nota = next(o for o in pim["operaciones"] if o["nombre"] == "issue_sales_note")
    nota["precondiciones"].append({
        "texto": "La venta tiene numero.",
        "ocl": "sale.allInstances()->any(s | s = sale_id).sale_number > 0",
    })
    _, error = validate_candidate(PIMArtifact, pim, context={"cim": cim})
    assert error is None or "nunca cambian" not in error, error


def test_consecutivo_solo_vale_para_enteros() -> None:
    assert problema_de_valor("consecutivo", TipoLogico.ENTERO, []) is None
    assert "solo aplica" in problema_de_valor("consecutivo", TipoLogico.TEXTO, [])


def test_un_numero_con_formato_que_pone_el_sistema_es_texto_y_se_admite(cim: dict[str, Any]) -> None:
    """La factura del SRI (texto con formato) no tiene otra forma en el metamodelo: no se rechaza."""
    pim = _logico(_leer("pim_corregido"))
    venta = next(o for o in pim["operaciones"] if o["nombre"] == "register_sale")
    venta["entradas"].append({
        "nombre": "receipt_code", "tipo_logico": "texto", "tipo_elemento": None, "obligatorio": False,
        "descripcion": "Codigo de recibo asignado por el sistema.", "coincidencia": None,
    })
    venta["postcondiciones"].append({"texto": "Guarda el codigo.", "ocl": "receipt_code = receipt_code"})
    _, error = validate_candidate(PIMArtifact, pim, context={"cim": cim})
    assert error is None or "receipt_code" not in error


# --- F5: el numero lo pone la base ----------------------------------------------


def test_f5_el_numero_de_venta_sale_de_una_secuencia(cadena: dict[str, Any]) -> None:
    ventas = next(t for t in cadena["psm"]["tablas"] if t["nombre"] == "sales")
    numero = next(c for c in ventas["columnas"] if c["nombre"] == "sale_number")
    assert numero["valor_por_defecto"] == {"clase": "secuencia", "valor": "sales_sale_number_seq"}
    alta = next(r for r in cadena["psm"]["rutas"] if r["metodo"] == "POST" and r["ruta"] == "/sales")
    assert "sale_number" not in alta["esquema_entrada"] and "sale_number" in alta["esquema_salida"]


def test_f5_el_ddl_crea_la_secuencia_antes_de_la_tabla(cadena: dict[str, Any]) -> None:
    from services.m2t_service import render_esqueleto

    ddl = render_esqueleto(cadena["psm"])["sql/schema.sql"]
    assert ddl.index("CREATE SEQUENCE IF NOT EXISTS sales_sale_number_seq;") < ddl.index("CREATE TABLE IF NOT EXISTS sales (")
    assert "sale_number INTEGER NOT NULL DEFAULT nextval('sales_sale_number_seq')" in ddl


# --- F2/F3/F7: la venta se deriva sin LLM, con el precio vigente -----------------


def test_f2_f3_la_venta_no_recibe_precio_ni_costo_y_los_copia_del_producto(cadena: dict[str, Any]) -> None:
    from services.transformaciones.detalle import elementos_de

    venta = cadena["operaciones"]["register_sale"]
    contrato = elementos_de(venta, cadena["pim"], cadena["psm"])[0]
    assert {c.nombre for c in contrato.campos} == {"product_id", "quantity"}
    assert {c.nombre: c.regla for c in contrato.calculados}["unit_price"] == "copia"
    codigo = _codigo(cadena, "register_sale")
    assert 'elemento["unit_price"] = uow.products.obtener(elemento[\'product_id\']).sale_price' in codigo
    assert 'elemento["unit_cost"] = uow.products.obtener(elemento[\'product_id\']).purchase_price' in codigo


def test_la_venta_y_la_compra_se_derivan_en_la_hexagonal(cadena: dict[str, Any]) -> None:
    assert cadena["origen"]["register_sale"] in ("ocl", "plantilla")
    assert cadena["origen"]["register_purchase"] in ("ocl", "plantilla")
    compra = _codigo(cadena, "register_purchase")
    assert "uow.purchase_lines.agregar(linea)" in compra and "uow.products.actualizar(product)" in compra


def test_f7_las_altas_exigen_el_producto_activo(cadena: dict[str, Any]) -> None:
    for nombre in ("register_sale", "register_purchase", "register_initial_inventory", "register_write_off"):
        textos = [c["ocl"] for c in cadena["operaciones"][nombre]["precondiciones"]]
        assert any("product.allInstances()" in t and ".status = 'activo'" in t for t in textos), nombre
    assert "status == 'activo'" in _codigo(cadena, "register_sale")


def test_n1_la_baja_logica_no_exige_que_nadie_use_el_producto(cadena: dict[str, Any]) -> None:
    baja = cadena["operaciones"]["deactivate_product"]
    assert es_baja_logica(baja)
    assert not any("Ningun registro" in c["texto"] for c in baja["precondiciones"])


def test_las_bajas_fisicas_siguen_exigiendo_que_nadie_use_el_registro() -> None:
    from tests.test_crud_catalogos import _leer as leer_referencia

    pim, cim_ref = leer_referencia("facturacion_tienda", "pim"), leer_referencia("facturacion_tienda", "cim")
    refinado = completar_crud(pim, cim_ref)
    bajas = [o for o in refinado["operaciones"] if o["naturaleza"] == "eliminacion" and not es_baja_logica(o)]
    assert bajas and all(any("Ningun registro" in c["texto"] for c in o["precondiciones"]) for o in bajas)


# --- F1 y F4: las formulas que pide el prompt v13 se derivan ---------------------


def test_f1_la_ganancia_resta_el_margen_de_lo_devuelto(cadena: dict[str, Any]) -> None:
    codigo = _codigo(cadena, "get_monthly_profit")
    assert "unit_price - " in codigo and "refund_amount" not in codigo


# --- F8: la ropa por talla y color ---------------------------------------------


def test_f8_la_unicidad_es_nombre_talla_y_color_con_nulos_iguales(cadena: dict[str, Any]) -> None:
    from services.m2t_service import render_esqueleto

    ddl = render_esqueleto(cadena["psm"])["sql/schema.sql"]
    assert "UNIQUE NULLS NOT DISTINCT (name, size, color)" in ddl
    assert "uq_products_name UNIQUE" not in ddl


# --- F9: la nota de una venta sin cliente es un 422 ----------------------------


def test_f9_navegar_un_rol_opcional_exige_que_exista() -> None:
    pim = _leer("pim_corrida1")
    completo = ensamblar_pim(completar_crud(_logico(pim), _leer("cim_corrida1")), _leer("cim_corrida1"))
    psm, _ = pim_a_psm(completo, estilo="hexagonal")
    codigo = next(c["codigo"] for c in derivar_cuerpos(psm, completo).cuerpos if c["origen_pim"] == "OP-13")
    assert "sale.customer_id is not None and uow.customers.obtener(sale.customer_id).full_name != ''" in codigo


# --- F10: las lineas en la consulta, los listados y la linea desde la venta -----


def test_f10_la_consulta_y_el_alta_de_la_venta_devuelven_sus_lineas(cadena: dict[str, Any]) -> None:
    rutas = {(r["metodo"], r["ruta"]): r for r in cadena["psm"]["rutas"]}
    for clave in (("GET", "/sales/{sale_id}"), ("POST", "/sales"), ("GET", "/purchases/{purchase_id}")):
        assert rutas[clave]["detalles"], clave
    assert '"sale_lines": [{"id": x.id' in _codigo(cadena, "get_sale")
    # Un informe sobre la venta no trae lineas.
    assert not rutas[("GET", "/sales/get-monthly-profit")]["detalles"]


def test_f10_cada_documento_tiene_su_listado(cadena: dict[str, Any]) -> None:
    listados = {(r["metodo"], r["ruta"]) for r in cadena["psm"]["rutas"]}
    for ruta in ("/sales", "/purchases", "/sale-returns", "/inventory-write-offs"):
        assert ("GET", ruta) in listados, ruta


def test_f10_la_devolucion_elige_la_linea_desde_la_venta(cadena: dict[str, Any], cim: dict[str, Any]) -> None:
    from services.modelo_frontend import construir_modelo

    modelo = construir_modelo(cadena["psm"], None, cim)
    devolucion = next(o for e in modelo["entidades"] for o in e["operaciones"] if o["ruta"] == "/sale-returns" and o["metodo"] == "POST")
    linea = next(c for c in devolucion["entrada"] if c["nombre"] == "sale_line_id")
    cabecera = linea["referencia"]["cabecera"]
    assert cabecera["consulta"] == "/sales/{sale_id}" and cabecera["campo_lineas"] == "sale_lines"


def test_f10_las_sondas_capturan_la_linea_de_la_venta(cadena: dict[str, Any]) -> None:
    from agents.qa_agent import capturar, lineas_anidadas, planificar_sondas

    capturados: dict[str, dict[str, Any]] = {}
    capturar({"id": 1, "sale_lines": [{"id": 7, "quantity": "1.00"}]}, capturados, "sale", True, lineas_anidadas(cadena["psm"]))
    assert capturados["sale_line"]["id"] == 7
    orden = [s.ruta for s in planificar_sondas(cadena["psm"], cadena["pim"]) if s.metodo == "POST"]
    assert orden.index("/sales") < orden.index("/sale-returns")


# --- F11: el oraculo con una cuenta mal hecha ----------------------------------


_CRITERIO_3 = "El sistema muestra un solo total de la tienda de 5.60 (0.40 + 0.70 + 5.00), sin separar por rubro."


def test_f11_el_plan_con_una_cuenta_mal_hecha_se_devuelve_al_agente() -> None:
    from schemas.layers.aceptacion import Escenario, Paso, problemas_del_escenario

    escenario = Escenario(historia="HU-12", criterio=3, dado="Una tienda con tres ventas.", cuando="Consulta el mes.",
                          entonces=_CRITERIO_3, pasos=[Paso(operacion="OP-19", espera="exito")])
    assert any("da 6.10" in p for p in problemas_del_escenario(escenario, {}))


def test_f11_las_cuentas_bien_hechas_no_se_marcan() -> None:
    from services.aritmetica import inconsistentes

    assert not inconsistentes("una ganancia de 4.00 (10 x (1.50 - 1.10))", "queda en 3.20 (8 x 0.40)", "2,00 (4 × 0,50)")


def test_f11_si_el_sistema_dio_la_cuenta_correcta_el_criterio_es_inconsistente() -> None:
    from agents.aceptacion_agent import causa_de_la_diferencia
    from schemas.layers.aceptacion import Escenario, Paso

    paso = Paso(operacion="OP-19", espera="exito", campos_esperados={"profit_amount": 5.6})
    escenario = Escenario(historia="HU-12", criterio=3, dado="x" * 5, cuando="x" * 5, entonces=_CRITERIO_3, pasos=[paso])
    assert causa_de_la_diferencia(escenario, paso, {"profit_amount": "6.1000"}) is not None
    assert causa_de_la_diferencia(escenario, paso, {"profit_amount": "1.0000"}) is None


# --- F12: datos de sonda que cumplen el formato ---------------------------------


def test_f12_los_numeros_de_documento_de_la_sonda_son_digitos(cadena: dict[str, Any]) -> None:
    from agents.qa_agent import planificar_sondas

    proveedor = next(s for s in planificar_sondas(cadena["psm"], cadena["pim"]) if s.metodo == "POST" and s.ruta == "/suppliers")
    valores = {c.nombre: c.valor for c in proveedor.campos}
    assert valores["tax_id"].isdigit() and len(valores["tax_id"]) >= 10
    assert valores["mobile_phone"].isdigit() and len(valores["mobile_phone"]) == 10


# --- F13: etiquetas, tildes y mensajes -----------------------------------------


def test_f13_etiquetas_en_el_idioma_del_negocio() -> None:
    from services.etiquetas import desde_descripcion

    assert desde_descripcion("Precio de venta del producto.") == "Precio de venta"
    assert desde_descripcion("Nombre del cliente que pide nota de venta.") == "Nombre del cliente"
    assert desde_descripcion("Unidad de medida: libra, kilo, unidad, galón o litro.") == "Unidad de medida"


def test_f13_la_api_acepta_la_palabra_con_tilde(cadena: dict[str, Any]) -> None:
    from services.m2t_service import render_esqueleto

    esquema = next(c for r, c in render_esqueleto(cadena["psm"]).items() if r.endswith("schemas/product.py"))
    import sys
    import types

    modulo = types.ModuleType("esquema_producto_oe4")
    sys.modules[modulo.__name__] = modulo
    esquema = esquema.replace("from app.core.tipos import Mes", "Mes = str")
    exec(compile(esquema, "product.py", "exec"), modulo.__dict__)  # noqa: S102 - codigo generado en la prueba
    entrada = modulo.RegisterProductEntrada(
        name="Aceite", sale_price="3.50", purchase_price="2.80", stock_quantity="1", unit_of_measure="Galón"
    )
    assert entrada.unit_of_measure == "galon"


def test_f13_los_rechazos_de_la_base_hablan_del_negocio(cadena: dict[str, Any]) -> None:
    from services.m2t_service import render_esqueleto

    main = render_esqueleto(cadena["psm"])["app/main.py"]
    assert '"ck_suppliers_mobile_phone_longitud"' in main and "debe tener exactamente 10 caracteres" in main.encode().decode("unicode_escape")
    assert "Los datos incumplen la restriccion" not in main


# --- Sondas negativas -----------------------------------------------------------


class _Servidor:
    """Un servicio de juguete: acepta todo salvo lo que sus reglas rechazan."""

    def __init__(self, reglas: dict[str, Any], eco: bool = True) -> None:
        self.reglas, self.enviados, self.eco = reglas, [], eco

    def __call__(self, metodo: str, ruta: str, cuerpo: dict[str, Any] | None, origen: str) -> tuple[int, Any]:
        self.enviados.append((ruta, copy.deepcopy(cuerpo)))
        for regla in self.reglas.get(ruta, []):
            if regla(cuerpo, self.enviados):
                return 422, {"detail": "regla"}
        return 201, {"id": len(self.enviados), **((cuerpo or {}) if self.eco else {})}


def _contexto(cadena: dict[str, Any], **extra: Any):
    from services import sondas_negativas

    aceptadas = [
        sondas_negativas.Aceptada("OP-01", "product", "POST", "/products",
                                  {"name": "p", "sale_price": "10.00", "purchase_price": "8.00", "stock_quantity": "5",
                                   "unit_of_measure": "kilo", "expiry_date": "2099-01-01"}),
        sondas_negativas.Aceptada(cadena["operaciones"]["register_sale"]["identificador"], "sale", "POST", "/sales",
                                  {"lines": [{"product_id": 1, "quantity": "1.00"}]}),
        sondas_negativas.Aceptada(cadena["operaciones"]["register_sale_return"]["identificador"], "sale_return", "POST",
                                  "/sale-returns", {"sale_line_id": 1, "quantity": "1.00"}),
    ]
    return sondas_negativas.Contexto(cadena["pim"], cadena["psm"], aceptadas, extra.get("bajas", {}), datetime(2026, 11, 9))


def test_las_sondas_negativas_detectan_lo_que_el_negocio_prohibe(cadena: dict[str, Any]) -> None:
    from services import sondas_negativas

    resultados = sondas_negativas.ejecutar(_contexto(cadena, bajas={"product": 99}), _Servidor({}))
    familias = {r.familia for r in resultados}
    assert {"valor_negativo", "referencia_dada_de_baja", "fecha_vencida", "campo_derivado", "tope_acumulado"} <= familias
    # Un servicio que acepta todo no cumple ninguna regla (salvo ignorar el campo derivado
    # que no devuelve).
    assert not any(r.conforme for r in resultados if r.familia != "campo_derivado")


def test_las_sondas_negativas_aprueban_un_servicio_que_cumple(cadena: dict[str, Any]) -> None:
    from services import sondas_negativas

    def negativo(cuerpo: dict[str, Any], _: Any) -> bool:
        valores = [*cuerpo.values(), *[v for l in cuerpo.get("lines", []) for v in l.values()]]
        return any(str(v).startswith("-") for v in valores)

    def otro_producto(cuerpo: dict[str, Any], _: Any) -> bool:
        # Solo el producto 1 esta activo y vigente: el dado de baja y el vencido se rechazan.
        return any(l.get("product_id") != 1 for l in cuerpo.get("lines", []))

    def tope(cuerpo: dict[str, Any], enviados: list[Any]) -> bool:
        return sum(1 for r, c in enviados if r == "/sale-returns" and c.get("quantity") == "1.00") > 1

    servidor = _Servidor(
        {"/products": [negativo], "/sales": [negativo, otro_producto], "/sale-returns": [negativo, tope]}, eco=False
    )
    resultados = sondas_negativas.ejecutar(_contexto(cadena, bajas={"product": 99}), servidor)
    malas = [(r.familia, r.mutacion) for r in resultados if not r.conforme]
    assert not malas, malas


# --- Corrida 2 (9-nov): defectos que mostro la corrida con el PIM v13 ---------


def test_la_copia_escrita_con_any_es_una_copia_y_no_un_efecto_sobre_el_producto(cim: dict[str, Any]) -> None:
    """El agente escribio l.unit_price = product.allInstances()->any(p | p = l.product).sale_price."""
    pim = _logico(_leer("pim_corregido"))
    venta = next(o for o in pim["operaciones"] if o["nombre"] == "register_sale")
    for c in venta["postcondiciones"]:
        if "l.product.sale_price" in c["ocl"]:
            c["ocl"] = ("lines->forAll(l | l.unit_price = product.allInstances()->any(p | p = l.product).sale_price and "
                        "l.unit_cost = product.allInstances()->any(p | p = l.product).purchase_price)")
    completo = ensamblar_pim(completar_crud(pim, cim), cim)
    psm, _ = pim_a_psm(completo, estilo="hexagonal")
    codigo = next(c["codigo"] for c in derivar_cuerpos(psm, completo).cuerpos if c["origen_pim"] == venta["identificador"])
    assert "product.sale_price =" not in codigo and "product.purchase_price =" not in codigo
    assert ".sale_price" in codigo


def test_la_devolucion_con_efecto_anidado_se_deriva_con_su_tope(cadena: dict[str, Any]) -> None:
    devolucion = cadena["operaciones"]["register_sale_return"]
    assert cadena["origen"]["register_sale_return"] in ("ocl", "plantilla")
    codigo = _codigo(cadena, "register_sale_return")
    assert "uow.sale_returns.listar()" in codigo and "<= sale_line.quantity" in codigo
    assert "product.stock_quantity = product_stock_quantity_previo + quantity" in codigo
    assert devolucion


def test_la_secuencia_pertenece_a_su_columna_para_reiniciarse(cadena: dict[str, Any]) -> None:
    from services.m2t_service import render_esqueleto

    ddl = render_esqueleto(cadena["psm"])["sql/schema.sql"]
    assert "ALTER SEQUENCE sales_sale_number_seq OWNED BY sales.sale_number;" in ddl


def test_el_plan_puede_nombrar_la_linea_que_devolvio_la_venta(cadena: dict[str, Any]) -> None:
    from agents.aceptacion_agent import _resolver
    from schemas.layers.aceptacion import Escenario, Paso, problemas_del_escenario

    venta = cadena["operaciones"]["register_sale"]["identificador"]
    devolucion = cadena["operaciones"]["register_sale_return"]["identificador"]
    escenario = Escenario(historia="HU-09", criterio=1, dado="xxxxx", cuando="xxxxx", entonces="xxxxx", pasos=[
        Paso(operacion=venta, entradas={"lines": []}, espera="exito"),
        Paso(operacion=devolucion, entradas={"sale_line_id": "$p1.sale_lines[0].id", "quantity": 1}, espera="exito"),
    ])
    contexto = {"pim": cadena["pim"], "psm": cadena["psm"]}
    assert not [p for p in problemas_del_escenario(escenario, contexto) if "sale_lines" in p]
    assert _resolver("$p1.sale_lines[0].id", [{"id": 1, "sale_lines": [{"id": 7}]}], {}) == 7


def test_en_la_compra_el_producto_toma_el_precio_de_la_linea_y_no_al_reves(cadena: dict[str, Any]) -> None:
    """`product...purchase_price = l.unit_price` es un efecto, no una copia (lado izquierdo = destino)."""
    from services.transformaciones.detalle import elementos_de

    compra = cadena["operaciones"]["register_purchase"]
    contrato = elementos_de(compra, cadena["pim"], cadena["psm"])[0]
    assert "unit_price" in {c.nombre for c in contrato.campos}
    assert "product.purchase_price = elemento.get(\"unit_price\")" in _codigo(cadena, "register_purchase")


def test_la_sonda_de_la_devolucion_no_excede_lo_vendido(cadena: dict[str, Any]) -> None:
    """Corrida 2: la sonda devolvia 100 de una linea de 1 (cantidad de reposicion) y se rechazaba con razon."""
    from agents.qa_agent import planificar_sondas

    devolucion = next(s for s in planificar_sondas(cadena["psm"], cadena["pim"]) if s.metodo == "POST" and s.ruta == "/sale-returns")
    assert {c.nombre: c.valor for c in devolucion.campos}["quantity"] in ("1.00", 1)


def test_la_baja_con_un_booleano_tambien_exige_la_fila_activa(cim: dict[str, Any]) -> None:
    """Corrida 2d: el PIM modelo la baja como is_active = false y se vendio un producto dado de baja."""
    from services.transformaciones.crud import estados_de_baja, exigir_activas

    pim = _logico(_leer("pim_corregido"))
    producto = next(e for e in pim["entidades"] if e["identificador"] == "product")
    producto["atributos"] = [a for a in producto["atributos"] if a["nombre"] != "status"] + [{
        "nombre": "is_active", "tipo_logico": "booleano", "obligatorio": True, "descripcion": "Si sigue en el catalogo.",
        "valores_admitidos": [], "valor_inicial": "true", "longitud_minima": None, "longitud_maxima": None,
    }]
    baja = next(o for o in pim["operaciones"] if o["nombre"] == "deactivate_product")
    baja["postcondiciones"] = [{"texto": "Queda inactivo.", "ocl": "self.is_active = false"}]
    assert estados_de_baja(pim)["product"] == ("is_active", "true")
    venta = next(o for o in exigir_activas(pim, cim) if o["nombre"] == "register_sale")
    assert any("is_active = true" in c["ocl"] for c in venta["precondiciones"])


def test_las_lineas_de_la_cabecera_nueva_son_las_de_la_entrada(cim: dict[str, Any]) -> None:
    """Corrida 2e: self.sale_line->forAll(l | l.unit_price = l.product.sale_price) dejaba la venta al LLM."""
    from services.transformaciones.detalle import elementos_de

    pim = _logico(_leer("pim_corregido"))
    venta = next(o for o in pim["operaciones"] if o["nombre"] == "register_sale")
    for c in venta["postcondiciones"]:
        c["ocl"] = c["ocl"].replace("lines->forAll", "self.sale_line->forAll")
    completo = ensamblar_pim(completar_crud(pim, cim), cim)
    psm, _ = pim_a_psm(completo, estilo="hexagonal")
    origen = {d.nombre: getattr(d.origen, "value", d.origen) for d in derivar_cuerpos(psm, completo).decisiones}
    assert origen["register_sale"] in ("ocl", "plantilla")
    op = next(o for o in completo["operaciones"] if o["nombre"] == "register_sale")
    assert {c.nombre for c in elementos_de(op, completo, psm)[0].campos} == {"product_id", "quantity"}


# --- R4: el contrato publica lo que la base hace cumplir --------------------------

def _modulo_de_esquema(cadena: dict[str, Any], archivo: str, nombre: str):
    from services.m2t_service import render_esqueleto
    import sys
    import types

    esquema = next(c for r, c in render_esqueleto(cadena["psm"]).items() if r.endswith(f"schemas/{archivo}"))
    modulo = types.ModuleType(nombre)
    sys.modules[modulo.__name__] = modulo
    esquema = esquema.replace("from app.core.tipos import Mes", "Mes = str")
    exec(compile(esquema, archivo, "exec"), modulo.__dict__)  # noqa: S102 - codigo generado en la prueba
    return modulo


def test_r4_el_openapi_publica_los_valores_admitidos(cadena: dict[str, Any]) -> None:
    modulo = _modulo_de_esquema(cadena, "product.py", "esquema_producto_r4_enum")
    propiedad = modulo.RegisterProductEntrada.model_json_schema()["properties"]["unit_of_measure"]
    assert propiedad["enum"] == ["libra", "kilo", "unidad", "galon", "litro"]


def test_r4_el_openapi_publica_la_longitud_minima(cadena: dict[str, Any]) -> None:
    modulo = _modulo_de_esquema(cadena, "supplier.py", "esquema_proveedor_r4_longitud")
    entrada = next(
        getattr(modulo, n) for n in dir(modulo)
        if n.startswith("Register") and n.endswith("Entrada")
    )
    propiedades = entrada.model_json_schema()["properties"]
    assert propiedades["tax_id"]["minLength"] == 10
    assert propiedades["name"]["minLength"] == 1


def test_r4_publicar_no_valida_en_la_api_la_regla_sigue_en_la_base(cadena: dict[str, Any]) -> None:
    modulo = _modulo_de_esquema(cadena, "supplier.py", "esquema_proveedor_r4_sin_validar")
    entrada = next(
        getattr(modulo, n) for n in dir(modulo)
        if n.startswith("Register") and n.endswith("Entrada")
    )
    datos = {k: "x" for k, v in entrada.model_fields.items() if v.is_required()}
    assert entrada(**datos).tax_id == "x"  # el CHECK de la base responde con el mensaje del negocio


def test_r4_la_api_acepta_el_plural_del_valor_admitido(cadena: dict[str, Any]) -> None:
    modulo = _modulo_de_esquema(cadena, "product.py", "esquema_producto_r4_plural")
    assert modulo.normalizar_opcion("Libras", ["libra", "kilo", "galon"]) == "libra"
    assert modulo.normalizar_opcion("galones", ["libra", "kilo", "galon"]) == "galon"
    assert modulo.normalizar_opcion("Galón", ["libra", "kilo", "galon"]) == "galon"
    assert modulo.normalizar_opcion("metros", ["libra", "kilo", "galon"]) == "metros"


# --- R4: reglas semanticas del Micro-QA del PIM -----------------------------------

def _problemas_de(regla: str, nombre: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """Aplica una sola regla del PIM a un artefacto real de la ferreteria y devuelve su mensaje."""
    import schemas.layers.pim as modulo

    monkeypatch.setattr(modulo, "_REGLAS_DEL_PIM", (regla,))
    with pytest.raises(Exception) as error:
        PIMArtifact.model_validate(_logico(_leer(nombre)))
    return str(error.value)


def test_r4_la_proforma_no_reusa_las_lineas_de_la_venta(monkeypatch: pytest.MonkeyPatch) -> None:
    mensaje = _problemas_de("_detalle_de_su_documento", "pim_ferreteria_b0a7f6", monkeypatch)
    assert "register_proforma" in mensaje and "'sale_line'" in mensaje
    assert "register_sale_from_proforma" not in mensaje  # la venta si recibe sus lineas


def test_r4_un_listado_no_lee_una_entidad_que_nadie_crea(monkeypatch: pytest.MonkeyPatch) -> None:
    mensaje = _problemas_de("_listados_con_filas", "pim_ferreteria_b0a7f6", monkeypatch)
    assert "list_low_stock_items" in mensaje and "'low_stock_item'" in mensaje


def test_r4_el_iva_usa_la_tasa_del_producto(monkeypatch: pytest.MonkeyPatch) -> None:
    mensaje = _problemas_de("_tasas_del_modelo", "pim_ferreteria_8ac078", monkeypatch)
    assert "vat_amount" in mensaje and "vat_rate" in mensaje


def test_r4_una_tasa_unica_sin_atributo_es_valida(monkeypatch: pytest.MonkeyPatch) -> None:
    import schemas.layers.pim as modulo

    monkeypatch.setattr(modulo, "_REGLAS_DEL_PIM", ("_tasas_del_modelo",))
    pim = _logico(_leer("pim_ferreteria_8ac078"))
    for entidad in pim["entidades"]:
        entidad["atributos"] = [a for a in entidad["atributos"] if a["nombre"] != "vat_rate"]
    for operacion in pim["operaciones"]:
        operacion["entradas"] = [e for e in operacion["entradas"] if e["nombre"] != "vat_rate"]
        for c in operacion["precondiciones"] + operacion["postcondiciones"]:
            if "vat_rate" in (c.get("ocl") or ""):
                c["ocl"] = None
    PIMArtifact.model_validate(pim)


def test_r4_un_tope_con_porcentaje_no_es_una_tasa_fija() -> None:
    from schemas.layers.pim import _TASA_FIJA

    assert _TASA_FIJA.search("self.discount <= self.subtotal * 0.10") is None
    assert _TASA_FIJA.search("self.vat_amount = lines->collect(l | l.line_amount * 0.15)->sum()")
    assert _TASA_FIJA.search("self.vat_amount = self.subtotal * 15 / 100")
    assert _TASA_FIJA.search("self.vat_amount = lines->collect(l | l.line_amount * l.vat_rate / 100)->sum()") is None


def test_r4_la_entrada_opcional_toma_el_valor_inicial_de_su_atributo() -> None:
    from schemas.layers.pim import valor_por_omision

    pim = {"entidades": [{"identificador": "sale", "atributos": [
        {"nombre": "discount_percentage", "valor_inicial": "0"},
        {"nombre": "sale_datetime", "valor_inicial": "ahora"},
    ]}]}
    alta = {"naturaleza": "creacion", "entidad_propietaria": "sale", "entradas": [
        {"nombre": "discount_percentage", "obligatorio": False, "tipo_logico": "decimal"},
        {"nombre": "sale_datetime", "obligatorio": False, "tipo_logico": "fecha_hora"},
        {"nombre": "note", "obligatorio": False, "tipo_logico": "texto"},
    ]}
    assert valor_por_omision(pim, alta, "discount_percentage") == "0"
    assert valor_por_omision(pim, alta, "sale_datetime") is None  # lo pone el sistema
    assert valor_por_omision(pim, alta, "note") is None
    assert valor_por_omision(pim, {**alta, "naturaleza": "actualizacion"}, "discount_percentage") is None


def test_r4_el_iva_calculado_respeta_la_nota_de_venta(monkeypatch: pytest.MonkeyPatch) -> None:
    mensaje = _problemas_de("_calculos_respetan_las_invariantes", "pim_ferreteria_r4a", monkeypatch)
    assert "register_sale" in mensaje and "nota_venta" in mensaje


def test_r4_el_calculo_por_caso_con_implies_es_valido(monkeypatch: pytest.MonkeyPatch) -> None:
    import schemas.layers.pim as modulo

    monkeypatch.setattr(modulo, "_REGLAS_DEL_PIM", ("_calculos_respetan_las_invariantes",))
    pim = _logico(_leer("pim_ferreteria_r4a"))
    for operacion in pim["operaciones"]:
        for c in operacion["postcondiciones"]:
            if (c.get("ocl") or "").startswith("self.vat_amount ="):
                c["ocl"] = "self.document_type <> 'nota_venta' implies " + c["ocl"]
    PIMArtifact.model_validate(pim)


def test_r4_el_valor_por_omision_cumple_la_precondicion(monkeypatch: pytest.MonkeyPatch) -> None:
    mensaje = _problemas_de("_entradas_opcionales", "pim_ferreteria_r4c", monkeypatch)
    assert "discount_percentage" in mensaje and "no lo admite" in mensaje


def test_r4_el_iva_de_la_factura_no_queda_sin_calcular(monkeypatch: pytest.MonkeyPatch) -> None:
    mensaje = _problemas_de("_altas_completas", "pim_ferreteria_r4c", monkeypatch)
    assert "vat_amount" in mensaje and "register_sale" in mensaje


def test_r4_una_disyuncion_de_valores_se_lee() -> None:
    from schemas.layers.pim import _valores_de_una_disyuncion

    assert _valores_de_una_disyuncion("discount_percentage = 2 or discount_percentage = 3", "discount_percentage") == ["2", "3"]
    assert _valores_de_una_disyuncion("(x = 'a' or x = 'b')", "x") == ["a", "b"]
    assert _valores_de_una_disyuncion("x > 0", "x") is None


def _cuerpo_del_modelo(fuente: str):
    from types import SimpleNamespace

    from schemas.layers.code import CodeArtifact, OrigenCuerpo

    artefacto = CodeArtifact.model_construct(
        archivos=[SimpleNamespace(ruta="app/services/register_sale.py", contenido=fuente)],
        cuerpos=[SimpleNamespace(operacion="OP-01", nombre="register_sale", origen=OrigenCuerpo.LLM)],
    )
    contexto = {
        "psm": {"rutas": [{"origen_pim": "OP-01", "detalles": [{"campo": "sale_lines"}]}]},
        "pim": {"entidades": [{"atributos": [
            {"nombre": "document_type", "valores_admitidos": ["ruc", "cedula"]},
            {"nombre": "sale_number", "valor_inicial": "consecutivo"},
        ]}]},
    }
    return lambda: CodeArtifact._cuerpos_del_modelo_respetan_el_contrato(artefacto, SimpleNamespace(context=contexto))


def test_r4_un_cuerpo_del_modelo_no_cambia_las_mayusculas_de_una_enumeracion() -> None:
    validar = _cuerpo_del_modelo(
        "def register_sale(session, document_type):\n    tipo = document_type.strip().upper()\n"
        "    return {'sale_lines': []}\n"
    )
    with pytest.raises(ValueError, match="mayusculas de 'document_type'"):
        validar()


def test_r4_un_cuerpo_del_modelo_devuelve_sus_lineas() -> None:
    with pytest.raises(ValueError, match="no devuelve sus lineas en 'sale_lines'"):
        _cuerpo_del_modelo("def register_sale(session):\n    return {'id': 1}\n")()
    _cuerpo_del_modelo("def register_sale(session):\n    return {'id': 1, 'sale_lines': []}\n")()


def test_r4_un_cuerpo_del_modelo_solo_asigna_valores_admitidos() -> None:
    with pytest.raises(ValueError, match="asigna a 'document_type'"):
        _cuerpo_del_modelo("def register_sale(session):\n    x = Sale(document_type=\"RUC\")\n    return {'sale_lines': []}\n")()
    _cuerpo_del_modelo("def register_sale(session, t):\n    x = Sale(document_type=\"cedula\")\n    y = \"a_\" + t\n"
                       "    return {'sale_lines': []}\n")()


def test_r4_el_total_de_la_cabecera_no_queda_sin_calcular(monkeypatch: pytest.MonkeyPatch) -> None:
    import schemas.layers.pim as modulo

    monkeypatch.setattr(modulo, "_REGLAS_DEL_PIM", ("_altas_completas",))
    pim = _logico(_leer("pim_ferreteria_r4f"))
    for operacion in pim["operaciones"]:
        if operacion["nombre"] == "register_purchase":
            operacion["postcondiciones"] = [c for c in operacion["postcondiciones"] if "self.total" not in (c["ocl"] or "")]
    for entidad in pim["entidades"]:
        if entidad["identificador"] == "purchase":
            entidad["invariantes"] = []
    with pytest.raises(Exception, match="no calcula 'total'"):
        PIMArtifact.model_validate(pim)


def test_r4_en_la_hexagonal_el_total_se_calcula_con_las_lineas_recibidas() -> None:
    pim = _leer("pim_ferreteria_r4f")
    psm, _ = pim_a_psm(pim, estilo="hexagonal")
    derivacion = derivar_cuerpos(psm, pim)
    codigo = next(c["codigo"] for c in derivacion.cuerpos if "uow.purchases.agregar" in c["codigo"])
    assert "for elemento in lines]" in codigo
    assert "uow.purchase_lines.listar() if l.purchase_id == purchase.id" not in codigo


def test_r4_el_iva_que_entra_en_el_total_se_calcula(monkeypatch: pytest.MonkeyPatch) -> None:
    mensaje = _problemas_de("_altas_completas", "pim_ferreteria_r4f2", monkeypatch)
    assert "register_quotation" in mensaje and "usa 'vat_amount'" in mensaje


def test_r4_un_cuerpo_del_modelo_no_fija_lo_que_pone_el_sistema() -> None:
    with pytest.raises(ValueError, match="fija 'sale_number'"):
        _cuerpo_del_modelo("def register_sale(session):\n    x = Sale(sale_number=0)\n    return {'sale_lines': []}\n")()


def test_r4_una_entrada_opcional_no_llena_un_atributo_obligatorio(monkeypatch: pytest.MonkeyPatch) -> None:
    mensaje = _problemas_de("_altas_completas", "pim_medio_r4c2", monkeypatch)
    assert "issue_invoice" in mensaje and "invoice_number" in mensaje


def test_r4_un_alta_devuelve_la_fila_que_creo_completa() -> None:
    """El resultado del PIM eligio cinco campos de la venta y la respuesta callaba el descuento."""
    pim = _leer("pim_ferreteria_r4h")
    psm, _ = pim_a_psm(pim, estilo="por_capas")
    venta = next(r for r in psm["rutas"] if r["metodo"] == "POST" and r["ruta"] == "/sales")
    assert {"discount_amount", "document_type", "subtotal", "vat_amount", "total"} <= set(venta["esquema_salida"])
    assert venta["esquema_salida"][0] == "id" and "sale_lines" in venta["esquema_salida"]
    derivacion = derivar_cuerpos(psm, pim)
    assert venta["origen_pim"] in derivacion.derivadas
