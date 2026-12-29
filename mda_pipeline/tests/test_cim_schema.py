"""Verificacion del Micro-QA de la capa CIM."""

from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from agents.base import format_validation_errors
from schemas.layers.cim import CIMArtifact

# El CIM de referencia es el mismo que usan las capas posteriores.
from tests.fixtures.artefactos import cim_valido

__all__ = ["cim_valido"]


# --------------------------------------------------------------------------
# Caso valido
# --------------------------------------------------------------------------


def test_artefacto_valido_se_acepta() -> None:
    artefacto = CIMArtifact.model_validate(cim_valido())
    assert artefacto.dominio.startswith("facturacion")
    assert len(artefacto.glosario) == 3
    assert len(artefacto.historias_usuario) == 3


def test_artefacto_valido_serializa_a_json_puro() -> None:
    """El estado del pipeline transporta dict, no objetos Pydantic."""
    volcado = CIMArtifact.model_validate(cim_valido()).model_dump(mode="json")
    assert isinstance(volcado, dict)
    # El enum debe salir como su valor, no como objeto, para ser persistible.
    assert volcado["reglas_negocio"][0]["tipo"] == "restriccion"


# --------------------------------------------------------------------------
# Validacion sintactica (expresable en JSON Schema)
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("seccion", "minimo"),
    [("glosario", 3), ("historias_usuario", 3), ("reglas_negocio", 2)],
)
def test_cardinalidad_minima_por_seccion(seccion: str, minimo: int) -> None:
    datos = cim_valido()
    datos[seccion] = datos[seccion][: minimo - 1]
    with pytest.raises(ValidationError) as exc:
        CIMArtifact.model_validate(datos)
    assert seccion in format_validation_errors(exc.value)


@pytest.mark.parametrize(
    "identificador",
    ["Factura", "invoiceLine", "invoice-line", "1invoice", "INVOICE", "factura_cliente_ñ"],
)
def test_identificador_no_canonico_se_rechaza(identificador: str) -> None:
    """Un identificador en espanol o camelCase contaminaria el DDL generado."""
    datos = cim_valido()
    datos["glosario"][0]["identificador"] = identificador
    with pytest.raises(ValidationError):
        CIMArtifact.model_validate(datos)


@pytest.mark.parametrize("identificador", ["HU-1", "HU01", "US-01", "hu-01"])
def test_formato_de_historia_se_rechaza(identificador: str) -> None:
    datos = cim_valido()
    datos["historias_usuario"][0]["identificador"] = identificador
    with pytest.raises(ValidationError):
        CIMArtifact.model_validate(datos)


def test_tipo_de_regla_fuera_del_enum_se_rechaza() -> None:
    datos = cim_valido()
    datos["reglas_negocio"][0]["tipo"] = "recomendacion"
    with pytest.raises(ValidationError):
        CIMArtifact.model_validate(datos)


# --------------------------------------------------------------------------
# Validacion semantica cruzada (no expresable en JSON Schema)
# --------------------------------------------------------------------------


def test_historia_que_referencia_actor_inexistente() -> None:
    datos = cim_valido()
    datos["historias_usuario"][0]["actor"] = "warehouse_keeper"
    with pytest.raises(ValidationError) as exc:
        CIMArtifact.model_validate(datos)

    mensaje = format_validation_errors(exc.value)
    # El mensaje debe nombrar la historia culpable, el actor inventado y los
    # actores disponibles: sin esos tres datos el modelo no puede repararlo.
    assert "HU-01" in mensaje
    assert "warehouse_keeper" in mensaje
    assert "store_clerk" in mensaje


def test_regla_que_cita_termino_ausente_del_glosario() -> None:
    datos = cim_valido()
    datos["reglas_negocio"][0]["terminos_glosario"] = ["invoice", "tax_rate"]
    with pytest.raises(ValidationError) as exc:
        CIMArtifact.model_validate(datos)

    mensaje = format_validation_errors(exc.value)
    assert "RN-01" in mensaje
    assert "tax_rate" in mensaje


def test_actor_declarado_sin_ninguna_historia() -> None:
    datos = cim_valido()
    datos["actores"].append(
        {
            "identificador": "accountant",
            "nombre": "Contador",
            "descripcion": "Revisa la contabilidad mensual del negocio.",
            "responsabilidades": ["Revisar facturas"],
        }
    )
    with pytest.raises(ValidationError) as exc:
        CIMArtifact.model_validate(datos)
    assert "accountant" in format_validation_errors(exc.value)


@pytest.mark.parametrize(
    "seccion", ["glosario", "actores", "historias_usuario", "reglas_negocio"]
)
def test_identificadores_duplicados_en_cada_seccion(seccion: str) -> None:
    datos = cim_valido()
    datos[seccion].append(copy.deepcopy(datos[seccion][0]))
    with pytest.raises(ValidationError) as exc:
        CIMArtifact.model_validate(datos)

    mensaje = format_validation_errors(exc.value)
    assert seccion in mensaje
    assert "duplicados" in mensaje


# --------------------------------------------------------------------------
# Formato de la retroalimentacion de reparacion
# --------------------------------------------------------------------------


def test_feedback_nombra_la_ruta_exacta_del_campo() -> None:
    """La ruta permite al modelo ubicar el elemento, no solo el tipo de error."""
    datos = cim_valido()
    datos["historias_usuario"][2]["criterios_aceptacion"] = []
    with pytest.raises(ValidationError) as exc:
        CIMArtifact.model_validate(datos)

    mensaje = format_validation_errors(exc.value)
    assert "historias_usuario.2.criterios_aceptacion" in mensaje


def test_feedback_acota_el_numero_de_errores_reportados() -> None:
    """Una lista de decenas de errores diluye la atencion del modelo."""
    datos = cim_valido()
    # Se invalidan muchos campos a la vez.
    for termino in datos["glosario"]:
        termino["identificador"] = "Invalido"
        termino["definicion"] = "corta"
        termino["termino"] = ""

    with pytest.raises(ValidationError) as exc:
        CIMArtifact.model_validate(datos)

    mensaje = format_validation_errors(exc.value, max_errors=3)
    lineas = mensaje.splitlines()
    assert len(lineas) == 4  # 3 errores + la linea de resumen
    assert "error(es) mas" in lineas[-1]


def test_el_glosario_rechaza_palabras_reservadas_de_python() -> None:
    """ADR-058: el PIM nombra sus entidades con el glosario y no admite 'return'."""
    cim = cim_valido()
    termino = {
        "termino": "Devolucion",
        "identificador": "return",
        "definicion": "Producto que el cliente regresa a la tienda despues de una venta.",
    }
    cim["glosario"].append(termino)
    with pytest.raises(ValidationError, match=r"palabras reservadas de Python.*\['return'\]"):
        CIMArtifact.model_validate(cim)
    termino["identificador"] = "sale_return"
    CIMArtifact.model_validate(cim)
