"""Pruebas del Micro-QA de la capa de codigo."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from agents.base import format_validation_errors
from schemas.layers.code import (
    CodeArtifact,
    CuerposDeOperaciones,
    contexto_code,
)
from tests.fixtures.artefactos import code_valido, cuerpos_validos, pim_valido, psm_valido


def _validar(
    code: dict[str, Any],
    psm: dict[str, Any] | None = None,
    pim: dict[str, Any] | None = None,
) -> CodeArtifact:
    contexto = contexto_code(
        psm if psm is not None else psm_valido(),
        pim if pim is not None else pim_valido(),
    )
    return CodeArtifact.model_validate(code, context=contexto)


def _mensaje(exc: pytest.ExceptionInfo[ValidationError]) -> str:
    return format_validation_errors(exc.value)


def _archivo(code: dict[str, Any], ruta: str) -> dict[str, Any]:
    return next(a for a in code["archivos"] if a["ruta"] == ruta)


# --------------------------------------------------------------------------
# Caso valido
# --------------------------------------------------------------------------


def test_el_artefacto_de_codigo_ensamblado_es_valido() -> None:
    artefacto = _validar(code_valido())

    assert artefacto.archivos
    assert artefacto.pila.value == "fastapi_postgresql"
    assert artefacto.estilo_arquitectonico.value == "por_capas"


def test_la_procedencia_de_cada_archivo_queda_registrada() -> None:
    """Permite medir que parte del codigo produjo la plantilla y que parte el modelo."""
    artefacto = _validar(code_valido())
    origenes = {a.ruta: a.origen.value for a in artefacto.archivos}

    assert origenes["app/models/invoice.py"] == "plantilla"
    assert origenes["app/services/register_sale.py"] == "mixto"


def test_sin_contexto_solo_se_valida_la_coherencia_interna() -> None:
    """El grafo siempre provee contexto; sin el, las reglas cruzadas son no-op."""
    assert CodeArtifact.model_validate(code_valido()) is not None


# --------------------------------------------------------------------------
# Analisis sintactico
# --------------------------------------------------------------------------


def test_un_archivo_que_no_compila_se_rechaza_citando_archivo_y_linea() -> None:
    """La comprobacion que ningun esquema de datos podria hacer."""
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "app/services/void_invoice.py")["contenido"] = (
        "def void_invoice(session: Session, invoice_number: str) -> dict:\n"
        "    if invoice_number ==\n"
        "        return {}\n"
    )

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    mensaje = _mensaje(exc)
    assert "app/services/void_invoice.py:2" in mensaje
    assert "no compilan" in mensaje


def test_un_future_dentro_del_cuerpo_se_rechaza_aunque_ast_lo_acepte() -> None:
    """ast.parse acepta `from __future__` en mitad del archivo; Python no arranca con el."""
    datos = copy.deepcopy(code_valido())
    archivo = _archivo(datos, "app/services/void_invoice.py")
    archivo["contenido"] = "import os\nfrom __future__ import annotations\n" + archivo["contenido"]

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    mensaje = _mensaje(exc)
    assert "app/services/void_invoice.py:2" in mensaje
    assert "__future__" in mensaje


def test_el_mensaje_del_rechazo_orienta_al_cuerpo_y_no_al_archivo_entero() -> None:
    """Porque el resto del archivo lo genero una plantilla y es correcto."""
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "app/services/register_sale.py")["contenido"] = "def x(:\n    pass\n"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    assert "plantilla" in _mensaje(exc)


def test_un_archivo_de_plantilla_que_no_compila_no_se_atribuye_al_modelo() -> None:
    """Hallazgo de una ejecucion real: la atribucion del fallo importa."""
    datos = copy.deepcopy(code_valido())
    archivo = _archivo(datos, "app/schemas/invoice.py")
    archivo["contenido"] = 'class X(BaseModel):\n    """sin cerrar\n'
    assert archivo["origen"] == "plantilla"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    mensaje = _mensaje(exc)
    assert "DEFECTO_DE_PLANTILLA" in mensaje
    assert "No los escribio el modelo" in mensaje


def test_un_archivo_que_no_es_python_no_se_analiza_sintacticamente() -> None:
    """El DDL no es codigo Python y no debe pasar por `ast`."""
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "sql/schema.sql")["contenido"] = "CREATE TABLE x (id SERIAL);"

    assert _validar(datos) is not None


# --------------------------------------------------------------------------
# Rutas de los archivos
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ruta",
    ["../fuera.py", "/etc/passwd", "app/../../fuera.py", "C:/temp/x.py"],
)
def test_una_ruta_que_escapa_del_proyecto_se_rechaza(ruta: str) -> None:
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "app/main.py")["ruta"] = ruta

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    assert "no son aceptables" in _mensaje(exc)


def test_una_extension_no_admitida_se_rechaza() -> None:
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "app/main.py")["ruta"] = "app/main.exe"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    assert "extension no admitida" in _mensaje(exc)


def test_dos_archivos_con_la_misma_ruta_se_rechazan() -> None:
    datos = copy.deepcopy(code_valido())
    datos["archivos"].append(copy.deepcopy(_archivo(datos, "app/main.py")))

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    assert "ruta duplicada" in _mensaje(exc)


# --------------------------------------------------------------------------
# Imports internos
# --------------------------------------------------------------------------


def test_un_import_a_un_modulo_inexistente_se_rechaza() -> None:
    """Un modulo fantasma compila y solo falla al ejecutarse."""
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "app/main.py")["contenido"] = (
        "from app.servicios_inventados import algo\n"
    )

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    mensaje = _mensaje(exc)
    assert "app.servicios_inventados" in mensaje
    assert "no resuelven" in mensaje


def test_los_imports_externos_no_se_comprueban() -> None:
    """El validador solo puede pronunciarse sobre el arbol que genero."""
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "app/services/void_invoice.py")["contenido"] = (
        "from collections import Counter\n"
        "from sqlalchemy.orm import Session\n"
        "def void_invoice(session: Session, invoice_number: str) -> dict:\n"
        "    return dict(Counter())\n"
    )

    assert _validar(datos) is not None


# --------------------------------------------------------------------------
# Contrato de salida: el diccionario devuelto lleva los campos de la ruta (R2-F1)
# --------------------------------------------------------------------------


def _void_invoice(cuerpo: str) -> dict[str, Any]:
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "app/services/void_invoice.py")["contenido"] = (
        "from sqlalchemy.orm import Session\n"
        "def void_invoice(session: Session, invoice_number: str) -> dict:\n" + cuerpo
    )
    return datos


def test_un_diccionario_devuelto_incompleto_se_rechaza() -> None:
    datos = _void_invoice('    return {"invoice_number": invoice_number}\n')
    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "OP-02" in str(exc.value) and "['status']" in str(exc.value)


def test_el_contrato_de_salida_se_comprueba_en_cada_return_y_en_las_listas() -> None:
    datos = _void_invoice(
        "    if not invoice_number:\n"
        '        return {"invoice_number": invoice_number, "status": "x"}\n'
        '    return [{"invoice_number": n} for n in [invoice_number]]\n'
    )
    with pytest.raises(ValidationError, match="linea 5"):
        _validar(datos)


def test_un_diccionario_agregado_a_la_lista_devuelta_tambien_se_juzga() -> None:
    """M4: un listado que arma su resultado con append respondio 500 por un campo faltante."""
    datos = _void_invoice(
        "    resultado = []\n"
        "    for _ in range(1):\n"
        '        resultado.append({"invoice_number": invoice_number})\n'
        "    return resultado\n"
    )
    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "devuelve un diccionario sin ['status']" in _mensaje(exc)


def test_lo_que_el_arbol_no_demuestra_no_se_juzga() -> None:
    """Desempaquetados, retornos no literales y funciones anidadas quedan fuera."""
    datos = _void_invoice(
        "    def auxiliar():\n"
        '        return {"otra": 1}\n'
        '    base = {"status": "anulada"}\n'
        '    if invoice_number == "x":\n'
        '        return {**base, "invoice_number": invoice_number}\n'
        "    return base\n"
    )
    assert _validar(datos) is not None


def test_una_salida_nulable_puede_faltar() -> None:
    """Una columna que admite NULL no es obligatoria en la salida."""
    psm = psm_valido()
    tabla = next(t for t in psm["tablas"] if t["origen_pim"] == "invoice")
    next(c for c in tabla["columnas"] if c["nombre"] == "status")["nulable"] = True
    datos = _void_invoice('    return {"invoice_number": invoice_number}\n')
    assert _validar(datos, psm=psm) is not None


# --------------------------------------------------------------------------
# Trazabilidad con el PSM: totalidad de tablas y rutas
# --------------------------------------------------------------------------


def test_una_tabla_sin_clase_de_modelo_se_rechaza() -> None:
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "app/models/product.py")["contenido"] = (
        '"""Modulo vaciado a proposito."""\n'
    )

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    mensaje = _mensaje(exc)
    assert "products" in mensaje
    assert "Product" in mensaje


def test_la_clase_esperada_se_deriva_de_la_entidad_y_no_de_la_tabla() -> None:
    """Consecuencia de la trazabilidad de la Fase 4 usada como garantia de generacion."""
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "app/models/invoice.py")["contenido"] = (
        "from app.core.database import Base\n"
        "class Invoices(Base):\n"
        "    __tablename__ = 'invoices'\n"
    )

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    assert "app/models/invoice.py:Invoice" in _mensaje(exc)


def test_una_ruta_del_psm_sin_funcion_que_la_exponga_se_rechaza() -> None:
    datos = copy.deepcopy(code_valido())
    contenido = _archivo(datos, "app/routers/invoice.py")["contenido"]
    _archivo(datos, "app/routers/invoice.py")["contenido"] = contenido.replace(
        '"/invoices/{invoice_number}",', '"/otra_ruta",'
    )

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    assert "DELETE /invoices/{invoice_number}" in _mensaje(exc)


def test_el_metodo_http_debe_coincidir_con_el_declarado_en_el_psm() -> None:
    """Exponer la ruta correcta con el verbo equivocado no es cumplir el PSM."""
    datos = copy.deepcopy(code_valido())
    contenido = _archivo(datos, "app/routers/invoice.py")["contenido"]
    _archivo(datos, "app/routers/invoice.py")["contenido"] = contenido.replace(
        "@router.post(", "@router.get("
    )

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    assert "POST /sales" in _mensaje(exc)


# --------------------------------------------------------------------------
# Trazabilidad con el PIM: totalidad de operaciones y fidelidad de la firma
# --------------------------------------------------------------------------


def test_un_modulo_de_servicio_ausente_se_rechaza() -> None:
    """Se detecta por dos vias independientes, y basta con que una dispare."""
    datos = copy.deepcopy(code_valido())
    datos["archivos"] = [
        a for a in datos["archivos"] if a["ruta"] != "app/services/void_invoice.py"
    ]

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    assert "void_invoice" in _mensaje(exc)


def test_una_operacion_sin_su_funcion_se_rechaza_aunque_el_modulo_exista() -> None:
    """Es el caso que produce un cuerpo ausente en la respuesta del modelo."""
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "app/services/void_invoice.py")["contenido"] = (
        "from sqlalchemy.orm import Session\n"
    )

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    mensaje = _mensaje(exc)
    assert "OP-02" in mensaje
    assert "void_invoice" in mensaje


def test_una_firma_alterada_se_rechaza_nombrando_lo_que_el_pim_exige() -> None:
    """La prueba central de la fase."""
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "app/services/void_invoice.py")["contenido"] = (
        "from sqlalchemy.orm import Session\n"
        "def void_invoice(session: Session) -> dict:\n"
        "    return {}\n"
    )

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    mensaje = _mensaje(exc)
    assert "['session']" in mensaje
    assert "['session', 'invoice_number']" in mensaje
    assert "No modifiques la firma" in mensaje


def test_el_orden_de_los_parametros_tambien_se_comprueba() -> None:
    """Invertirlos compila y produce una llamada incorrecta desde el router."""
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "app/services/void_invoice.py")["contenido"] = (
        "from sqlalchemy.orm import Session\n"
        "def void_invoice(invoice_number: str, session: Session) -> dict:\n"
        "    return {}\n"
    )

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    assert "OP-02" in _mensaje(exc)


def test_una_funcion_anidada_no_cuenta_como_implementacion() -> None:
    """Solo el nivel superior del modulo importa: el router importa de ahi."""
    datos = copy.deepcopy(code_valido())
    _archivo(datos, "app/services/void_invoice.py")["contenido"] = (
        "from sqlalchemy.orm import Session\n"
        "class Servicio:\n"
        "    def void_invoice(self, session: Session, invoice_number: str) -> dict:\n"
        "        return {}\n"
    )

    with pytest.raises(ValidationError) as exc:
        _validar(datos)

    assert "no declara la funcion" in _mensaje(exc)


# --------------------------------------------------------------------------
# Esquema de la salida del modelo
# --------------------------------------------------------------------------


def test_los_cuerpos_que_el_modelo_devuelve_son_validos() -> None:
    assert CuerposDeOperaciones.model_validate(cuerpos_validos()) is not None


@pytest.mark.parametrize("identificador", ["OP1", "op-01", "HU-01", "OPERACION-1"])
def test_un_origen_pim_mal_formado_se_rechaza(identificador: str) -> None:
    """El patron viaja en el JSON Schema, de modo que el proveedor lo respeta."""
    datos = copy.deepcopy(cuerpos_validos())
    datos["cuerpos"][0]["origen_pim"] = identificador

    with pytest.raises(ValidationError):
        CuerposDeOperaciones.model_validate(datos)


def test_una_respuesta_sin_cuerpos_se_rechaza() -> None:
    with pytest.raises(ValidationError):
        CuerposDeOperaciones.model_validate({"cuerpos": []})
