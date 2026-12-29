"""Pruebas de `services.docker_service` con un ejecutor de comandos simulado."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from schemas.layers.docker import NombreEtapa
from services.docker_service import (
    ETIQUETA,
    EntornoCompose,
    ResultadoComando,
    docker_disponible,
    ejecutar_comando,
    entorno_compose,
    limpiar_huerfanos,
    recortar,
    recursos_etiquetados,
)


class Grabador:
    """Ejecutor que registra los comandos y devuelve respuestas programadas."""

    def __init__(self, respuestas: dict[str, object] | None = None) -> None:
        self.respuestas = respuestas or {}
        self.comandos: list[list[str]] = []

    def __call__(self, argumentos, directorio, tiempo, entrada) -> ResultadoComando:
        self.comandos.append(argumentos)
        for clave, respuesta in self.respuestas.items():
            if clave in " ".join(argumentos):
                if isinstance(respuesta, BaseException):
                    raise respuesta
                return respuesta  # type: ignore[return-value]
        return ResultadoComando(0)


def _entorno(ejecutor: Grabador) -> EntornoCompose:
    return EntornoCompose(Path("proyecto"), "mda-run-x", ejecutor=ejecutor)


def test_los_comandos_de_compose_fijan_proyecto_y_archivo() -> None:
    grabador = Grabador()
    _entorno(grabador).construir()

    comando = grabador.comandos[0]
    assert comando[:4] == ["docker", "compose", "-p", "mda-run-x"]
    assert comando[5].endswith("docker-compose.yml")
    assert "build" in comando


def test_un_tiempo_agotado_es_una_etapa_fallida_y_no_una_excepcion() -> None:
    grabador = Grabador({"build": subprocess.TimeoutExpired("docker", 1)})
    etapa = _entorno(grabador).construir()

    assert etapa.nombre is NombreEtapa.CONSTRUCCION
    assert not etapa.exito
    assert "Tiempo agotado" in etapa.detalle


def test_sin_cli_de_docker_la_etapa_falla_con_diagnostico() -> None:
    grabador = Grabador({"build": FileNotFoundError("docker")})
    assert "no esta instalada" in _entorno(grabador).construir().detalle


def test_un_arranque_fallido_incorpora_el_log_del_servicio() -> None:
    """El error de `up --wait` no dice por que: la traza esta en el log."""
    grabador = Grabador(
        {
            "up": ResultadoComando(1, "", "container is unhealthy"),
            "logs": ResultadoComando(0, "ImportError: cannot import name 'x'"),
        }
    )
    etapa = _entorno(grabador).levantar_servicio()

    assert not etapa.exito
    assert "unhealthy" in etapa.detalle
    assert "ImportError" in etapa.detalle


def test_la_url_base_usa_el_puerto_efimero_publicado() -> None:
    grabador = Grabador({"port": ResultadoComando(0, "127.0.0.1:51234\n")})
    assert _entorno(grabador).url_base() == "http://127.0.0.1:51234"


def test_sin_puerto_publicado_no_hay_url() -> None:
    grabador = Grabador({"port": ResultadoComando(1, "", "no container")})
    assert _entorno(grabador).url_base() is None


def test_el_gestor_de_contexto_limpia_aunque_el_bloque_lance() -> None:
    grabador = Grabador()
    try:
        with entorno_compose(Path("p"), "mda-x", ejecutor=grabador, tiempo_construccion_s=1, tiempo_arranque_s=1):
            raise RuntimeError("fallo dentro")
    except RuntimeError:
        pass

    ultimo = grabador.comandos[-1]
    assert "down" in ultimo
    assert "-v" in ultimo and "--remove-orphans" in ultimo


def test_limpiar_huerfanos_baja_cada_proyecto_etiquetado() -> None:
    grabador = Grabador(
        {"docker ps": ResultadoComando(0, "mda-run-a\nmda-run-b\nmda-run-a\n")}
    )
    eliminados = limpiar_huerfanos(grabador)

    assert eliminados == ["mda-run-a", "mda-run-b"]
    assert f"label={ETIQUETA}" in grabador.comandos[0]
    bajados = [c[3] for c in grabador.comandos if "down" in c]
    assert bajados == ["mda-run-a", "mda-run-b"]


def test_recursos_etiquetados_consulta_contenedores_y_volumenes() -> None:
    grabador = Grabador({"volume ls": ResultadoComando(0, "vol1\n")})
    restantes = recursos_etiquetados(grabador)

    assert restantes == {"contenedores": [], "volumenes": ["vol1"]}


def test_disponibilidad_con_daemon_caido() -> None:
    grabador = Grabador({"info": ResultadoComando(1, "", "Cannot connect to the Docker daemon")})
    disponible, diagnostico = docker_disponible(grabador)

    assert not disponible
    assert "Cannot connect" in diagnostico


def test_recortar_conserva_el_final_del_log() -> None:
    texto = "inicio " + "x" * 5000 + " ERROR final"
    recortado = recortar(texto, 100)

    assert len(recortado) <= 100
    assert recortado.endswith("ERROR final")


# --------------------------------------------------------------------------
# Ejecutor real con salida en vivo (sin Docker: subprocesos de Python)
# --------------------------------------------------------------------------


def _python(codigo: str) -> list[str]:
    return [sys.executable, "-c", codigo]


def test_el_ejecutor_real_entrega_cada_linea_en_vivo_y_separa_los_flujos() -> None:
    recibidas: list[str] = []
    resultado = ejecutar_comando(
        _python("import sys; print('uno'); print('dos', file=sys.stderr); print('tres')"),
        None,
        30,
        al_linea=recibidas.append,
    )

    assert resultado.exito
    assert resultado.salida.splitlines() == ["uno", "tres"]
    assert resultado.error.splitlines() == ["dos"]
    assert sorted(recibidas) == ["dos", "tres", "uno"]


def test_el_ejecutor_real_envia_la_entrada_estandar() -> None:
    resultado = ejecutar_comando(
        _python("import sys; print(sys.stdin.read().upper())"), None, 30, entrada="ddl"
    )
    assert resultado.salida.strip() == "DDL"


def test_el_ejecutor_real_mata_el_proceso_al_agotar_el_tiempo() -> None:
    with pytest.raises(subprocess.TimeoutExpired):
        ejecutar_comando(_python("import time; time.sleep(30)"), None, 0.5)


def test_un_oyente_que_falla_no_interrumpe_el_comando() -> None:
    def explotar(_: str) -> None:
        raise RuntimeError("oyente roto")

    resultado = ejecutar_comando(_python("print('a')"), None, 30, al_linea=explotar)
    assert resultado.exito and resultado.salida.strip() == "a"


def test_el_entorno_pasa_el_oyente_con_el_nombre_de_la_etapa() -> None:
    recibidas: list[tuple[NombreEtapa, str]] = []

    def ejecutor(argumentos, directorio, tiempo, entrada, al_linea=None):
        if al_linea is not None:
            al_linea("#1 building")
        return ResultadoComando(0)

    entorno = EntornoCompose(
        Path("p"), "mda-x", ejecutor=ejecutor, al_linea=lambda e, l: recibidas.append((e, l))
    )
    entorno.construir()

    assert recibidas == [(NombreEtapa.CONSTRUCCION, "#1 building")]
