"""Pruebas de las plantillas de contenedorizacion de la capa DOCKER."""

from __future__ import annotations

import pytest
import yaml

from services.m2t_filtros import nombre_proyecto_compose
from services.m2t_service import (
    IMAGEN_NGINX,
    IMAGEN_POSTGRES,
    IMAGEN_PYTHON,
    MARCA_DEFECTO_PLANTILLA,
    REGISTRO_DOCKER,
    ErrorDePlantillas,
    render_docker,
)
from schemas.layers.psm import PilaTecnologica

RUN_ID = "run-20260921-120000-abc123"


def _render() -> dict[str, str]:
    return render_docker("fastapi_postgresql", RUN_ID)


def test_genera_los_archivos_de_contenedorizacion() -> None:
    assert set(_render()) == {
        "Dockerfile",
        "docker-compose.yml",
        ".dockerignore",
        "Dockerfile.web",
        "nginx.conf",
    }


def test_el_compose_es_yaml_valido_con_los_tres_servicios() -> None:
    compose = yaml.safe_load(_render()["docker-compose.yml"])

    assert set(compose["services"]) == {"db", "app", "web"}
    assert compose["name"] == nombre_proyecto_compose(RUN_ID)
    assert compose["services"]["db"]["image"] == IMAGEN_POSTGRES


def test_el_servicio_espera_a_que_postgresql_este_sano() -> None:
    app = yaml.safe_load(_render()["docker-compose.yml"])["services"]["app"]

    assert app["depends_on"]["db"]["condition"] == "service_healthy"
    assert "healthcheck" in app
    assert "/health" in " ".join(app["healthcheck"]["test"])


def test_el_puerto_es_efimero_y_solo_en_loopback() -> None:
    """Dos Macro-QA simultaneas no deben colisionar ni exponer el servicio."""
    app = yaml.safe_load(_render()["docker-compose.yml"])["services"]["app"]

    assert app["ports"] == ["127.0.0.1::8000"]


def test_todos_los_recursos_llevan_la_etiqueta_de_limpieza() -> None:
    """La etiqueta es lo que permite recuperar recursos huerfanos."""
    compose = yaml.safe_load(_render()["docker-compose.yml"])
    etiqueta = nombre_proyecto_compose(RUN_ID)

    for servicio in compose["services"].values():
        assert servicio["labels"]["mda.run_id"] == etiqueta
    for volumen in compose["volumes"].values():
        assert volumen["labels"]["mda.run_id"] == etiqueta


def test_el_dockerfile_usa_la_imagen_fijada_y_no_corre_como_root() -> None:
    dockerfile = _render()["Dockerfile"]

    assert f"FROM {IMAGEN_PYTHON}" in dockerfile
    assert "USER servicio" in dockerfile
    assert '"app.main:app"' in dockerfile
    # Las dependencias se instalan antes de copiar el codigo (cache de capas).
    assert dockerfile.index("pip install") < dockerfile.index("COPY . .")


def test_las_imagenes_base_estan_fijadas_a_una_version() -> None:
    """Una etiqueta movil haria irreproducible la Macro-QA."""
    for imagen in (IMAGEN_PYTHON, IMAGEN_POSTGRES, IMAGEN_NGINX):
        assert ":" in imagen and not imagen.endswith(":latest")


@pytest.mark.parametrize(
    "texto",
    ['run: "x"\n  malicioso: 1', "Run-ÁÉ 12:30 #comentario", "../../etc", ""],
)
def test_el_nombre_de_proyecto_nunca_rompe_el_yaml(texto: str) -> None:
    """La trampa de la Fase 5 con otra sintaxis: YAML y los dos puntos."""
    nombre = nombre_proyecto_compose(texto)
    assert all(c.isascii() and (c.isalnum() or c in "-_") for c in nombre)
    assert nombre.startswith("mda-")

    compose = yaml.safe_load(render_docker("fastapi_postgresql", texto)["docker-compose.yml"])
    assert set(compose) == {"name", "services", "volumes"}


def test_una_pila_sin_plantillas_docker_es_defecto_de_configuracion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delitem(REGISTRO_DOCKER, PilaTecnologica.FASTAPI_POSTGRESQL)

    with pytest.raises(ErrorDePlantillas) as error:
        render_docker("fastapi_postgresql", RUN_ID)
    assert MARCA_DEFECTO_PLANTILLA in str(error.value)


# --------------------------------------------------------------------------
# Frontend (ADR-021)
# --------------------------------------------------------------------------


def test_el_frontend_espera_al_servicio_y_publica_en_loopback() -> None:
    web = yaml.safe_load(_render()["docker-compose.yml"])["services"]["web"]

    assert web["build"]["dockerfile"] == "Dockerfile.web"
    assert web["depends_on"]["app"]["condition"] == "service_healthy"
    assert web["ports"] == ["127.0.0.1::80"]
    assert "healthcheck" in web


def test_la_imagen_web_sirve_la_app_sin_node() -> None:
    dockerfile = _render()["Dockerfile.web"]
    assert f"FROM {IMAGEN_NGINX}" in dockerfile
    assert "COPY frontend/ /usr/share/nginx/html/" in dockerfile
    # Nada se compila en la imagen: la app llega compilada desde el repositorio.
    assert not any(linea.startswith("RUN") for linea in dockerfile.splitlines())


def test_nginx_hace_de_proxy_de_la_api() -> None:
    """Un solo origen para el navegador: el backend no necesita CORS."""
    conf = _render()["nginx.conf"]
    assert "location /api/" in conf and "proxy_pass http://app:8000/;" in conf


def test_el_despliegue_de_demo_usa_otra_etiqueta() -> None:
    """La limpieza de huerfanos de una Macro-QA no debe tumbar la app de la demo."""
    compose = yaml.safe_load(
        render_docker("fastapi_postgresql", RUN_ID, clave_etiqueta="mda.demo")["docker-compose.yml"]
    )
    for servicio in compose["services"].values():
        assert "mda.demo" in servicio["labels"] and "mda.run_id" not in servicio["labels"]


@pytest.mark.parametrize("prueba, valor", [(True, "true"), (False, "false")])
def test_los_usuarios_de_prueba_se_fijan_en_el_entorno_del_servicio(prueba: bool, valor: str) -> None:
    """La Macro-QA los necesita; el despliegue normal y el proyecto exportado arrancan sin cuentas."""
    compose = yaml.safe_load(
        render_docker("fastapi_postgresql", RUN_ID, usuarios_de_prueba=prueba)["docker-compose.yml"]
    )
    assert compose["services"]["app"]["environment"]["USUARIOS_DE_PRUEBA"] == valor


def test_el_contexto_de_construccion_incluye_lo_que_la_imagen_web_copia() -> None:
    """Las dos imagenes comparten contexto: excluir nginx.conf o frontend/ rompe la web."""
    excluidos = {l.strip() for l in _render()[".dockerignore"].splitlines() if l and not l.startswith("#")}
    assert "nginx.conf" not in excluidos
    assert not any(e.startswith("frontend") for e in excluidos)


def test_la_base_y_el_servicio_corren_en_la_zona_del_negocio(monkeypatch: pytest.MonkeyPatch) -> None:
    """M4: con UTC, de noche en Ecuador una venta recien registrada caia en el dia siguiente."""
    from config.settings import get_settings

    monkeypatch.setattr(get_settings(), "zona_horaria", "America/Lima")
    compose = yaml.safe_load(_render()["docker-compose.yml"])

    for servicio in ("db", "app"):
        entorno = compose["services"][servicio]["environment"]
        assert entorno["TZ"] == entorno["PGTZ"] == "America/Lima"


def test_la_zona_horaria_solo_admite_un_nombre_de_zona() -> None:
    from pydantic import ValidationError

    from config.settings import Settings

    with pytest.raises(ValidationError):
        Settings(zona_horaria="UTC\n  privileged: true")
