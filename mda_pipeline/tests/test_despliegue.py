"""Pruebas del ciclo de vida de la demostracion (`services.despliegue`)."""

from __future__ import annotations

from pathlib import Path

from services.despliegue import GestorDespliegues
from services.docker_service import ResultadoComando
from tests.fixtures.artefactos import code_valido, psm_valido

RUN_ID = "run-20260101-000000-abc123"
TODOS = "db\napp\nweb\n"


class DockerSimulado:
    """Responde como Docker segun lo que haya «corriendo» y en la base."""

    def __init__(self, en_marcha: str = "", tablas: str = "0", creados: str | None = None) -> None:
        self.en_marcha = en_marcha
        self.tablas = tablas
        # Los contenedores creados incluyen los que corren.
        self.creados = en_marcha if creados is None else creados
        self.comandos: list[str] = []

    def __call__(self, argumentos, directorio, tiempo, entrada, **_) -> ResultadoComando:
        comando = " ".join(argumentos)
        # La entrada estandar va con el comando: por ahi viajan el DDL y los INSERT.
        self.comandos.append(f"{comando}\n{entrada or ''}")
        if "ps --status running" in comando:
            return ResultadoComando(0, self.en_marcha)
        if "ps --all" in comando:
            return ResultadoComando(0, self.creados)
        if "port web" in comando:
            return ResultadoComando(0, "0.0.0.0:51234\n")
        if "information_schema" in comando:
            return ResultadoComando(0, f"{self.tablas}\n")
        return ResultadoComando(0)

    def hubo(self, fragmento: str) -> bool:
        return any(fragmento in c for c in self.comandos)


def _gestor(tmp_path: Path, docker: DockerSimulado) -> GestorDespliegues:
    return GestorDespliegues(directorio_base=tmp_path, ejecutor=docker)


def _con_proyecto_en_disco(tmp_path: Path) -> None:
    (tmp_path / RUN_ID).mkdir()
    (tmp_path / RUN_ID / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")


def test_sin_proyecto_en_disco_esta_detenida_y_no_consulta_docker(tmp_path: Path) -> None:
    docker = DockerSimulado()
    assert _gestor(tmp_path, docker).estado(RUN_ID).estado == "detenida"
    assert docker.comandos == []


def test_reconoce_una_demostracion_que_ya_corre(tmp_path: Path) -> None:
    _con_proyecto_en_disco(tmp_path)
    docker = DockerSimulado(en_marcha="db\napp\nweb\n")

    estado = _gestor(tmp_path, docker).estado(RUN_ID)

    assert estado.estado == "lista"
    assert estado.url == "http://127.0.0.1:51234"
    assert docker.hubo(f"-p mda-{RUN_ID}-demo")


def test_con_servicios_a_medias_no_la_da_por_lista(tmp_path: Path) -> None:
    _con_proyecto_en_disco(tmp_path)
    estado = _gestor(tmp_path, DockerSimulado(en_marcha="db\n")).estado(RUN_ID)
    # Existe pero no entera: se ofrece encenderla, que levanta lo que falte.
    assert estado.estado == "apagada"


def test_levantar_una_que_ya_corre_no_construye_nada(tmp_path: Path) -> None:
    docker = DockerSimulado(en_marcha="db\napp\nweb\n")
    gestor = _gestor(tmp_path, docker)

    gestor._levantar(RUN_ID, psm_valido(), code_valido())  # noqa: SLF001

    assert gestor.estado(RUN_ID).estado == "lista"
    assert not docker.hubo(" build")
    assert not docker.hubo("ON_ERROR_STOP")


def test_encender_una_base_existente_conserva_su_esquema_y_sus_datos(tmp_path: Path) -> None:
    docker = DockerSimulado(en_marcha="", tablas="9")
    gestor = _gestor(tmp_path, docker)

    gestor._levantar(RUN_ID, psm_valido(), code_valido())  # noqa: SLF001

    estado = gestor.estado(RUN_ID)
    assert estado.estado == "lista", estado.detalle
    assert docker.hubo(" build")
    assert not docker.hubo("ON_ERROR_STOP"), "no debe reaplicar el DDL"
    assert not docker.hubo("INSERT INTO")


def test_una_base_nueva_recibe_el_ddl_y_arranca_vacia(tmp_path: Path) -> None:
    """Reunion 03: la aplicacion arranca como la usaria el negocio, sin datos de prueba."""
    docker = DockerSimulado(en_marcha="", tablas="0")
    gestor = _gestor(tmp_path, docker)

    gestor._levantar(RUN_ID, psm_valido(), code_valido())  # noqa: SLF001

    assert gestor.estado(RUN_ID).estado == "lista"
    assert docker.hubo("ON_ERROR_STOP")
    assert not docker.hubo("INSERT INTO"), "sin demostracion no hay datos de ejemplo"
    compose = (tmp_path / RUN_ID / "docker-compose.yml")
    if compose.exists():
        assert 'USUARIOS_DE_PRUEBA: "false"' in compose.read_text(encoding="utf-8")


def test_una_demostracion_nueva_recibe_los_datos_de_ejemplo(tmp_path: Path) -> None:
    docker = DockerSimulado(en_marcha="", tablas="0")
    gestor = _gestor(tmp_path, docker)

    gestor._levantar(RUN_ID, psm_valido(), code_valido(), demostracion=True)  # noqa: SLF001

    assert gestor.estado(RUN_ID).estado == "lista"
    assert docker.hubo("INSERT INTO"), "la demostracion recibe los datos de ejemplo"


def test_reconoce_una_demostracion_apagada(tmp_path: Path) -> None:
    _con_proyecto_en_disco(tmp_path)
    docker = DockerSimulado(en_marcha="", creados=TODOS)
    assert _gestor(tmp_path, docker).estado(RUN_ID).estado == "apagada"


def test_apagar_para_los_contenedores_sin_borrar_nada(tmp_path: Path) -> None:
    _con_proyecto_en_disco(tmp_path)
    docker = DockerSimulado(en_marcha=TODOS)
    gestor = _gestor(tmp_path, docker)
    assert gestor.estado(RUN_ID).estado == "lista"

    docker.en_marcha = ""  # tras el `stop`, nada corre pero los contenedores siguen
    gestor._apagar(RUN_ID)  # noqa: SLF001

    assert gestor.estado(RUN_ID).estado == "apagada"
    assert docker.hubo("stop --timeout")
    assert not docker.hubo(" down")


def test_eliminar_borra_contenedores_volumen_e_imagenes(tmp_path: Path) -> None:
    _con_proyecto_en_disco(tmp_path)
    docker = DockerSimulado(en_marcha="", creados=TODOS)
    gestor = _gestor(tmp_path, docker)

    assert gestor.eliminar(RUN_ID) is True  # desde «apagada» se puede eliminar
    gestor._eliminar(RUN_ID)  # noqa: SLF001

    assert gestor.estado(RUN_ID).estado == "detenida"
    assert docker.hubo("down -v")


def test_no_se_apaga_lo_que_no_existe(tmp_path: Path) -> None:
    gestor = _gestor(tmp_path, DockerSimulado())
    assert gestor.apagar(RUN_ID) is False
    assert gestor.eliminar(RUN_ID) is False
    assert gestor.estado(RUN_ID).estado == "detenida"


def test_apagar_tras_un_arranque_que_no_creo_nada_queda_detenida(tmp_path: Path) -> None:
    _con_proyecto_en_disco(tmp_path)
    gestor = _gestor(tmp_path, DockerSimulado(en_marcha="", creados=""))
    gestor._fijar(RUN_ID, estado="error", detalle="falló")  # noqa: SLF001

    gestor._apagar(RUN_ID)  # noqa: SLF001

    assert gestor.estado(RUN_ID).estado == "detenida"
