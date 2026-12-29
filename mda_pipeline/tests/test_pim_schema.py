"""Verificacion del Micro-QA de la capa PIM."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from agents.base import format_validation_errors
from schemas.layers.pim import (
    MARCA_DEFECTO_ORIGEN,
    PIMArtifact,
    contexto_pim,
)
from tests.fixtures.artefactos import cim_valido, pim_valido


def _validar(pim: dict[str, Any], cim: dict[str, Any] | None = None) -> PIMArtifact:
    """Valida un PIM con el CIM de referencia como contexto, salvo indicacion."""
    contexto = contexto_pim(cim if cim is not None else cim_valido())
    return PIMArtifact.model_validate(pim, context=contexto)


def _mensaje(exc: pytest.ExceptionInfo[ValidationError]) -> str:
    return format_validation_errors(exc.value)


# --------------------------------------------------------------------------
# Caso valido
# --------------------------------------------------------------------------


def test_artefacto_valido_se_acepta() -> None:
    artefacto = _validar(pim_valido())

    assert len(artefacto.entidades) == 3
    assert len(artefacto.operaciones) == 3
    # Las tres historias del CIM estan cubiertas.
    assert {op.origen_cim for op in artefacto.operaciones} == {"HU-01", "HU-02", "HU-03"}


def test_artefacto_valido_serializa_a_json_puro() -> None:
    volcado = _validar(pim_valido()).model_dump(mode="json")

    assert volcado["entidades"][0]["atributos"][0]["tipo_logico"] == "texto"
    assert volcado["relaciones"][0]["cardinalidad"] == "uno_a_uno"


def test_sin_contexto_solo_se_valida_la_coherencia_interna() -> None:
    """Permite validar un PIM aislado; el grafo siempre provee el contexto."""
    datos = copy.deepcopy(pim_valido())
    datos["entidades"][0]["identificador"] = "warehouse"
    for relacion in datos["relaciones"]:
        if relacion["origen"] == "invoice":
            relacion["origen"] = "warehouse"
    for operacion in datos["operaciones"]:
        operacion["entidad_propietaria"] = "warehouse"

    # Sin contexto: la coherencia interna se cumple.
    PIMArtifact.model_validate(datos)

    # Con contexto: 'warehouse' no esta en el glosario del CIM.
    with pytest.raises(ValidationError):
        _validar(datos)


# --------------------------------------------------------------------------
# Validacion sintactica
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("seccion", "minimo"), [("entidades", 2), ("relaciones", 1), ("operaciones", 3)]
)
def test_cardinalidad_minima_por_seccion(seccion: str, minimo: int) -> None:
    datos = copy.deepcopy(pim_valido())
    datos[seccion] = datos[seccion][: minimo - 1]

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert seccion in _mensaje(exc)


@pytest.mark.parametrize("identificador", ["R-01", "rel-01", "REL01", "REL-0001"])
def test_formato_de_relacion_se_rechaza(identificador: str) -> None:
    datos = copy.deepcopy(pim_valido())
    datos["relaciones"][0]["identificador"] = identificador

    with pytest.raises(ValidationError):
        _validar(datos)


@pytest.mark.parametrize("identificador", ["REL-1", "REL-01", "REL-012"])
def test_relaciones_de_uno_a_tres_digitos_se_aceptan(identificador: str) -> None:
    """El relleno con ceros no aporta nada que las referencias necesiten."""
    datos = copy.deepcopy(pim_valido())
    datos["relaciones"][0]["identificador"] = identificador

    assert _validar(datos).relaciones[0].identificador == identificador


@pytest.mark.parametrize("origen", ["HU-1", "hu-01", "OP-01", "HU-001"])
def test_formato_de_origen_cim_se_rechaza(origen: str) -> None:
    """El campo debe apuntar a una historia, con el formato exacto del CIM."""
    datos = copy.deepcopy(pim_valido())
    datos["operaciones"][0]["origen_cim"] = origen

    with pytest.raises(ValidationError):
        _validar(datos)


@pytest.mark.parametrize(
    "cardinalidad", ["uno_a_uno", "uno_a_muchos", "muchos_a_uno", "muchos_a_muchos"]
)
def test_las_cuatro_cardinalidades_se_aceptan(cardinalidad: str) -> None:
    """La relacion es dirigida, asi que `muchos_a_uno` no es redundante."""
    datos = copy.deepcopy(pim_valido())
    datos["relaciones"][0]["cardinalidad"] = cardinalidad

    assert _validar(datos).relaciones[0].cardinalidad.value == cardinalidad


def test_tipo_logico_de_plataforma_se_rechaza() -> None:
    """El PIM es independiente de plataforma: no admite tipos SQL."""
    datos = copy.deepcopy(pim_valido())
    datos["entidades"][0]["atributos"][0]["tipo_logico"] = "VARCHAR"

    with pytest.raises(ValidationError):
        _validar(datos)


# --------------------------------------------------------------------------
# Coherencia interna
# --------------------------------------------------------------------------


@pytest.mark.parametrize("seccion", ["entidades", "relaciones", "operaciones"])
def test_identificadores_duplicados(seccion: str) -> None:
    datos = copy.deepcopy(pim_valido())
    datos[seccion].append(copy.deepcopy(datos[seccion][0]))

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    mensaje = _mensaje(exc)
    assert seccion in mensaje
    assert "duplicados" in mensaje


def test_relacion_que_apunta_a_entidad_inexistente() -> None:
    datos = copy.deepcopy(pim_valido())
    datos["relaciones"][0]["destino"] = "supplier"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    mensaje = _mensaje(exc)
    assert "REL-01.destino" in mensaje
    assert "supplier" in mensaje


def test_operacion_cuya_entidad_propietaria_no_existe() -> None:
    datos = copy.deepcopy(pim_valido())
    datos["operaciones"][0]["entidad_propietaria"] = "supplier"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "OP-01.entidad_propietaria" in _mensaje(exc)


def test_entidad_aislada_se_rechaza() -> None:
    """Una entidad sin relacion ni operacion generaria una tabla que nada usa."""
    datos = copy.deepcopy(pim_valido())
    cim = copy.deepcopy(cim_valido())
    # Se anade al glosario para que la entidad sea trazable, y asi el unico
    # motivo de rechazo sea el aislamiento.
    cim["glosario"].append(
        {
            "termino": "Proveedor",
            "identificador": "supplier",
            "definicion": "Empresa que abastece de productos a la tienda.",
            "sinonimos": [],
        }
    )
    datos["entidades"].append(
        {
            "identificador": "supplier",
            "descripcion": "Empresa que abastece de productos a la tienda.",
            "atributos": [
                {
                    "nombre": "company_name",
                    "tipo_logico": "texto",
                    "obligatorio": True,
                    "descripcion": "Razon social del proveedor.",
                    "valores_admitidos": [],
                }
            ],
            "identificador_natural": [],
        }
    )

    with pytest.raises(ValidationError) as exc:
        _validar(datos, cim=cim)
    assert "supplier" in _mensaje(exc)


def test_atributos_duplicados_en_una_entidad() -> None:
    datos = copy.deepcopy(pim_valido())
    datos["entidades"][0]["atributos"].append(
        copy.deepcopy(datos["entidades"][0]["atributos"][0])
    )

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "invoice_number" in _mensaje(exc)


def test_identificador_natural_que_cita_atributo_inexistente() -> None:
    datos = copy.deepcopy(pim_valido())
    datos["entidades"][0]["identificador_natural"] = ["serial_code"]

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "serial_code" in _mensaje(exc)


def test_enumeracion_sin_valores_admitidos() -> None:
    datos = copy.deepcopy(pim_valido())
    datos["entidades"][0]["atributos"][3]["valores_admitidos"] = []

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "enumeracion" in _mensaje(exc)


# --------------------------------------------------------------------------
# Trazabilidad hacia atras con el CIM
# --------------------------------------------------------------------------


def test_entidad_ajena_al_glosario_se_rechaza() -> None:
    """Detecta la entidad inventada: la incoherencia entre capas por excelencia."""
    datos = copy.deepcopy(pim_valido())
    datos["entidades"][2]["identificador"] = "supplier"
    datos["relaciones"][0]["destino"] = "supplier"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    mensaje = _mensaje(exc)
    assert "supplier" in mensaje
    # El mensaje debe ofrecer las alternativas validas para que el modelo repare.
    assert "invoice" in mensaje


def test_entidad_renombrada_o_pluralizada_se_rechaza() -> None:
    """El nombre canonico del glosario no se redefine."""
    datos = copy.deepcopy(pim_valido())
    datos["entidades"][1]["identificador"] = "products"
    datos["relaciones"][1]["destino"] = "products"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert "products" in _mensaje(exc)


def test_operacion_con_origen_cim_inexistente() -> None:
    datos = copy.deepcopy(pim_valido())
    datos["operaciones"][0]["origen_cim"] = "HU-99"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    mensaje = _mensaje(exc)
    assert "OP-01" in mensaje
    assert "HU-99" in mensaje


# --------------------------------------------------------------------------
# Totalidad: ninguna historia del negocio puede perderse
# --------------------------------------------------------------------------


def test_historia_del_cim_sin_operacion_se_rechaza() -> None:
    datos = copy.deepcopy(pim_valido())
    # Se elimina la operacion que formalizaba HU-03 y se sustituye por otra que
    # duplica el origen de HU-01, manteniendo la cardinalidad minima.
    datos["operaciones"][2]["origen_cim"] = "HU-01"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    mensaje = _mensaje(exc)
    assert "HU-03" in mensaje


def test_la_historia_huerfana_se_marca_como_defecto_de_origen() -> None:
    """La marca permite al grafo distinguir este fallo de una falta de convergencia."""
    datos = copy.deepcopy(pim_valido())
    datos["operaciones"][2]["origen_cim"] = "HU-01"

    with pytest.raises(ValidationError) as exc:
        _validar(datos)
    assert MARCA_DEFECTO_ORIGEN in _mensaje(exc)


def test_varias_operaciones_por_historia_es_valido() -> None:
    """La totalidad exige al menos una operacion, no exactamente una."""
    datos = copy.deepcopy(pim_valido())
    datos["operaciones"].append(
        {
            "identificador": "OP-04",
            "nombre": "register_sale_line",
            "origen_cim": "HU-01",
            "entidad_propietaria": "product",
            "descripcion": "Registra el detalle de un producto dentro de una venta.",
            "entradas": [],
            "salida": "La linea de detalle registrada",
            "naturaleza": "accion",
            "precondiciones": ["El producto existe"],
            "postcondiciones": ["La linea queda asociada a la factura"],
        }
    )

    artefacto = _validar(datos)
    assert len(artefacto.operaciones) == 4


def test_un_termino_del_glosario_puede_no_ser_entidad() -> None:
    """La trazabilidad es hacia atras, no bidireccional."""
    cim = copy.deepcopy(cim_valido())
    cim["glosario"].append(
        {
            "termino": "Impuesto al valor agregado",
            "identificador": "vat",
            "definicion": "Tributo del 15% aplicado sobre el monto de la venta.",
            "sinonimos": ["IVA"],
        }
    )

    # El PIM no modela 'vat' como entidad y debe seguir siendo valido.
    artefacto = _validar(pim_valido(), cim=cim)
    assert "vat" not in {entidad.identificador for entidad in artefacto.entidades}


# --------------------------------------------------------------------------
# 'id' es la clave interna (run-20261102-163206-c01105)
# --------------------------------------------------------------------------


def test_un_codigo_de_texto_llamado_id_se_rechaza() -> None:
    """Con 'id' de texto la respuesta del alta devolvia el codigo y los clientes no podian usarlo."""
    pim = pim_valido()
    pim["entidades"][0]["atributos"].append(
        {**pim["entidades"][0]["atributos"][0], "nombre": "id", "tipo_logico": "texto"}
    )
    with pytest.raises(ValidationError) as exc:
        _validar(pim)
    assert "'id' es el identificador interno" in _mensaje(exc)
    assert "atributo 'invoice.id'" in _mensaje(exc)


def test_una_entrada_id_de_texto_se_rechaza_y_una_referencia_no() -> None:
    pim = pim_valido()
    entrada = {**pim["operaciones"][1]["entradas"][0], "nombre": "id", "tipo_logico": "texto"}
    pim["operaciones"][1]["entradas"].append(entrada)
    with pytest.raises(ValidationError) as exc:
        _validar(pim)
    assert "entrada 'id' de OP-02" in _mensaje(exc)
    pim["operaciones"][1]["entradas"][-1]["tipo_logico"] = "referencia"
    try:
        _validar(pim)
    except ValidationError as error:
        assert "'id' es el identificador interno" not in format_validation_errors(error)
