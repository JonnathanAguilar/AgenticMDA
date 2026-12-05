"""Pruebas del repositorio de referencias congeladas."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services import referencias_repository as referencias
from tests.fixtures.artefactos import cim_valido, code_valido, pim_valido, psm_valido

CASO = "facturacion_tienda"
VERSION = "v1"


@pytest.fixture
def raiz(tmp_path: Path) -> Path:
    """Referencia completa y valida en un directorio temporal."""
    referencias.guardar_requisitos(CASO, VERSION, "Tengo una tienda.", raiz=tmp_path)
    for capa, artefacto in (
        ("CIM", cim_valido()),
        ("PIM", pim_valido()),
        ("PSM", psm_valido()),
        ("CODE", code_valido()),
    ):
        referencias.guardar_capa(CASO, VERSION, capa, artefacto, raiz=tmp_path)
    return tmp_path


# --------------------------------------------------------------------------
# Guardado
# --------------------------------------------------------------------------


def test_una_referencia_completa_queda_en_borrador(raiz: Path) -> None:
    detalle = referencias.leer(CASO, VERSION, raiz=raiz)

    assert detalle["estado"] == "borrador"
    assert all(detalle["validacion"][capa]["valida"] for capa in referencias.CAPAS)
    assert detalle["requisitos"] == "Tengo una tienda."


def test_el_guardado_conserva_las_anotaciones_que_el_esquema_no_declara(raiz: Path) -> None:
    """`_clave_objeto` es la clave lexica de la historia y Pydantic la descartaria."""
    cim = cim_valido()
    cim["historias_usuario"][0]["_clave_objeto"] = "invoice"

    referencias.guardar_capa(CASO, VERSION, "CIM", cim, raiz=raiz)

    guardado = referencias.leer_capa(CASO, VERSION, "CIM", raiz=raiz)
    assert guardado["historias_usuario"][0]["_clave_objeto"] == "invoice"


def test_una_capa_que_el_micro_qa_rechaza_no_se_guarda(raiz: Path) -> None:
    pim = copy.deepcopy(pim_valido())
    # Una entidad ajena al glosario del CIM: el rechazo llega por la referencia rota
    # que deja dentro del propio PIM, antes que por la trazabilidad con el CIM.
    pim["entidades"][0]["identificador"] = "invoices"

    with pytest.raises(referencias.CapaInvalida, match="inexistentes"):
        referencias.guardar_capa(CASO, VERSION, "PIM", pim, raiz=raiz)

    assert referencias.leer_capa(CASO, VERSION, "PIM", raiz=raiz) == pim_valido()


def test_una_capa_se_valida_contra_la_referencia_anterior_y_no_contra_si_misma(raiz: Path) -> None:
    """El PSM se valida con el PIM de referencia: esa es la entrada congelada."""
    psm = copy.deepcopy(psm_valido())
    psm["tablas"][0]["origen_pim"] = "supplier"

    with pytest.raises(referencias.CapaInvalida, match="supplier"):
        referencias.guardar_capa(CASO, VERSION, "PSM", psm, raiz=raiz)


def test_sin_la_capa_anterior_no_se_puede_guardar(tmp_path: Path) -> None:
    with pytest.raises(referencias.FaltaLaCapaAnterior, match="CIM"):
        referencias.guardar_capa(CASO, VERSION, "PIM", pim_valido(), raiz=tmp_path)


def test_una_capa_desconocida_se_rechaza(raiz: Path) -> None:
    with pytest.raises(ValueError, match="Capa desconocida"):
        referencias.guardar_capa(CASO, VERSION, "DOCKER", {}, raiz=raiz)


# --------------------------------------------------------------------------
# Estado y congelado
# --------------------------------------------------------------------------


def test_una_referencia_a_medias_esta_incompleta(tmp_path: Path) -> None:
    referencias.guardar_capa(CASO, VERSION, "CIM", cim_valido(), raiz=tmp_path)

    assert referencias.estado(CASO, VERSION, raiz=tmp_path) == "incompleta"
    assert referencias.listar(raiz=tmp_path) == [
        {"caso": CASO, "version": VERSION, "estado": "incompleta", "capas_validas": ["CIM"]}
    ]


def test_congelar_escribe_el_hash_de_cada_archivo(raiz: Path) -> None:
    manifiesto = referencias.congelar(
        CASO, VERSION, redactor="claude-haiku-4-5-20251001", corpus={"version": 1}, raiz=raiz
    )

    assert referencias.estado(CASO, VERSION, raiz=raiz) == "congelada"
    assert set(manifiesto["archivos"]) == {"requisitos.txt", "cim.json", "pim.json", "psm.json", "code.json"}
    assert manifiesto["redactor"] == "claude-haiku-4-5-20251001"
    assert all(len(h) == 64 for h in manifiesto["archivos"].values())


def test_editar_una_capa_congelada_devuelve_el_caso_a_borrador(raiz: Path) -> None:
    referencias.congelar(CASO, VERSION, raiz=raiz)
    cim = cim_valido()
    cim["historias_usuario"][1]["_clave_objeto"] = "invoice"

    referencias.guardar_capa(CASO, VERSION, "CIM", cim, raiz=raiz)

    assert referencias.estado(CASO, VERSION, raiz=raiz) == "borrador"


def test_no_se_congela_una_referencia_incompleta(tmp_path: Path) -> None:
    referencias.guardar_capa(CASO, VERSION, "CIM", cim_valido(), raiz=tmp_path)

    with pytest.raises(referencias.CapaInvalida, match="ausente"):
        referencias.congelar(CASO, VERSION, raiz=tmp_path)


def test_leer_una_referencia_inexistente(tmp_path: Path) -> None:
    with pytest.raises(referencias.ReferenciaInexistente):
        referencias.leer("no_existe", VERSION, raiz=tmp_path)


def test_el_arnes_carga_lo_que_el_repositorio_escribe(raiz: Path) -> None:
    """Las dos piezas comparten el formato: el arnes lee estos mismos archivos."""
    from benchmarks.arnes import cargar_referencias

    entradas = cargar_referencias(CASO, VERSION, raiz=raiz)

    assert entradas.cim == cim_valido()
    assert entradas.psm == psm_valido()
    assert entradas.requisitos == "Tengo una tienda."


# --------------------------------------------------------------------------
# Sinonimos
# --------------------------------------------------------------------------


def test_los_sinonimos_se_guardan_por_caso_y_suben_la_version(raiz: Path, tmp_path: Path) -> None:
    tabla = tmp_path / "sinonimos.json"
    tabla.write_text(json.dumps({"version": 3, "global": {}, "casos": {}}), encoding="utf-8")

    referencias.guardar_sinonimos(CASO, {"comprobante": "invoice"}, ruta=tabla, raiz=raiz)

    datos = json.loads(tabla.read_text(encoding="utf-8"))
    assert datos["casos"][CASO] == {"comprobante": "invoice"}
    assert datos["version"] == 4
    assert referencias.leer_sinonimos(CASO, ruta=tabla) == {"comprobante": "invoice"}


def test_la_referencia_publica_sus_canonicos_para_revisar_los_alias(raiz: Path) -> None:
    """La pantalla necesita la lista para descartar un alias antes de enviarlo."""
    detalle = referencias.leer(CASO, VERSION, raiz=raiz)

    canonicos = detalle["canonicos"]
    assert canonicos == sorted(canonicos)
    assert set(canonicos) == referencias._identificadores(CASO, raiz=raiz)
    assert "invoice" in canonicos


def test_un_alias_hacia_un_canonico_inexistente_se_rechaza(raiz: Path, tmp_path: Path) -> None:
    tabla = tmp_path / "sinonimos.json"

    with pytest.raises(ValueError, match="no existen"):
        referencias.guardar_sinonimos(CASO, {"factura": "fantasma"}, ruta=tabla, raiz=raiz)

    assert not tabla.exists()
