"""Verificacion del Micro-QA de la capa PSM."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from agents.base import format_validation_errors
from schemas.layers.psm import (
    EstiloArquitectonico,
    PilaTecnologica,
    PSMArtifact,
    contexto_psm,
)
from tests.fixtures.artefactos import pim_valido, psm_valido


def _validar(psm: dict[str, Any], pim: dict[str, Any] | None = None) -> PSMArtifact:
    contexto = contexto_psm(pim if pim is not None else pim_valido())
    return PSMArtifact.model_validate(psm, context=contexto)


def _mensaje(exc: pytest.ExceptionInfo[ValidationError]) -> str:
    return format_validation_errors(exc.value)


# --------------------------------------------------------------------------
# Caso valido
# --------------------------------------------------------------------------


def test_artefacto_valido_se_acepta() -> None:
    artefacto = _validar(psm_valido())

    assert artefacto.pila is PilaTecnologica.FASTAPI_POSTGRESQL
    assert len(artefacto.tablas) == 3
    assert len(artefacto.rutas) == 3


def test_artefacto_valido_serializa_a_json_puro() -> None:
    volcado = _validar(psm_valido()).model_dump(mode="json")

    assert volcado["pila"] == "fastapi_postgresql"
    assert volcado["tablas"][0]["columnas"][0]["tipo_sql"] == "SERIAL"
    assert volcado["rutas"][0]["metodo"] == "POST"


def test_la_cadena_de_trazabilidad_es_completa() -> None:
    """La cadena historia -> operacion -> ruta debe ser recorrible."""
    pim = pim_valido()
    artefacto = _validar(psm_valido(), pim=pim)

    origen_por_operacion = {op["identificador"]: op["origen_cim"] for op in pim["operaciones"]}
    cadena = {
        origen_por_operacion[ruta.origen_pim]: f"{ruta.metodo.value} {ruta.ruta}"
        for ruta in artefacto.rutas
    }

    assert cadena == {
        "HU-01": "POST /sales",
        "HU-02": "DELETE /invoices/{invoice_number}",
        "HU-03": "GET /reports/daily",
    }


# --------------------------------------------------------------------------
# Pila cerrada
# --------------------------------------------------------------------------


@pytest.mark.parametrize("pila", ["django_mysql", "spring_boot", "fastapi", ""])
def test_pila_no_soportada_se_rechaza(pila: str) -> None:
    """Sin enum cerrado, el fallo aparecería en la Fase 5, al no haber plantilla."""
    datos = copy.deepcopy(psm_valido())
    datos["pila"] = pila

    with pytest.raises(ValidationError):
        _validar(datos)


def test_las_pilas_declaradas_se_aceptan_si_no_hay_objetivo_en_el_contexto() -> None:
    """Sin objetivo, el esquema solo comprueba que la pila este declarada."""
    for pila in PilaTecnologica:
        datos = copy.deepcopy(psm_valido())
        datos["pila"] = pila.value
        assert _validar(datos).pila is pila


# --------------------------------------------------------------------------
# Plataforma objetivo: la pila y el estilo son entradas, no los elige el modelo (ADR-011)
# --------------------------------------------------------------------------


def _validar_con_objetivo(
    psm: dict[str, Any],
    pila: PilaTecnologica = PilaTecnologica.FASTAPI_POSTGRESQL,
    estilo: EstiloArquitectonico = EstiloArquitectonico.POR_CAPAS,
) -> PSMArtifact:
    contexto = contexto_psm(pim_valido(), pila=pila, estilo=estilo)
    return PSMArtifact.model_validate(psm, context=contexto)


def test_el_psm_que_respeta_la_plataforma_objetivo_se_acepta() -> None:
    artefacto = _validar_con_objetivo(psm_valido())

    assert artefacto.pila is PilaTecnologica.FASTAPI_POSTGRESQL
    assert artefacto.estilo_arquitectonico is EstiloArquitectonico.POR_CAPAS


def test_una_pila_distinta_de_la_solicitada_se_rechaza() -> None:
    """Sin esta regla el fallo aparecería en la capa de codigo, sin plantillas."""
    datos = copy.deepcopy(psm_valido())
    datos["pila"] = PilaTecnologica.EXPRESS_POSTGRESQL.value

    with pytest.raises(ValidationError) as exc:
        _validar_con_objetivo(datos)

    mensaje = _mensaje(exc)
    assert "no es la solicitada" in mensaje
    assert "no se elige" in mensaje
    assert "fastapi_postgresql" in mensaje


def test_el_estilo_por_defecto_no_invalida_los_artefactos_anteriores() -> None:
    """El campo se anadio en la Fase 5 y los fixtures previos no lo declaran."""
    datos = copy.deepcopy(psm_valido())
    datos.pop("estilo_arquitectonico", None)

    assert _validar_con_objetivo(datos).estilo_arquitectonico is (
        EstiloArquitectonico.POR_CAPAS
    )


@pytest.mark.parametrize(
    "campo",
    ["invoice.number", "total amount", "items[]", "Total", "2fa_code", ""],
)
def test_un_campo_de_contrato_que_no_es_identificador_se_rechaza(campo: str) -> None:
    """`esquema_entrada` y `esquema_salida` quedaron sin patron en la Fase 4."""
    datos = copy.deepcopy(psm_valido())
    datos["rutas"][0]["esquema_salida"] = [campo]

    with pytest.raises(ValidationError):
        _validar(datos)


def test_los_campos_de_contrato_en_snake_case_se_aceptan() -> None:
    datos = copy.deepcopy(psm_valido())
    datos["rutas"][0]["esquema_salida"] = ["invoice_number", "total_amount", "id"]

    assert _validar(datos) is not None


def test_sin_objetivo_en_el_contexto_la_regla_es_no_op() -> None:
    """Simetria con las demas reglas cruzadas: permite validar el artefacto aislado."""
    datos = copy.deepcopy(psm_valido())
    datos["pila"] = PilaTecnologica.EXPRESS_POSTGRESQL.value

    assert _validar(datos).pila is PilaTecnologica.EXPRESS_POSTGRESQL


# --------------------------------------------------------------------------
# Coherencia interna del esquema fisico
# --------------------------------------------------------------------------


def test_tabla_sin_clave_primaria_se_rechaza() -> None:
    datos = copy.deepcopy(psm_valido())
    for columna in datos["tablas"][0]["columnas"]:
        columna["clave_primaria"] = False

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    mensaje = _mensaje(exc)
    assert "invoices" in mensaje
    assert "clave_primaria" in mensaje


def test_clave_foranea_hacia_tabla_inexistente() -> None:
    datos = copy.deepcopy(psm_valido())
    datos["tablas"][0]["claves_foraneas"][0]["tabla_referenciada"] = "suppliers"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    mensaje = _mensaje(exc)
    assert "suppliers" in mensaje
    assert "inexistente" in mensaje


def test_clave_foranea_hacia_columna_inexistente() -> None:
    """Es la comprobacion que el DDL en texto libre haria imposible."""
    datos = copy.deepcopy(psm_valido())
    datos["tablas"][0]["claves_foraneas"][0]["columna_referenciada"] = "customer_code"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "customers.customer_code" in _mensaje(exc)


def test_clave_foranea_sobre_columna_local_inexistente() -> None:
    datos = copy.deepcopy(psm_valido())
    datos["tablas"][0]["claves_foraneas"][0]["columna"] = "client_id"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "client_id" in _mensaje(exc)


def test_columnas_duplicadas_en_una_tabla() -> None:
    datos = copy.deepcopy(psm_valido())
    datos["tablas"][1]["columnas"].append(
        copy.deepcopy(datos["tablas"][1]["columnas"][0])
    )

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "products" in _mensaje(exc)


def test_tablas_con_nombre_duplicado() -> None:
    datos = copy.deepcopy(psm_valido())
    datos["tablas"][2]["nombre"] = "invoices"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "invoices" in _mensaje(exc)


def test_rutas_duplicadas() -> None:
    datos = copy.deepcopy(psm_valido())
    datos["rutas"][2]["metodo"] = "POST"
    datos["rutas"][2]["ruta"] = "/sales"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "POST /sales" in _mensaje(exc)


def test_varchar_sin_longitud_se_rechaza() -> None:
    datos = copy.deepcopy(psm_valido())
    datos["tablas"][0]["columnas"][1]["longitud"] = None

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "longitud" in _mensaje(exc)


def test_numeric_sin_precision_se_rechaza() -> None:
    """El dinero exige precision explicita; sin ella el DDL seria ambiguo."""
    datos = copy.deepcopy(psm_valido())
    datos["tablas"][0]["columnas"][3]["precision"] = None

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "precision" in _mensaje(exc)


@pytest.mark.parametrize("ruta", ["invoices", "/Invoices", "/invoices?id=1", "/facturas "])
def test_ruta_mal_formada_se_rechaza(ruta: str) -> None:
    datos = copy.deepcopy(psm_valido())
    datos["rutas"][0]["ruta"] = ruta

    with pytest.raises(ValidationError):
        _validar(datos)


@pytest.mark.parametrize("codigo", [199, 301, 400, 500])
def test_codigo_de_exito_fuera_de_rango(codigo: int) -> None:
    datos = copy.deepcopy(psm_valido())
    datos["rutas"][0]["codigo_exito"] = codigo

    with pytest.raises(ValidationError):
        _validar(datos)


# --------------------------------------------------------------------------
# Trazabilidad hacia atras con el PIM
# --------------------------------------------------------------------------


def test_tabla_sin_entidad_de_origen() -> None:
    datos = copy.deepcopy(psm_valido())
    datos["tablas"][2]["origen_pim"] = "supplier"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    mensaje = _mensaje(exc)
    assert "supplier" in mensaje
    assert "customer" in mensaje  # las entidades disponibles


def test_ruta_sin_operacion_de_origen() -> None:
    datos = copy.deepcopy(psm_valido())
    datos["rutas"][0]["origen_pim"] = "OP-99"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "OP-99" in _mensaje(exc)


# --------------------------------------------------------------------------
# Totalidad simetrica
# --------------------------------------------------------------------------


def test_entidad_del_pim_sin_tabla_se_rechaza() -> None:
    datos = copy.deepcopy(psm_valido())
    # 'customers' pasa a materializar 'product', dejando 'customer' sin tabla.
    datos["tablas"][2]["origen_pim"] = "product"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    mensaje = _mensaje(exc)
    assert "customer" in mensaje
    assert "materialice" in mensaje


def test_operacion_del_pim_sin_ruta_se_rechaza() -> None:
    datos = copy.deepcopy(psm_valido())
    datos["rutas"][2]["origen_pim"] = "OP-01"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "OP-03" in _mensaje(exc)


def test_varias_tablas_por_entidad_es_valido() -> None:
    """La totalidad exige al menos una tabla, no exactamente una."""
    datos = copy.deepcopy(psm_valido())
    datos["tablas"].append(
        {
            "nombre": "invoice_lines",
            "origen_pim": "invoice",
            "columnas": [
                {
                    "nombre": "id",
                    "tipo_sql": "SERIAL",
                    "longitud": None,
                    "precision": None,
                    "nulable": False,
                    "clave_primaria": True,
                    "valor_por_defecto": None,
                    "descripcion": "Identificador interno de la linea.",
                },
                {
                    "nombre": "invoice_id",
                    "tipo_sql": "INTEGER",
                    "longitud": None,
                    "precision": None,
                    "nulable": False,
                    "clave_primaria": False,
                    "valor_por_defecto": None,
                    "descripcion": "Factura a la que pertenece la linea.",
                },
            ],
            "claves_foraneas": [
                {
                    "columna": "invoice_id",
                    "tabla_referenciada": "invoices",
                    "columna_referenciada": "id",
                    "al_borrar": "CASCADE",
                }
            ],
            "restricciones": [],
        }
    )

    assert len(_validar(datos).tablas) == 4


def test_sin_contexto_solo_se_valida_la_coherencia_interna() -> None:
    datos = copy.deepcopy(psm_valido())
    datos["tablas"][2]["origen_pim"] = "supplier"

    # Sin contexto pasa: el origen no se puede comprobar.
    PSMArtifact.model_validate(datos)

    with pytest.raises(ValidationError):
        _validar(datos)


# --------------------------------------------------------------------------
# Trazabilidad de las reglas de negocio
# --------------------------------------------------------------------------


def test_restriccion_puede_citar_la_regla_de_negocio_que_materializa() -> None:
    """Es el hilo que conecta una politica del negocio con el SQL que la aplica."""
    artefacto = _validar(psm_valido())

    origenes = {
        restriccion.origen_cim
        for tabla in artefacto.tablas
        for restriccion in tabla.restricciones
    }
    assert {"RN-01", "RN-02"} <= origenes


def test_restriccion_tecnica_puede_no_tener_origen() -> None:
    """No toda restriccion proviene de una regla de negocio."""
    datos = copy.deepcopy(psm_valido())
    datos["tablas"][2]["restricciones"].append(
        {
            "nombre": "uq_tax_id",
            "tipo": "unica",
            "expresion": "tax_id",
            "origen_cim": None,
        }
    )

    artefacto = _validar(datos)
    assert artefacto.tablas[2].restricciones[0].origen_cim is None


@pytest.mark.parametrize("origen", ["RN-1", "HU-01", "rn-01"])
def test_origen_cim_de_restriccion_mal_formado(origen: str) -> None:
    datos = copy.deepcopy(psm_valido())
    datos["tablas"][0]["restricciones"][0]["origen_cim"] = origen

    with pytest.raises(ValidationError):
        _validar(datos)
