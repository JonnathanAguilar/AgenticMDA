"""Pruebas del corpus versionado (ADR-015)."""

from __future__ import annotations

import uuid

import pytest

from services import corpus_repository as corpus
from services import state_repository
from tests.dobles import corpus_en_memoria
from tests.fixtures import cargar_caso, nombres_casos


@pytest.fixture
def colecciones(monkeypatch: pytest.MonkeyPatch):
    return corpus_en_memoria(monkeypatch)


# --------------------------------------------------------------------------
# Utilidades puras
# --------------------------------------------------------------------------


def test_el_hash_ignora_saltos_de_linea_de_windows_y_blancos_extremos() -> None:
    assert corpus.calcular_hash("a\r\nb\n") == corpus.calcular_hash("  a\nb")
    assert corpus.calcular_hash("a\nb") != corpus.calcular_hash("a b")


@pytest.mark.parametrize("nombre", ["ab", "Con_Mayusculas", "con-guion", "con espacio", "x" * 65])
def test_nombres_invalidos(nombre: str) -> None:
    with pytest.raises(ValueError):
        corpus.validar_nombre(nombre)


def test_la_semilla_trae_los_tres_casos_de_la_fase_2() -> None:
    semilla = corpus.leer_semilla()
    assert [c.nombre for c in semilla] == nombres_casos()
    assert all(c.titulo and c.requisitos for c in semilla)


# --------------------------------------------------------------------------
# Siembra
# --------------------------------------------------------------------------


def test_la_siembra_carga_la_version_1_con_el_texto_de_la_semilla(colecciones) -> None:
    casos = corpus.listar()
    assert [c["nombre"] for c in casos] == nombres_casos()
    for nombre in nombres_casos():
        caso = corpus.obtener(nombre)
        assert caso["version"] == caso["version_vigente"] == 1
        assert caso["requisitos"] == cargar_caso(nombre)
        assert caso["hash"] == corpus.calcular_hash(cargar_caso(nombre))


def test_la_siembra_es_idempotente_y_no_pisa_ediciones(colecciones) -> None:
    corpus.guardar_version("facturacion_tienda", "texto editado", version_base=1)

    assert corpus.sembrar() == ([], [])
    assert corpus.obtener("facturacion_tienda")["requisitos"] == "texto editado"
    assert len(colecciones["versiones"].documentos) == len(nombres_casos()) + 1


def test_la_siembra_repone_solo_lo_que_falta(colecciones) -> None:
    corpus.eliminar("simple_tienda_barrio")
    # El guion de siembra es la unica via para reponerlo; la API no siembra sola.
    assert corpus.sembrar() == (["simple_tienda_barrio"], [])


def test_actualizar_dos_veces_seguidas_no_crea_versiones(colecciones) -> None:
    # Se comparan los textos normalizados, no los bytes: el archivo en disco con o
    # sin CRLF y el texto de Atlas son la misma entrada.
    assert corpus.sembrar(actualizar=True) == ([], [])
    assert corpus.sembrar(actualizar=True) == ([], [])
    assert len(colecciones["versiones"].documentos) == len(nombres_casos())


def test_actualizar_guarda_una_version_nueva_si_el_texto_cambio(colecciones) -> None:
    corpus.guardar_version("facturacion_tienda", "texto viejo", version_base=1)

    assert corpus.sembrar() == ([], [])  # sin --actualizar no pisa
    assert corpus.sembrar(actualizar=True) == ([], ["facturacion_tienda"])
    assert corpus.sembrar(actualizar=True) == ([], [])

    caso = corpus.obtener("facturacion_tienda")
    assert caso["version"] == 3
    assert caso["requisitos"] == cargar_caso("facturacion_tienda")
    assert corpus.obtener("facturacion_tienda", version=2)["requisitos"] == "texto viejo"


# --------------------------------------------------------------------------
# Versiones
# --------------------------------------------------------------------------


def test_guardar_crea_la_version_siguiente_sin_tocar_la_anterior(colecciones) -> None:
    original = corpus.obtener("facturacion_tienda")

    nuevo = corpus.guardar_version("facturacion_tienda", "texto v2", version_base=1, nota="prueba")

    assert nuevo["version"] == nuevo["version_vigente"] == 2
    assert nuevo["nota"] == "prueba"
    anterior = corpus.obtener("facturacion_tienda", version=1)
    assert anterior["requisitos"] == original["requisitos"]
    assert anterior["version_vigente"] == 2
    assert [v["version"] for v in corpus.versiones("facturacion_tienda")] == [2, 1]
    assert "requisitos" not in corpus.versiones("facturacion_tienda")[0]


def test_el_mismo_texto_no_crea_version_pero_si_edita_el_titulo(colecciones) -> None:
    texto = corpus.obtener("facturacion_tienda")["requisitos"]

    caso = corpus.guardar_version(
        "facturacion_tienda", texto + "\r\n", version_base=1, titulo="Otro titulo"
    )

    assert caso["version"] == 1
    assert caso["titulo"] == "Otro titulo"
    assert len(corpus.versiones("facturacion_tienda")) == 1


def test_guardar_sobre_una_base_vieja_es_un_conflicto(colecciones) -> None:
    corpus.guardar_version("facturacion_tienda", "primera pestana", version_base=1)

    with pytest.raises(corpus.ConflictoDeVersion) as exc:
        corpus.guardar_version("facturacion_tienda", "segunda pestana", version_base=1)

    assert exc.value.vigente == 2
    assert corpus.obtener("facturacion_tienda")["requisitos"] == "primera pestana"


def test_la_carrera_entre_lectura_y_escritura_la_resuelve_el_indice_unico(
    colecciones, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otro proceso inserta la v2 despues de que este leyo la v1 como vigente."""
    leer_original = corpus._ultima_version
    lecturas = iter([leer_original("facturacion_tienda")])

    def lectura_obsoleta(nombre: str):
        return next(lecturas, None) or leer_original(nombre)

    colecciones["versiones"].insert_one(
        {"caso": "facturacion_tienda", "version": 2, "requisitos": "otro", "hash": "x"}
    )
    monkeypatch.setattr(corpus, "_ultima_version", lectura_obsoleta)

    with pytest.raises(corpus.ConflictoDeVersion):
        corpus.guardar_version("facturacion_tienda", "este proceso", version_base=1)


def test_version_inexistente_y_caso_inexistente(colecciones) -> None:
    with pytest.raises(corpus.CasoInexistente):
        corpus.obtener("facturacion_tienda", version=9)
    with pytest.raises(corpus.CasoInexistente):
        corpus.obtener("no_existe")
    with pytest.raises(corpus.CasoInexistente):
        corpus.guardar_version("no_existe", "texto", version_base=1)


def test_requisitos_vacios_se_rechazan(colecciones) -> None:
    with pytest.raises(ValueError):
        corpus.guardar_version("facturacion_tienda", "  \n ", version_base=1)
    with pytest.raises(ValueError):
        corpus.crear("caso_vacio", "Vacio", "   ")


# --------------------------------------------------------------------------
# Alta y baja
# --------------------------------------------------------------------------


def test_crear_y_eliminar_un_caso(colecciones) -> None:
    caso = corpus.crear("gimnasio", "Gimnasio de barrio", "Tengo un gimnasio...", "Socios")

    assert caso["version"] == 1
    assert "gimnasio" in [c["nombre"] for c in corpus.listar()]
    with pytest.raises(corpus.CasoDuplicado):
        corpus.crear("gimnasio", "Otro", "texto")

    corpus.eliminar("gimnasio")

    assert "gimnasio" not in [c["nombre"] for c in corpus.listar()]
    assert not [v for v in colecciones["versiones"].documentos if v["caso"] == "gimnasio"]
    with pytest.raises(corpus.CasoInexistente):
        corpus.eliminar("gimnasio")


def test_crear_limpia_versiones_huerfanas_de_un_borrado_interrumpido(colecciones) -> None:
    colecciones["versiones"].insert_one(
        {"caso": "huerfano", "version": 1, "requisitos": "viejo", "hash": "x"}
    )

    caso = corpus.crear("huerfano", "Nuevo", "texto nuevo")

    assert caso["requisitos"] == "texto nuevo"
    assert len(corpus.versiones("huerfano")) == 1


# --------------------------------------------------------------------------
# Atlas real
# --------------------------------------------------------------------------

requiere_mongo = pytest.mark.skipif(
    not state_repository.ping(),
    reason="Sin conexion a MongoDB Atlas: revisa .env y Network Access.",
)


@requiere_mongo
def test_versiones_contra_atlas_real(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mismas reglas, con los indices unicos reales de Mongo, en colecciones temporales."""
    sufijo = uuid.uuid4().hex[:8]
    base = state_repository.get_database()
    casos, versiones = base[f"prueba_casos_{sufijo}"], base[f"prueba_versiones_{sufijo}"]
    monkeypatch.setattr(corpus, "_casos", lambda: casos)
    monkeypatch.setattr(corpus, "_versiones", lambda: versiones)
    try:
        corpus.ensure_indexes()
        assert corpus.sembrar() == (nombres_casos(), [])
        assert corpus.sembrar(actualizar=True) == ([], [])

        corpus.guardar_version("facturacion_tienda", "texto v2", version_base=1)
        with pytest.raises(corpus.ConflictoDeVersion):
            corpus.guardar_version("facturacion_tienda", "texto v2b", version_base=1)

        assert corpus.obtener("facturacion_tienda", 1)["requisitos"] == cargar_caso(
            "facturacion_tienda"
        )
        assert corpus.obtener("facturacion_tienda")["version"] == 2
        # El `_id` de Mongo no debe filtrarse hacia la API.
        assert "_id" not in corpus.listar()[0]
        assert "_id" not in corpus.versiones("facturacion_tienda")[0]
    finally:
        casos.drop()
        versiones.drop()
