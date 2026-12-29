"""Pruebas de los cuatro huecos del contrato cerrados en la Fase 8a (ADR-016)."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from agents.base import format_validation_errors
from schemas.layers.pim import PIMArtifact, contexto_pim
from schemas.layers.psm import PSMArtifact, contexto_psm
from services.m2t_filtros import anotacion_parametro, defecto_sql, importes_python
from services.m2t_service import ErrorDePlantillas, resolver_tipo_campo
from tests.fixtures.artefactos import cim_valido, pim_valido, psm_valido


def _psm(psm: dict[str, Any], pim: dict[str, Any] | None = None) -> PSMArtifact:
    return PSMArtifact.model_validate(psm, context=contexto_psm(pim or pim_valido()))


def _pim(pim: dict[str, Any]) -> PIMArtifact:
    return PIMArtifact.model_validate(pim, context=contexto_pim(cim_valido()))


def _rechazo_psm(psm: dict[str, Any], pim: dict[str, Any] | None = None) -> str:
    with pytest.raises(ValidationError) as exc:
        _psm(psm, pim)
    return format_validation_errors(exc.value)


def _rechazo_pim(pim: dict[str, Any]) -> str:
    with pytest.raises(ValidationError) as exc:
        _pim(pim)
    return format_validation_errors(exc.value)


def _columna(psm: dict[str, Any], tabla: str, columna: str) -> dict[str, Any]:
    t = next(t for t in psm["tablas"] if t["nombre"] == tabla)
    return next(c for c in t["columnas"] if c["nombre"] == columna)


# --------------------------------------------------------------------------
# 1. Valor por defecto estructurado
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("tabla", "columna", "tipo", "valor"),
    [
        ("products", "stock_quantity", "INTEGER", "cero"),
        ("products", "stock_quantity", "INTEGER", "1.5"),
        ("invoices", "total_amount", "NUMERIC", "abc"),
        ("invoices", "status", "BOOLEAN", "si"),
    ],
)
def test_un_literal_que_no_es_del_tipo_de_la_columna_se_rechaza(
    tabla: str, columna: str, tipo: str, valor: str
) -> None:
    psm = copy.deepcopy(psm_valido())
    col = _columna(psm, tabla, columna)
    col["tipo_sql"] = tipo
    col["longitud"] = None if tipo != "VARCHAR" else col["longitud"]
    col["valor_por_defecto"] = {"clase": "literal", "valor": valor}

    assert "no es un valor valido de tipo" in _rechazo_psm(psm)


def test_el_caso_de_la_fase_7_un_nombre_de_columna_como_funcion_se_rechaza() -> None:
    """`DEFAULT owner`: texto libre donde iba un dato. Ya no puede escribirse como SQL."""
    psm = copy.deepcopy(psm_valido())
    _columna(psm, "invoices", "status")["valor_por_defecto"] = {
        "clase": "funcion",
        "valor": "owner",
    }

    mensaje = _rechazo_psm(psm)
    assert "no esta admitida" in mensaje
    assert "gen_random_uuid()" in mensaje


def test_una_funcion_de_otro_tipo_se_rechaza() -> None:
    psm = copy.deepcopy(psm_valido())
    _columna(psm, "invoices", "status")["valor_por_defecto"] = {
        "clase": "funcion",
        "valor": "CURRENT_TIMESTAMP",
    }

    assert "produce un valor TIMESTAMP" in _rechazo_psm(psm)


def test_serial_con_valor_por_defecto_se_rechaza() -> None:
    psm = copy.deepcopy(psm_valido())
    _columna(psm, "invoices", "id")["valor_por_defecto"] = {"clase": "literal", "valor": "1"}

    assert "SERIAL ya se autoincrementa" in _rechazo_psm(psm)


def test_un_literal_mas_largo_que_su_varchar_se_rechaza() -> None:
    psm = copy.deepcopy(psm_valido())
    _columna(psm, "invoices", "status")["valor_por_defecto"] = {
        "clase": "literal",
        "valor": "un estado demasiado largo",
    }

    assert "excede su longitud" in _rechazo_psm(psm)


@pytest.mark.parametrize(
    ("columna", "esperado"),
    [
        ({"tipo_sql": "VARCHAR", "valor_por_defecto": {"clase": "literal", "valor": "emitida"}}, "'emitida'"),
        ({"tipo_sql": "TEXT", "valor_por_defecto": {"clase": "literal", "valor": "d'Ávila"}}, "'d''Ávila'"),
        ({"tipo_sql": "INTEGER", "valor_por_defecto": {"clase": "literal", "valor": "0"}}, "0"),
        ({"tipo_sql": "NUMERIC", "valor_por_defecto": {"clase": "literal", "valor": "19.99"}}, "19.99"),
        ({"tipo_sql": "BOOLEAN", "valor_por_defecto": {"clase": "literal", "valor": "true"}}, "TRUE"),
        ({"tipo_sql": "DATE", "valor_por_defecto": {"clase": "literal", "valor": "2024-01-31"}}, "'2024-01-31'"),
        ({"tipo_sql": "TIMESTAMP", "valor_por_defecto": {"clase": "funcion", "valor": "CURRENT_TIMESTAMP"}}, "CURRENT_TIMESTAMP"),
    ],
)
def test_la_plantilla_decide_la_sintaxis_del_valor_por_defecto(
    columna: dict[str, Any], esperado: str
) -> None:
    """El modelo entrega un dato; el filtro lo cita y escapa segun el tipo."""
    assert defecto_sql(columna) == esperado


def test_el_ddl_y_el_orm_citan_el_literal() -> None:
    from services.m2t_service import render_esqueleto

    archivos = render_esqueleto(psm_valido(), pim_valido())

    assert "status VARCHAR(10) NOT NULL DEFAULT 'emitida'," in archivos["sql/schema.sql"]
    assert "stock_quantity INTEGER NOT NULL DEFAULT 0," in archivos["sql/schema.sql"]
    assert 'server_default=text("\'emitida\'")' in archivos["app/models/invoice.py"].replace(
        "\\u0027", "'"
    )
    assert "    text,\n" in archivos["app/models/invoice.py"]
    # Sin valores por defecto no se importa `text`.
    assert "text," not in archivos["app/models/customer.py"]


# --------------------------------------------------------------------------
# 2. Clave primaria generable
# --------------------------------------------------------------------------


@pytest.mark.parametrize("tipo", ["INTEGER", "BIGINT"])
def test_clave_primaria_entera_sin_serial_se_rechaza(tipo: str) -> None:
    """El caso de la Fase 6: `products.id BIGINT NOT NULL` y NotNullViolation al insertar."""
    psm = copy.deepcopy(psm_valido())
    _columna(psm, "products", "id")["tipo_sql"] = tipo

    mensaje = _rechazo_psm(psm)
    assert "products.id" in mensaje
    assert "SERIAL" in mensaje


def test_clave_primaria_uuid_sin_generador_se_rechaza() -> None:
    psm = copy.deepcopy(psm_valido())
    _columna(psm, "products", "id")["tipo_sql"] = "UUID"

    assert "gen_random_uuid()" in _rechazo_psm(psm)


def test_clave_primaria_uuid_con_generador_se_acepta() -> None:
    psm = copy.deepcopy(psm_valido())
    columna = _columna(psm, "products", "id")
    columna["tipo_sql"] = "UUID"
    columna["valor_por_defecto"] = {"clase": "funcion", "valor": "gen_random_uuid()"}

    _psm(psm)


def test_clave_primaria_de_texto_se_acepta() -> None:
    """Un identificador natural lo aporta el cliente: no hace falta generarlo."""
    psm = copy.deepcopy(psm_valido())
    tabla = next(t for t in psm["tablas"] if t["nombre"] == "customers")
    _columna(psm, "customers", "id")["clave_primaria"] = False
    _columna(psm, "customers", "tax_id")["clave_primaria"] = True
    tabla["columnas"] = [c for c in tabla["columnas"] if c["nombre"] != "id"]
    for otra in psm["tablas"]:
        for fk in otra["claves_foraneas"]:
            if fk["tabla_referenciada"] == "customers":
                fk["columna_referenciada"] = "tax_id"

    _psm(psm)


def test_clave_primaria_compuesta_o_que_es_clave_foranea_se_acepta() -> None:
    """En una tabla de union la clave la aportan las filas referenciadas."""
    psm = copy.deepcopy(psm_valido())
    psm["tablas"].append(
        {
            "nombre": "invoice_products",
            "origen_pim": "invoice",
            "columnas": [
                {"nombre": "invoice_id", "tipo_sql": "INTEGER", "nulable": False,
                 "clave_primaria": True, "descripcion": "Factura de la linea."},
                {"nombre": "product_id", "tipo_sql": "INTEGER", "nulable": False,
                 "clave_primaria": True, "descripcion": "Producto de la linea."},
            ],
            "claves_foraneas": [
                {"columna": "invoice_id", "tabla_referenciada": "invoices",
                 "columna_referenciada": "id", "al_borrar": "CASCADE"},
            ],
        }
    )

    _psm(psm)


# --------------------------------------------------------------------------
# 3. Procedencia de los campos de las rutas
# --------------------------------------------------------------------------


def test_un_campo_de_salida_sin_procedencia_se_rechaza() -> None:
    """El caso de la Fase 6: `invoice_count` tipado como texto y respuesta con 500."""
    psm = copy.deepcopy(psm_valido())
    psm["rutas"][2]["campos_derivados"] = []

    mensaje = _rechazo_psm(psm)
    assert "invoice_count" in mensaje
    assert "campos_derivados" in mensaje


def test_un_campo_de_entrada_que_no_es_entrada_de_la_operacion_se_rechaza() -> None:
    """Antes se aceptaba y el router lo descartaba sin pasarlo al servicio."""
    psm = copy.deepcopy(psm_valido())
    psm["rutas"][1]["esquema_entrada"].append("reason")

    mensaje = _rechazo_psm(psm)
    assert "'reason' no es una entrada de OP-02" in mensaje


def test_una_operacion_sin_entradas_es_un_defecto_de_origen_y_no_de_esta_capa() -> None:
    """El PSM no puede anadir entradas al PIM: el pipeline es unidireccional."""
    from schemas.layers.pim import MARCA_DEFECTO_ORIGEN

    pim = copy.deepcopy(pim_valido())
    pim["operaciones"][1]["entradas"] = []

    mensaje = _rechazo_psm(psm_valido(), pim)

    assert MARCA_DEFECTO_ORIGEN in mensaje
    assert "OP-02" in mensaje


def test_un_campo_sin_procedencia_con_la_operacion_bien_declarada_no_es_defecto_de_origen() -> None:
    from schemas.layers.pim import MARCA_DEFECTO_ORIGEN

    psm = copy.deepcopy(psm_valido())
    psm["rutas"][1]["esquema_entrada"].append("reason")

    assert MARCA_DEFECTO_ORIGEN not in _rechazo_psm(psm)


def test_un_campo_derivado_no_puede_ser_una_lista() -> None:
    psm = copy.deepcopy(psm_valido())
    psm["rutas"][2]["campos_derivados"][0]["tipo_logico"] = "lista"

    assert "no puede ser de tipo 'lista'" in _rechazo_psm(psm)


def test_el_campo_derivado_da_su_tipo_al_esquema_generado() -> None:
    ruta = psm_valido()["rutas"][2]
    operacion = pim_valido()["operaciones"][2]

    assert resolver_tipo_campo("invoice_count", operacion, None, ruta) == "int"


def test_una_entidad_con_dos_tablas_resuelve_los_campos_de_ambas() -> None:
    """El validador del PSM mira todas las tablas de la entidad; el motor, tambien."""
    from services.m2t_service import render_esqueleto

    psm = copy.deepcopy(psm_valido())
    detalle = {
        "nombre": "invoice_lines",
        "origen_pim": "invoice",
        "columnas": [
            {"nombre": "id", "tipo_sql": "SERIAL", "nulable": False, "clave_primaria": True,
             "descripcion": "Identificador de la linea."},
            {"nombre": "quantity", "tipo_sql": "INTEGER", "nulable": False,
             "clave_primaria": False, "descripcion": "Unidades vendidas."},
        ],
        "claves_foraneas": [],
        "restricciones": [],
    }
    psm["tablas"].append(detalle)
    psm["rutas"][0]["esquema_salida"].append("quantity")

    _psm(psm)  # el Micro-QA lo acepta...
    archivos = render_esqueleto(psm, pim_valido())  # ...y el motor lo genera

    assert "quantity: int" in archivos["app/schemas/invoice.py"]


def test_ya_no_hay_tipo_por_defecto_para_un_campo_sin_procedencia() -> None:
    operacion = pim_valido()["operaciones"][2]

    with pytest.raises(ErrorDePlantillas, match="no es entrada, ni columna"):
        resolver_tipo_campo("inventado", operacion, None, {"campos_derivados": []})


# --------------------------------------------------------------------------
# 4. Tipo coleccion en el PIM
# --------------------------------------------------------------------------


def _entrada_lineas(pim: dict[str, Any]) -> dict[str, Any]:
    return pim["operaciones"][0]["entradas"][0]


def test_una_lista_sin_tipo_de_elemento_se_rechaza() -> None:
    pim = copy.deepcopy(pim_valido())
    _entrada_lineas(pim)["tipo_elemento"] = None

    assert "no declara 'tipo_elemento'" in _rechazo_pim(pim)


def test_un_tipo_de_elemento_sin_lista_se_rechaza() -> None:
    pim = copy.deepcopy(pim_valido())
    pim["operaciones"][1]["entradas"][0]["tipo_elemento"] = "texto"

    assert "sin ser de tipo 'lista'" in _rechazo_pim(pim)


def test_una_lista_de_una_entidad_inexistente_se_rechaza() -> None:
    pim = copy.deepcopy(pim_valido())
    _entrada_lineas(pim)["tipo_elemento"] = "sale_line"

    assert "sale_line" in _rechazo_pim(pim)


def test_un_atributo_de_entidad_no_puede_ser_una_lista() -> None:
    """Una coleccion persistente es una relacion, no un atributo."""
    pim = copy.deepcopy(pim_valido())
    pim["entidades"][1]["atributos"][0].update(tipo_logico="lista")

    assert "uno_a_muchos" in _rechazo_pim(pim)


@pytest.mark.parametrize(
    ("parametro", "anotacion"),
    [
        ({"tipo_logico": "lista", "tipo_elemento": "product"}, "list[dict]"),
        ({"tipo_logico": "lista", "tipo_elemento": "entero"}, "list[int]"),
        ({"tipo_logico": "lista", "tipo_elemento": "decimal"}, "list[Decimal]"),
        ({"tipo_logico": "referencia"}, "int"),
    ],
)
def test_la_firma_tipa_las_listas(parametro: dict[str, Any], anotacion: str) -> None:
    assert anotacion_parametro(parametro) == anotacion


def test_una_lista_de_decimales_importa_decimal() -> None:
    assert importes_python(["list[Decimal]"]) == ["from decimal import Decimal"]


def test_la_firma_de_la_operacion_recibe_la_lista() -> None:
    from services.m2t_filtros import firma_operacion

    firma = firma_operacion(pim_valido()["operaciones"][0])

    assert firma == (
        "def register_sale(session: Session, product_lines: list[dict], "
        "customer_id: int | None = None) -> dict:"
    )


def test_unos_cuerpos_malformados_son_un_rechazo_reparable_y_no_una_excepcion() -> None:
    """El ensamblaje no debe recibir un candidato sin validar."""
    from langchain_core.messages import AIMessage

    from agents.code_agent import generar_candidato

    class MotorQueDevuelveTextos:
        def with_structured_output(self, esquema, include_raw: bool = False, **kwargs):
            return self

        def invoke(self, mensajes, *args, **kwargs):
            return {
                "raw": AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "CuerposDeOperaciones",
                            "args": {"cuerpos": ["def register_sale(): ..."]},
                            "id": "1",
                        }
                    ],
                ),
                "parsed": None,
                "parsing_error": None,
            }

    from services.vista_psm import psm_con_contratos

    # Solo el PSM (M1): el de prueba es anterior y se completa con los contratos del PIM.
    resultado, candidato = generar_candidato(
        psm_con_contratos(psm_valido(), pim_valido()), llm=MotorQueDevuelveTextos()
    )

    assert candidato is None
    assert "CuerpoOperacion" in (resultado.parsing_error or "")


# --------------------------------------------------------------------------
# 5. Colecciones en la salida (Fase 8b)
# --------------------------------------------------------------------------


def test_una_operacion_de_coleccion_genera_una_ruta_que_devuelve_lista() -> None:
    """Sin esto no se puede expresar un listado: se detecto redactando las referencias."""
    from services.m2t_filtros import firma_operacion
    from services.m2t_service import render_esqueleto

    pim = copy.deepcopy(pim_valido())
    pim["operaciones"][2]["salida_es_coleccion"] = True

    firma = firma_operacion(pim["operaciones"][2])
    archivos = render_esqueleto(psm_valido(), pim)
    router = archivos["app/routers/invoice.py"]

    assert firma.endswith("-> list[dict]:")
    assert "response_model=list[SummarizeDailySalesSalida]," in router
    assert "return [SummarizeDailySalesSalida(**elemento) for elemento in resultado]" in router
    # Las rutas de un solo elemento no cambian.
    assert "return RegisterSaleSalida(**resultado)" in router


def test_la_sonda_captura_del_primer_elemento_de_una_coleccion() -> None:
    from agents.qa_agent import capturar

    capturados: dict[str, Any] = {}
    capturar(
        [{"invoice_number": "F-000001"}, {"invoice_number": "F-000002"}], capturados, "invoice"
    )
    capturar([], capturados, "invoice")

    # Desde R2-F1 las capturas se guardan por entidad.
    assert capturados == {"invoice": {"invoice_number": "F-000001"}}


def test_la_firma_pone_los_parametros_obligatorios_antes_que_los_opcionales() -> None:
    """Python no admite un parametro sin defecto tras uno con defecto."""
    import ast

    from services.m2t_filtros import firma_operacion, nombres_parametros

    operacion = {
        "nombre": "crear_cita",
        "entradas": [
            {"nombre": "nota", "tipo_logico": "texto", "obligatorio": False},
            {"nombre": "paciente", "tipo_logico": "texto", "obligatorio": True},
        ],
    }

    firma = firma_operacion(operacion)

    assert firma == "def crear_cita(session: Session, paciente: str, nota: str | None = None) -> dict:"
    ast.parse(f"{firma}\n    pass")
    # El Micro-QA compara contra el mismo orden.
    assert nombres_parametros(operacion) == ["session", "paciente", "nota"]
