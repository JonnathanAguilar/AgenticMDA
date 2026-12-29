"""Informes por plantilla y contratos cumplibles (C7: P5, F04)."""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from pydantic import ValidationError

from schemas.layers.pim import PIMArtifact
from services.m2t_service import ensamblar, escribir_en_disco, puntos_de_extension, render_esqueleto
from services.transformaciones.cuerpos import derivar_cuerpos
from services.transformaciones.pim_a_psm import pim_a_psm
from tests.test_cabecera_detalle import pim_comercio
from tests.test_cuerpos import _cond, _entrada, _op


def _con_informes() -> dict:
    pim = pim_comercio()
    pim["operaciones"] += [
        _op(5, "sales_summary", "sale", "consulta", [_entrada("status", "texto")],
            [_cond("El estado es valido.", "status <> ''")],
            [_cond("El total vendido.", "result.total_sold = sale.allInstances()->select(s | s.status = status)->collect(s | s.total)->sum()"),
             _cond("Cuantas ventas.", "result.sale_count = sale.allInstances()->select(s | s.status = status)->size()")],
            resultado=[{"nombre": "total_sold", "tipo_logico": "decimal", "descripcion": "Total vendido."},
                       {"nombre": "sale_count", "tipo_logico": "entero", "descripcion": "Numero de ventas."}]),
        _op(6, "list_restock", "product", "listado", [],
            [_cond("Hay productos.", "product.allInstances()->notEmpty()")],
            [_cond("Los que hay que reponer.", "result->forAll(p | p.needs_restock = true)")],
            salida_es_coleccion=True,
            resultado=[{"nombre": "product_name", "tipo_logico": "texto", "descripcion": "Nombre del producto."},
                       {"nombre": "stock", "tipo_logico": "entero", "descripcion": "Existencia."}]),
    ]
    return pim


def _cim(pim: dict) -> dict:
    historias = [{"identificador": o["origen_cim"], "actor": "owner", "otros_actores": [], "necesidad": "Necesidad de prueba",
                  "beneficio": "Beneficio de prueba", "criterios_aceptacion": ["Criterio"]} for o in pim["operaciones"]]
    return {"glosario": [{"identificador": e["identificador"]} for e in pim["entidades"]], "historias_usuario": historias,
            "actores": [{"identificador": "owner", "nombre": "Dueño"}],
            "reglas_negocio": [{"identificador": f"RN-{i:02d}"} for i in range(1, 10)]}


def _validar(pim: dict) -> PIMArtifact:
    return PIMArtifact.model_validate(pim, context={"cim": _cim(pim)})


# --------------------------------------------------------------------------
# Derivación de informes
# --------------------------------------------------------------------------


def test_un_informe_global_y_un_listado_con_campo_compuesto_salen_del_pim() -> None:
    pim = _con_informes()
    _validar(pim)
    psm, _ = pim_a_psm(pim)
    decisiones = {d.nombre: d for d in derivar_cuerpos(psm, pim).decisiones}
    assert decisiones["sales_summary"].origen == "ocl", decisiones["sales_summary"].motivo
    assert decisiones["list_restock"].origen == "ocl", decisiones["list_restock"].motivo


_CLIENTE = textwrap.dedent(
    """
    import json
    from fastapi.testclient import TestClient
    from app.core.database import Base, engine
    import app.models
    from app.main import app

    Base.metadata.create_all(engine)
    c = TestClient(app)
    agua = c.post("/products", json={"name": "Agua", "price": "0.50", "stock": 10, "low_stock_level": 5}).json()["id"]
    c.post("/sales", json={"lines": [{"product_id": agua, "quantity": 2}]})
    c.post("/sales", json={"lines": [{"product_id": agua, "quantity": 6}]})
    rutas = {r.name: r.path for r in app.routes if hasattr(r, "path")}
    resumen = c.get(rutas["sales_summary_endpoint"], params={"status": "registrada"})
    reponer = c.get(rutas["list_restock_endpoint"])
    print(json.dumps({"resumen": [resumen.status_code, resumen.json()], "reponer": [reponer.status_code, reponer.json()]}))
    """
)


def test_los_informes_derivados_responden_contra_la_base(tmp_path: Path) -> None:
    pim = _con_informes()
    psm, _ = pim_a_psm(pim)
    derivacion = derivar_cuerpos(psm, pim)
    archivos = ensamblar(
        render_esqueleto(psm, pim, None, None, derivacion.derivadas), derivacion.cuerpos, puntos_de_extension(psm, pim)
    )
    destino = escribir_en_disco(archivos, "por_capas", tmp_path)
    (destino / "cliente.py").write_text(_CLIENTE, encoding="utf-8")
    entorno = {**os.environ, "DATABASE_URL": f"sqlite:///{(destino / 'app.db').as_posix()}"}
    salida = subprocess.run([sys.executable, "cliente.py"], cwd=destino, env=entorno, capture_output=True, text=True, timeout=120)
    assert salida.returncode == 0, salida.stderr[-3000:]
    r = json.loads(salida.stdout.strip().splitlines()[-1])
    codigo, resumen = r["resumen"]
    assert codigo == 200, resumen
    # Dos ventas registradas: 2 x 0.50 y 6 x 0.50 (sin descuento).
    assert resumen["sale_count"] == 2 and float(resumen["total_sold"]) == pytest.approx(4.0)
    codigo, reponer = r["reponer"]
    assert codigo == 200 and reponer == [{"product_name": "Agua", "stock": 2}]


# --------------------------------------------------------------------------
# Contratos cumplibles
# --------------------------------------------------------------------------


def test_un_listado_debe_devolver_una_coleccion_y_solo_el() -> None:
    pim = _con_informes()
    pim["operaciones"][-1]["salida_es_coleccion"] = False
    with pytest.raises(ValidationError, match=r"list_restock\) es un listado con salida_es_coleccion false"):
        _validar(pim)
    pim = _con_informes()
    pim["operaciones"][-2]["salida_es_coleccion"] = True
    with pytest.raises(ValidationError, match=r"sales_summary\) devuelve varios elementos"):
        _validar(pim)


def test_toda_operacion_declara_su_naturaleza() -> None:
    pim = _con_informes()
    pim["operaciones"][0].pop("naturaleza")
    with pytest.raises(ValidationError, match=r"no declara 'naturaleza'"):
        _validar(pim)


def test_una_entrada_de_un_informe_que_no_filtra_nada_se_rechaza() -> None:
    pim = _con_informes()
    pim["operaciones"][-2]["entradas"].append(_entrada("report_month", "entero"))
    with pytest.raises(ValidationError, match=r"recibe \['report_month'\] pero ninguna condicion OCL las usa"):
        _validar(pim)


def test_un_campo_del_resultado_sin_definir_se_rechaza() -> None:
    pim = _con_informes()
    pim["operaciones"][-2]["resultado"].append({"nombre": "top_products", "tipo_logico": "texto", "descripcion": "Los mas vendidos."})
    with pytest.raises(ValidationError, match=r"devuelve \['top_products'\] sin decir como se obtienen"):
        _validar(pim)


def test_los_problemas_de_reglas_distintas_se_reportan_juntos() -> None:
    """M4: antes el modelo los veia por etapas y gastaba un intento en cada una."""
    pim = _con_informes()
    pim["operaciones"][-2]["entradas"].append(_entrada("report_month", "entero"))
    pim["operaciones"][-1]["precondiciones"].append(
        _cond("Un atributo que no existe.", "product.allInstances()->exists(p | p.color = 'rojo')")
    )
    with pytest.raises(ValidationError) as error:
        _validar(pim)
    mensaje = str(error.value)
    assert "Estas expresiones OCL no son validas" in mensaje
    assert "recibe ['report_month'] pero ninguna condicion OCL las usa" in mensaje


def test_la_marca_de_defecto_de_origen_queda_solo_si_es_lo_unico_que_falla() -> None:
    from schemas.layers.pim import MARCA_DEFECTO_ORIGEN

    pim = _con_informes()
    cim = _cim(pim)
    cim["historias_usuario"].append({**cim["historias_usuario"][0], "identificador": "HU-99"})
    with pytest.raises(ValidationError) as sola:
        PIMArtifact.model_validate(pim, context={"cim": cim})
    assert MARCA_DEFECTO_ORIGEN in str(sola.value)

    pim["operaciones"][-2]["entradas"].append(_entrada("report_month", "entero"))
    with pytest.raises(ValidationError) as con_otra:
        PIMArtifact.model_validate(pim, context={"cim": cim})
    assert "HU-99" in str(con_otra.value)
    assert MARCA_DEFECTO_ORIGEN not in str(con_otra.value)


def test_un_listado_con_otra_propietaria_dice_de_que_entidad_es() -> None:
    """M4: «listar productos por proveedor» con el proveedor como propietaria."""
    pim = _con_informes()
    pim["operaciones"][-1]["entidad_propietaria"] = "supplier"
    with pytest.raises(ValidationError, match=r"list_restock\) es un listado de 'product'.*pon entidad_propietaria 'product'"):
        _validar(pim)


def test_el_pim_v1_de_inventario_se_rechaza_con_un_mensaje_claro() -> None:
    raiz = Path(__file__).resolve().parents[1] / "benchmarks" / "referencias" / "inventario_proveedores" / "v1"
    pim = json.loads((raiz / "pim.json").read_text(encoding="utf-8"))
    cim = json.loads((raiz / "cim.json").read_text(encoding="utf-8"))
    with pytest.raises(ValidationError, match=r"OP-05 \(query_inventory\) no declara 'naturaleza'"):
        PIMArtifact.model_validate(copy.deepcopy(pim), context={"cim": cim})


def test_una_resta_a_un_atributo_con_minimo_exige_su_precondicion() -> None:
    pim = _con_informes()
    venta = next(o for o in pim["operaciones"] if o["nombre"] == "register_sale")
    venta["precondiciones"] = [c for c in venta["precondiciones"] if "stock" not in c["ocl"]]
    with pytest.raises(ValidationError, match=r"register_sale\) resta a 'stock', que RN-01 exige no negativo"):
        _validar(pim)


# --------------------------------------------------------------------------
# Carpeta del proyecto (C7)
# --------------------------------------------------------------------------


def test_el_proyecto_queda_en_su_carpeta_listo_para_docker_compose(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from config.settings import get_settings
    from services.proyectos import guardar_proyecto, nombre_de_carpeta, slug

    monkeypatch.setattr(get_settings(), "proyectos_dir", str(tmp_path))
    pim = _con_informes()
    psm, _ = pim_a_psm(pim)
    cim = {**_cim(pim), "dominio": "Facturación para tienda de abarrotes"}
    estado = {"run_id": "run-20261011-220353-65c14e", "cim": cim, "pim": pim, "psm": psm}
    archivos = [{"ruta": "app/main.py", "contenido": "print('hola')\n"}, {"ruta": "sql/schema.sql", "contenido": "-- esquema\n"}]

    assert slug("Facturación  para Tienda!") == "facturacion-para-tienda"
    assert nombre_de_carpeta(estado) == "facturacion-para-tienda-de-abarrotes-65c14e"
    carpeta = guardar_proyecto(estado, archivos)
    assert carpeta == (tmp_path / "facturacion-para-tienda-de-abarrotes-65c14e").resolve()
    compose = (carpeta / "docker-compose.yml").read_text(encoding="utf-8")
    assert "./sql/schema.sql:/docker-entrypoint-initdb.d/01_schema.sql:ro" in compose
    assert "${PUERTO_WEB:-8080}:80" in compose and "${PUERTO_API:-8000}:8000" in compose
    assert (carpeta / "Dockerfile").is_file() and (carpeta / "app" / "main.py").is_file()
    leeme = (carpeta / "LEEME.md").read_text(encoding="utf-8")
    assert "docker compose up --build" in leeme and "| `owner` | `owner` | Dueño |" in leeme
    # M4b: los modelos en XMI con sus metamodelos, y los diagramas UML.
    modelos = {p.name for p in (carpeta / "modelos").iterdir()}
    assert {"pim.ecore", "psm.ecore", "cim.ecore", "pim.xmi", "psm.xmi", "pim.mmd", "psm.mmd"} <= modelos


def test_sin_carpeta_de_proyectos_no_se_copia_nada(monkeypatch: pytest.MonkeyPatch) -> None:
    from config.settings import get_settings
    from services.proyectos import guardar_proyecto

    monkeypatch.setattr(get_settings(), "proyectos_dir", "")
    assert guardar_proyecto({"run_id": "r"}, [{"ruta": "a.py", "contenido": ""}]) is None


def _con_anulacion(precondicion: str | None) -> dict:
    """Ventas impresas y una anulacion: «impresa implica estado 'emitida'» (8 PIM reales, C7-M4)."""
    pim = _con_informes()
    venta = next(e for e in pim["entidades"] if e["identificador"] == "sale")
    venta["atributos"].append({"nombre": "printed", "tipo_logico": "booleano", "obligatorio": True,
                               "descripcion": "Si ya se imprimio.", "valores_admitidos": [], "valor_inicial": "false"})
    venta.setdefault("invariantes", []).append(
        {"origen_cim": "RN-09", "texto": "Una venta impresa no se modifica.", "ocl": "self.printed = true implies self.status = 'emitida'"}
    )
    pim["operaciones"].append(
        _op(7, "void_sale", "sale", "actualizacion", [_entrada("sale_id", "referencia")],
            [_cond("La venta existe.", "sale.allInstances()->exists(s | s = sale_id)")]
            + ([_cond("No esta impresa.", precondicion)] if precondicion else []),
            [_cond("La venta queda anulada.", "self.status = 'anulada'")])
    )
    return pim


def test_una_invariante_que_impide_una_operacion_del_pim_se_rechaza() -> None:
    with pytest.raises(ValidationError, match=r"RN-09 .* impide OP-07 \(void_sale\), que deja status = 'anulada'"):
        _validar(_con_anulacion(None))


@pytest.mark.parametrize("precondicion", ["self.printed = false", "self.printed <> true", "not self.printed"])
def test_si_la_operacion_exige_que_no_este_impresa_no_hay_contradiccion(precondicion: str) -> None:
    try:
        _validar(_con_anulacion(precondicion))
    except ValidationError as error:
        assert "contradicen operaciones" not in str(error)


def _con_costo_promedio(recalculado: bool) -> dict:
    """Un costo promedio que la consulta lee: lo recalcula la compra o nadie (M5b)."""
    from tests.test_cabecera_detalle import _STOCK, _atributo

    pim = pim_comercio()
    producto = next(e for e in pim["entidades"] if e["identificador"] == "product")
    producto["atributos"].append(_atributo("average_cost", "decimal", valor_inicial="0"))
    pim["operaciones"].append(
        _op(5, "get_average_cost", "product", "consulta", [_entrada("product_id", "referencia")],
            [_cond("El producto existe.", "product.allInstances()->exists(p | p = product_id)")],
            [_cond("El costo promedio del producto.", "result.average_cost = self.average_cost")],
            resultado=[{"nombre": "average_cost", "tipo_logico": "decimal", "descripcion": "Costo promedio."}])
    )
    if recalculado:
        compra = next(o for o in pim["operaciones"] if o["nombre"] == "register_purchase")
        lineas = "purchase_line.allInstances()->select(m | m.product = l.product)"
        compra["postcondiciones"].append(_cond(
            "El costo promedio se recalcula con la compra.",
            f"lines->forAll(l | {_STOCK}.average_cost = {lineas}->collect(m | m.line_total)->sum()"
            f" / {lineas}->collect(m | m.quantity)->sum())",
        ))
    return pim


def test_un_atributo_que_se_lee_y_nadie_escribe_se_rechaza() -> None:
    """M5b: `average_cost` con valor inicial 0 que ninguna compra recalculaba (complejo c1 y c3)."""
    with pytest.raises(ValidationError, match=r"'product\.average_cost' se lee en \['OP-05'\] pero ninguna operacion lo escribe"):
        _validar(_con_costo_promedio(recalculado=False))
    _validar(_con_costo_promedio(recalculado=True))


REGRESION_M5 = Path(__file__).resolve().parents[2] / "evaluacion" / "regresion" / "M5" / "complejo"


@pytest.mark.skipif(not REGRESION_M5.is_dir(), reason="sin las corridas de la regresion M5")
def test_la_regla_separa_el_costo_que_nadie_recalcula_del_que_si() -> None:
    def validar(corrida: str) -> None:
        carpeta = REGRESION_M5 / corrida
        pim = json.loads((carpeta / "pim.json").read_text(encoding="utf-8"))
        cim = json.loads((carpeta / "cim.json").read_text(encoding="utf-8"))
        PIMArtifact.model_validate(pim, context={"cim": cim})

    with pytest.raises(ValidationError, match=r"'product\.average_cost' se lee en \['OP-10', 'OP-11'\]"):
        validar("c3")
    validar("c2")


def test_una_consulta_con_una_precondicion_sin_ocl_se_rechaza() -> None:
    """M5b: «No requiere condiciones previas» en texto impedia derivar el cuerpo de la consulta."""
    pim = _con_informes()
    pim["operaciones"][-2]["precondiciones"].append(_cond("No requiere condiciones previas.", None))
    with pytest.raises(ValidationError, match=r"sales_summary\) tiene precondiciones sin OCL: \['No requiere condiciones previas.'\]"):
        _validar(pim)
    # Lo que pide el mensaje: el texto se queda y el OCL es 'true' (la lista no puede quedar vacia).
    pim["operaciones"][-2]["precondiciones"][-1]["ocl"] = "true"
    _validar(pim)
