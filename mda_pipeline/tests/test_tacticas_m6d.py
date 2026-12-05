"""RNF -> tactica (M6d, ADR-048): los requisitos no funcionales del CIM llegan al PSM y al codigo."""

from __future__ import annotations

import copy
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from schemas.layers.psm import PSMArtifact
from schemas.layers.requisitos import CATALOGO_CATEGORIAS
from services.m2t_service import render_esqueleto
from services.transformaciones.pim_a_psm import extraer_marcas, pim_a_psm
from services.transformaciones.tacticas import (
    columnas_de_consulta,
    consultar_tacticas,
    umbral_en_segundos,
    verificar_tacticas,
)
from tests.test_cuerpos import _cond
from tests.test_reglas_m6a import pim_gimnasio


def _rnf(numero: int, categoria: str, enunciado: str = "El sistema debe cumplir esta cualidad.", criterio: str | None = None) -> dict[str, Any]:
    return {"identificador": f"RNF-{numero:02d}", "categoria": categoria, "enunciado": enunciado, "criterio_medible": criterio}


RNF_GIMNASIO = [
    _rnf(1, "eficiencia_de_desempeno", "El registro en la puerta debe ser rapido.", "menos de 2 segundos por entrada"),
    _rnf(2, "seguridad", "Los registros de entrada no se alteran."),
    _rnf(3, "fiabilidad", "No se pierden los clientes registrados."),
    _rnf(4, "proteccion", "El uso del sistema no pone en riesgo a nadie."),
]


def _psm(pim: dict[str, Any] | None = None, rnf: list[dict[str, Any]] | None = None, **extra: Any) -> dict[str, Any]:
    return pim_a_psm(pim or pim_gimnasio(), no_funcionales=RNF_GIMNASIO if rnf is None else rnf, **extra)[0]


def _por_clave(psm: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {f"{t['rnf']}:{t['tactica']}": t for t in psm["tacticas"]}


# --------------------------------------------------------------------------
# Derivacion
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("criterio", "esperado"),
    [
        ("menos de 2 segundos con 5 cajas", 2.0),
        ("en 1,5 s", 1.5),
        ("500 ms por consulta", 0.5),
        ("sin demoras notorias", None),
        (None, None),
    ],
)
def test_el_umbral_sale_de_la_cifra_del_criterio(criterio: str | None, esperado: float | None) -> None:
    assert umbral_en_segundos(criterio) == esperado


def test_cada_categoria_lleva_sus_tacticas() -> None:
    tacticas = _por_clave(_psm())
    assert {
        "RNF-01:indices_de_consulta", "RNF-01:tiempo_de_respuesta",
        "RNF-02:bitacora_de_auditoria",
        "RNF-03:transaccion_por_operacion", "RNF-03:validacion_de_entradas",
    } == set(tacticas)
    assert tacticas["RNF-01:tiempo_de_respuesta"]["umbral_segundos"] == 2.0
    assert tacticas["RNF-02:bitacora_de_auditoria"]["realizacion"] == "derivada"
    assert tacticas["RNF-03:transaccion_por_operacion"]["realizacion"] == "plataforma"


def test_sin_roles_no_se_cita_el_control_de_acceso() -> None:
    assert not any(t["tactica"] == "control_de_acceso" for t in _psm()["tacticas"])


def test_con_roles_se_cita_el_control_de_acceso() -> None:
    pim = pim_gimnasio()
    pim["acceso"] = {"roles": [{"identificador": "recepcionista", "nombre": "Recepcionista"}]}
    claves = set(_por_clave(pim_a_psm(pim, no_funcionales=RNF_GIMNASIO)[0]))
    assert {"RNF-02:control_de_acceso", "RNF-02:claves_cifradas"} <= claves


def test_un_rnf_sin_tactica_se_informa() -> None:
    sin = _psm()["rnf_sin_tactica"]
    assert [s["rnf"] for s in sin] == ["RNF-04"]
    assert "limitación" in sin[0]["motivo"]


def test_los_indices_van_a_las_claves_foraneas_y_a_las_columnas_buscadas() -> None:
    psm = _psm()
    indices = {i["nombre"]: i for t in psm["tablas"] for i in t.get("indices", [])}
    entradas = next(t for t in psm["tablas"] if t["origen_pim"] == "check_in")["nombre"]
    assert set(indices) == {f"ix_{entradas}_client_id", f"ix_{entradas}_check_in_datetime"}
    assert all(i["origen_rnf"] == "RNF-01" for i in indices.values())
    assert sorted(_por_clave(psm)["RNF-01:indices_de_consulta"]["elementos"]) == sorted(indices)


def test_sin_rnf_el_psm_no_cambia() -> None:
    psm = pim_a_psm(pim_gimnasio())[0]
    assert psm["tacticas"] == [] and psm["rnf_sin_tactica"] == []
    assert all(not t.get("indices") for t in psm["tablas"])


def test_no_se_indexa_lo_que_ya_tiene_indice_ni_la_comparacion_entre_columnas() -> None:
    pim = pim_gimnasio()
    pim["operaciones"][1]["precondiciones"] = [
        _cond("Hay un cliente con esa cedula.", "client.allInstances()->exists(c | c.identification_number = 'x')"),
        _cond("Alguno con telefono igual al nombre.", "client.allInstances()->exists(c | c.phone = c.full_name)"),
    ]
    assert "client" not in columnas_de_consulta(pim) or columnas_de_consulta(pim)["client"] == {"identification_number"}
    psm = _psm(pim)
    clientes = next(t for t in psm["tablas"] if t["origen_pim"] == "client")
    # identification_number ya es UNIQUE (identificador natural): PostgreSQL ya lo indexa.
    assert not clientes.get("indices")


def test_la_postcondicion_de_un_alta_no_es_una_busqueda() -> None:
    pim = pim_gimnasio()
    pim["operaciones"][0]["postcondiciones"] = [
        _cond("Queda registrado.", "client.allInstances()->exists(c | c.full_name = full_name)"),
    ]
    assert "full_name" not in columnas_de_consulta(pim).get("client", set())


# --------------------------------------------------------------------------
# Esquema del PSM
# --------------------------------------------------------------------------


def test_un_indice_sobre_una_columna_inexistente_se_rechaza() -> None:
    psm = _psm()
    tabla = next(t for t in psm["tablas"] if t.get("indices"))
    tabla["indices"][0]["columnas"] = ["no_existe"]
    with pytest.raises(ValidationError, match="indices sobre columnas que no existen"):
        PSMArtifact.model_validate(psm)


def test_un_indice_sin_la_tactica_de_su_rnf_se_rechaza() -> None:
    psm = _psm()
    psm["tacticas"] = [t for t in psm["tacticas"] if t["tactica"] != "indices_de_consulta"]
    with pytest.raises(ValidationError, match="Indices sin la tactica"):
        PSMArtifact.model_validate(psm)


# --------------------------------------------------------------------------
# Marcas: retirar una tactica derivada
# --------------------------------------------------------------------------


def _sin(psm: dict[str, Any], clave: str) -> dict[str, Any]:
    editado = copy.deepcopy(psm)
    editado["tacticas"] = [t for t in editado["tacticas"] if f"{t['rnf']}:{t['tactica']}" != clave]
    return editado


def test_retirar_la_bitacora_es_una_marca_que_sobrevive_a_la_derivacion() -> None:
    psm = _psm()
    marcas, error = extraer_marcas(psm, _sin(psm, "RNF-02:bitacora_de_auditoria"))
    assert error is None and marcas.tacticas_retiradas == ["RNF-02:bitacora_de_auditoria"]
    nuevo = _psm(marcas=marcas)
    assert "RNF-02:bitacora_de_auditoria" not in _por_clave(nuevo)
    # Sin otra tactica, el RNF queda declarado sin tactica: no desaparece.
    assert [s["rnf"] for s in nuevo["rnf_sin_tactica"]] == ["RNF-02", "RNF-04"]


def test_retirar_los_indices_quita_los_indices() -> None:
    psm = _psm()
    editado = _sin(psm, "RNF-01:indices_de_consulta")
    for tabla in editado["tablas"]:
        tabla["indices"] = []
    marcas, error = extraer_marcas(psm, editado)
    assert error is None
    assert all(not t.get("indices") for t in _psm(marcas=marcas)["tablas"])


def test_una_tactica_de_la_plataforma_no_se_retira() -> None:
    psm = _psm()
    marcas, error = extraer_marcas(psm, _sin(psm, "RNF-03:transaccion_por_operacion"))
    assert marcas is None and "plataforma" in error


def test_agregar_una_tactica_se_rechaza() -> None:
    psm = _psm()
    editado = copy.deepcopy(psm)
    editado["tacticas"].append({**editado["tacticas"][0], "rnf": "RNF-09"})
    marcas, error = extraer_marcas(psm, editado)
    assert marcas is None and "edita el RNF en el CIM" in error


def test_quitar_un_indice_sin_retirar_su_tactica_se_rechaza() -> None:
    psm = _psm()
    editado = copy.deepcopy(psm)
    next(t for t in editado["tablas"] if t.get("indices"))["indices"].pop()
    marcas, error = extraer_marcas(psm, editado)
    assert marcas is None and "retira la tactica" in error


# --------------------------------------------------------------------------
# Codigo generado
# --------------------------------------------------------------------------


def test_el_codigo_lleva_los_indices_y_la_bitacora() -> None:
    pim = pim_gimnasio()
    archivos = render_esqueleto(_psm(pim), pim)
    ddl = archivos["sql/schema.sql"]
    assert "CREATE TABLE IF NOT EXISTS app_bitacora" in ddl
    assert "CREATE INDEX IF NOT EXISTS ix_" in ddl and "Tactica de RNF-01" in ddl
    assert "instalar_bitacora(app)" in archivos["app/main.py"]
    compile(archivos["app/core/bitacora.py"], "bitacora.py", "exec")
    compile(archivos["app/main.py"], "main.py", "exec")


def test_sin_tacticas_el_codigo_no_cambia() -> None:
    pim = pim_gimnasio()
    archivos = render_esqueleto(pim_a_psm(pim)[0], pim)
    assert "app_bitacora" not in archivos["sql/schema.sql"] and "CREATE INDEX" not in archivos["sql/schema.sql"]
    assert "bitacora" not in archivos["app/main.py"] and "app/core/bitacora.py" not in archivos


def test_la_bitacora_tambien_va_en_el_estilo_hexagonal() -> None:
    pim = pim_gimnasio()
    archivos = render_esqueleto(_psm(pim, estilo="hexagonal"), pim)
    assert "instalar_bitacora(app)" in archivos["app/main.py"]
    assert "app/core/bitacora.py" in archivos


# --------------------------------------------------------------------------
# Verificacion en la Macro-QA
# --------------------------------------------------------------------------


def _sonda(metodo: str, segundos: float) -> SimpleNamespace:
    return SimpleNamespace(metodo=SimpleNamespace(value=metodo), segundos=segundos)


def test_la_macro_qa_comprueba_cada_tactica() -> None:
    psm = _psm()
    indices = set(_por_clave(psm)["RNF-01:indices_de_consulta"]["elementos"])
    archivos = [{"ruta": r, "contenido": ""} for r in ("app/main.py", "app/services/x.py", "app/schemas/x.py", "sql/schema.sql")]
    verificadas = {
        f"{v['rnf']}:{v['tactica']}": v
        for v in verificar_tacticas(
            psm, archivos, [_sonda("POST", 0.4), _sonda("GET", 2.5)], [], None,
            {"indices": indices, "bitacora": 3},
        )
    }
    assert verificadas["RNF-01:indices_de_consulta"]["cumple"] is True
    assert verificadas["RNF-01:tiempo_de_respuesta"]["cumple"] is False  # 2,5 s > 2 s
    assert "2.500 s" in verificadas["RNF-01:tiempo_de_respuesta"]["detalle"]
    assert verificadas["RNF-02:bitacora_de_auditoria"]["cumple"] is True
    assert verificadas["RNF-03:transaccion_por_operacion"]["cumple"] is True


def test_sin_la_app_en_marcha_lo_que_vive_en_la_base_no_se_puede_comprobar() -> None:
    psm = _psm()
    verificadas = {v["tactica"]: v for v in verificar_tacticas(psm, [], [], [], None, None)}
    assert verificadas["indices_de_consulta"]["cumple"] is None
    assert verificadas["bitacora_de_auditoria"]["cumple"] is None


def test_una_bitacora_vacia_tras_escribir_no_cumple() -> None:
    psm = _psm()
    verificadas = {v["tactica"]: v for v in verificar_tacticas(psm, [], [_sonda("POST", 0.1)], [], None, {"indices": set(), "bitacora": 0})}
    assert verificadas["bitacora_de_auditoria"]["cumple"] is False
    assert verificadas["indices_de_consulta"]["cumple"] is False


def test_la_consulta_a_la_base_lee_indices_y_filas() -> None:
    entorno = SimpleNamespace(
        ejecutar_sql=lambda sql: SimpleNamespace(exito=True, salida="ix:ix_a\nix:pk_b\nbitacora:7\n")
    )
    assert consultar_tacticas(entorno, _psm()) == {"indices": {"ix_a", "pk_b"}, "bitacora": 7}


# --------------------------------------------------------------------------
# Clasificacion (capa REQUISITOS)
# --------------------------------------------------------------------------


def test_el_catalogo_distingue_seguridad_de_proteccion() -> None:
    assert "safety" in CATALOGO_CATEGORIAS
    assert "NO son proteccion sino seguridad" in CATALOGO_CATEGORIAS
