"""Pruebas de la API de ejecucion y del stream SSE, sin red."""

from __future__ import annotations

import copy
import functools
import itertools
import json
import threading
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.ejecuciones import GestorEjecuciones
from api.main import create_app
from config.settings import get_settings
from graph.pipeline import build_layer_registry, run_pipeline
from schemas.layers.pim import PIMArtifact
from schemas.state import LayerName, RunStatus
from services import state_repository
from tests.dobles import EstructuradoSimulado, LLMPorCapa, corpus_en_memoria
from tests.fixtures import cargar_caso, nombres_casos
from tests.fixtures.artefactos import cuerpos_validos, pim_valido, arq_valido, patrones_valido, psm_valido, requisitos_validos
from tests.test_cim_schema import cim_valido

# --------------------------------------------------------------------------
# Dobles
# --------------------------------------------------------------------------


class RepositorioEnMemoria:
    """Implementa, en memoria, la parte de `state_repository` que usa la API."""

    def __init__(self) -> None:
        self.runs: dict[str, dict[str, Any]] = {}
        self.eventos: list[dict[str, Any]] = []
        self._contador = itertools.count(1)
        self._lock = threading.Lock()

    # --- escritura ------------------------------------------------------

    def create_run(self, run_id: str, nl_requirements: str, metadata=None) -> str:
        with self._lock:
            self.runs[run_id] = {
                "run_id": run_id,
                "nl_requirements": nl_requirements,
                "status": RunStatus.PENDING.value,
                "artifacts": {},
                "metrics": {},
                "metadata": metadata or {},
            }
        return run_id

    def update_run_status(self, run_id: str, status) -> None:
        with self._lock:
            self.runs[run_id]["status"] = RunStatus(status).value

    def append_event(self, run_id: str, event: dict[str, Any]) -> None:
        with self._lock:
            # Identificadores con la forma de un ObjectId, crecientes.
            self.eventos.append({"_id": f"{next(self._contador):024x}", "run_id": run_id, **event})

    def save_artifact(self, run_id: str, layer, payload: dict[str, Any]) -> None:
        with self._lock:
            self.runs[run_id]["artifacts"][getattr(layer, "value", layer)] = payload

    def save_metrics(self, run_id: str, **metricas: Any) -> None:
        with self._lock:
            self.runs[run_id]["metrics"].update(metricas)

    def set_revision_pendiente(self, run_id: str, pendiente) -> None:
        with self._lock:
            self.runs[run_id]["revision_pendiente"] = pendiente

    def append_revision(self, run_id: str, revision: dict[str, Any]) -> None:
        with self._lock:
            self.runs[run_id].setdefault("revisiones", []).append(revision)

    def append_mensaje_chat(self, run_id: str, layer, mensaje: dict[str, Any]) -> None:
        with self._lock:
            hilos = self.runs[run_id].setdefault("conversaciones", {})
            hilos.setdefault(getattr(layer, "value", layer), []).append(mensaje)

    def get_conversacion(self, run_id: str, layer) -> list[dict[str, Any]]:
        with self._lock:
            hilos = (self.runs.get(run_id) or {}).get("conversaciones") or {}
            return list(hilos.get(getattr(layer, "value", layer)) or [])

    def save_original_artifact(self, run_id: str, layer, payload: dict[str, Any]) -> None:
        with self._lock:
            originales = self.runs[run_id].setdefault("artefactos_originales", {})
            originales.setdefault(getattr(layer, "value", layer), payload)

    # --- lectura --------------------------------------------------------

    def get_events_after(self, run_id: str, after_id=None, limit: int = 200):
        if after_id is not None:
            try:
                int(after_id, 16)
            except ValueError as exc:
                raise ValueError(f"Identificador de evento invalido: {after_id!r}") from exc
        with self._lock:
            seleccion = [
                e for e in self.eventos
                if e["run_id"] == run_id and (after_id is None or e["_id"] > after_id)
            ][:limit]
        return [{"id": e["_id"], **{k: v for k, v in e.items() if k != "_id"}} for e in seleccion]

    def get_run_summary(self, run_id: str):
        with self._lock:
            documento = self.runs.get(run_id)
            if documento is None:
                return None
            resumen = {
                k: v for k, v in documento.items()
                if k not in ("artifacts", "artefactos_originales")
            }
            resumen["capas"] = list(documento["artifacts"])
            resumen["capas_editadas"] = list(documento.get("artefactos_originales") or {})
            return resumen

    def get_artifact(self, run_id: str, layer):
        with self._lock:
            documento = self.runs.get(run_id) or {}
            return (documento.get("artifacts") or {}).get(getattr(layer, "value", layer))

    def get_artifacts(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            return dict((self.runs.get(run_id) or {}).get("artifacts") or {})

    def get_original_artifact(self, run_id: str, layer):
        with self._lock:
            documento = self.runs.get(run_id) or {}
            return (documento.get("artefactos_originales") or {}).get(getattr(layer, "value", layer))

    def list_runs(self, limit: int = 20):
        with self._lock:
            return [dict(d) for d in reversed(self.runs.values())][:limit]

    def tipos(self, run_id: str) -> list[str]:
        return [e["type"] for e in self.eventos if e["run_id"] == run_id]


class EstructuradoConPausa(EstructuradoSimulado):
    """Se detiene en su primera invocacion hasta que la prueba lo libere."""

    def __init__(self, esquema, respuestas, entro: threading.Event, seguir: threading.Event):
        super().__init__(esquema, respuestas)
        self.entro = entro
        self.seguir = seguir

    def invoke(self, mensajes, *args, **kwargs):
        self.entro.set()
        self.seguir.wait(timeout=10)
        return super().invoke(mensajes, *args, **kwargs)


class LLMConPausa(LLMPorCapa):
    """Motor por capas que se detiene al empezar la capa indicada."""

    def __init__(self, respuestas, pausar_en: str) -> None:
        super().__init__(respuestas)
        self.pausar_en = pausar_en
        self.entro = threading.Event()
        self.seguir = threading.Event()

    def with_structured_output(self, esquema, include_raw: bool = False, **kwargs):
        nombre = esquema.__name__
        if nombre == self.pausar_en and nombre not in self.runnables:
            self.runnables[nombre] = EstructuradoConPausa(
                esquema, self.respuestas_por_esquema[nombre], self.entro, self.seguir
            )
        return super().with_structured_output(esquema, include_raw, **kwargs)


def _respuestas() -> dict[str, list[dict[str, Any]]]:
    return {
        "CIMArtifact": [cim_valido()],
        "PIMArtifact": [pim_valido()],
        "DecisionArquitectonica": [arq_valido()],
        "DecisionPatrones": [patrones_valido()],
        "PSMArtifact": [psm_valido()],
        "CuerposDeOperaciones": [cuerpos_validos()],
    }


def _ejecutor(motor: Any) -> Any:
    """`run_pipeline` con el motor doble y sin capa DOCKER."""
    return functools.partial(run_pipeline, llm=motor, registro=build_layer_registry(macro_qa=False))


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------


@pytest.fixture
def repo(monkeypatch: pytest.MonkeyPatch, tmp_path) -> RepositorioEnMemoria:
    repositorio = RepositorioEnMemoria()
    for nombre in (
        "create_run", "update_run_status", "append_event", "save_artifact", "save_metrics",
        "get_events_after", "get_run_summary", "get_artifact", "list_runs",
        "set_revision_pendiente", "append_revision", "save_original_artifact",
        "get_artifacts", "get_original_artifact", "append_mensaje_chat", "get_conversacion",
    ):
        monkeypatch.setattr(state_repository, nombre, getattr(repositorio, nombre))
    monkeypatch.setattr(state_repository, "ensure_indexes", lambda: None)
    monkeypatch.setattr(state_repository, "ping", lambda: True)
    monkeypatch.setattr(get_settings(), "sse_poll_interval_s", 0.01)
    # Las ejecuciones de la API llevan run_id, de modo que la capa de codigo escribe
    # en disco: se desvia a un directorio temporal para no ensuciar `generated/`.
    monkeypatch.setattr(get_settings(), "generated_output_dir", str(tmp_path))
    corpus_en_memoria(monkeypatch)
    return repositorio


@pytest.fixture(autouse=True)
def _reiniciar_sse() -> None:
    """sse-starlette guarda un evento de apagado ligado al primer bucle de eventos."""
    from sse_starlette.sse import AppStatus

    AppStatus.should_exit_event = None


def _cliente(ejecutor: Any, max_concurrentes: int = 1) -> TestClient:
    app = create_app(lambda: GestorEjecuciones(max_concurrentes, ejecutor=ejecutor))
    return TestClient(app)


def _lanzar(cliente: TestClient, requisitos: str = "requisitos de prueba") -> str:
    respuesta = cliente.post("/runs", json={"requisitos": requisitos})
    assert respuesta.status_code == 202, respuesta.text
    return respuesta.json()["run_id"]


def _leer_stream(cliente: TestClient, run_id: str, **cabeceras: str) -> list[dict[str, Any]]:
    """Consume el stream hasta que el servidor lo cierra y devuelve los eventos."""
    eventos: list[dict[str, Any]] = []
    actual: dict[str, Any] = {}
    with cliente.stream("GET", f"/runs/{run_id}/events", headers=cabeceras) as respuesta:
        assert respuesta.status_code == 200
        for linea in respuesta.iter_lines():
            if not linea:
                if "data" in actual:
                    eventos.append(actual)
                actual = {}
                continue
            if linea.startswith(":"):
                continue  # comentario de mantenimiento
            campo, _, valor = linea.partition(":")
            actual[campo] = valor.strip()
    return eventos


def _esperar_fin(cliente: TestClient, tope_s: float = 10) -> None:
    gestor: GestorEjecuciones = cliente.app.state.gestor
    limite = time.monotonic() + tope_s
    while gestor.activas() and time.monotonic() < limite:
        time.sleep(0.01)
    assert not gestor.activas(), "la ejecucion no termino a tiempo"


# --------------------------------------------------------------------------
# Lanzar y transmitir
# --------------------------------------------------------------------------


def test_lanzar_responde_202_con_el_stream(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        respuesta = cliente.post(
            "/runs",
            json={"requisitos": cargar_caso("facturacion_tienda"), "caso": "facturacion_tienda"},
        )

        assert respuesta.status_code == 202
        cuerpo = respuesta.json()
        assert cuerpo["stream"] == f"/runs/{cuerpo['run_id']}/events"
        # Registrada ANTES de responder: el stream nunca da 404 por una carrera.
        assert cuerpo["run_id"] in repo.runs
        assert repo.runs[cuerpo["run_id"]]["metadata"]["caso"] == "facturacion_tienda"
        _esperar_fin(cliente)


def test_el_stream_transmite_la_ejecucion_completa(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        run_id = _lanzar(cliente)
        eventos = _leer_stream(cliente, run_id)

    tipos = [e["event"] for e in eventos]
    assert tipos[0] == "ejecucion_iniciada"
    assert tipos[-1] == "ejecucion_completada"
    capas = [json.loads(e["data"])["layer"] for e in eventos if e["event"] == "capa_completada"]
    assert capas == ["REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "PSM", "CODE"]
    # Cada evento lleva su identificador para poder reanudar.
    assert all(e["id"] for e in eventos)
    assert repo.runs[run_id]["status"] == RunStatus.COMPLETED.value


def test_reanudar_con_last_event_id_entrega_solo_lo_nuevo(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        run_id = _lanzar(cliente)
        completos = _leer_stream(cliente, run_id)
        corte = completos[2]["id"]
        reanudados = _leer_stream(cliente, run_id, **{"Last-Event-ID": corte})

    assert [e["id"] for e in reanudados] == [e["id"] for e in completos[3:]]


def test_una_ejecucion_terminada_sin_eventos_nuevos_responde_204(
    repo: RepositorioEnMemoria,
) -> None:
    """Es lo que detiene la reconexion automatica de EventSource."""
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        run_id = _lanzar(cliente)
        ultimo = _leer_stream(cliente, run_id)[-1]["id"]
        respuesta = cliente.get(f"/runs/{run_id}/events", headers={"Last-Event-ID": ultimo})

    assert respuesta.status_code == 204


def test_una_ejecucion_pasada_se_reproduce_y_se_cierra(repo: RepositorioEnMemoria) -> None:
    """El stream sirve igual para una ejecucion lanzada por un script."""
    repo.create_run("run-de-script", "requisitos")
    repo.append_event("run-de-script", {"type": "capa_iniciada", "layer": "CIM"})
    repo.append_event("run-de-script", {"type": "ejecucion_completada", "layer": None})
    repo.update_run_status("run-de-script", RunStatus.COMPLETED)

    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        eventos = _leer_stream(cliente, "run-de-script")

    assert [e["event"] for e in eventos] == ["capa_iniciada", "ejecucion_completada"]


def test_un_estado_terminal_sin_evento_terminal_tambien_cierra(
    repo: RepositorioEnMemoria,
) -> None:
    """Ejecuciones anteriores a la Fase 7, o cerradas por un proceso que murio."""
    repo.create_run("run-antiguo", "requisitos")
    repo.append_event("run-antiguo", {"type": "capa_iniciada", "layer": "CIM"})
    repo.update_run_status("run-antiguo", RunStatus.EXHAUSTED)

    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        eventos = _leer_stream(cliente, "run-antiguo")

    assert [e["event"] for e in eventos] == ["capa_iniciada"]


def test_el_stream_de_una_ejecucion_inexistente_es_404(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        assert cliente.get("/runs/run-fantasma/events").status_code == 404


def test_un_last_event_id_invalido_es_400(repo: RepositorioEnMemoria) -> None:
    repo.create_run("run-x", "requisitos")
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        respuesta = cliente.get("/runs/run-x/events", headers={"Last-Event-ID": "no-es-un-id"})
    assert respuesta.status_code == 400


# --------------------------------------------------------------------------
# Rechazos al lanzar
# --------------------------------------------------------------------------


@pytest.mark.parametrize("requisitos", ["", "   "])
def test_requisitos_vacios_se_rechazan_sin_registrar_nada(
    repo: RepositorioEnMemoria, requisitos: str
) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        respuesta = cliente.post("/runs", json={"requisitos": requisitos})

    assert respuesta.status_code == 422
    assert repo.runs == {}


def test_superar_la_cota_responde_429(repo: RepositorioEnMemoria) -> None:
    motor = LLMConPausa(_respuestas(), pausar_en="RequisitosArtifact")
    with _cliente(_ejecutor(motor)) as cliente:
        _lanzar(cliente)
        assert motor.entro.wait(5)

        segunda = cliente.post("/runs", json={"requisitos": "otra"})
        assert segunda.status_code == 429

        motor.seguir.set()
        _esperar_fin(cliente)
        # Liberada la cota, se acepta de nuevo.
        assert cliente.post("/runs", json={"requisitos": "otra"}).status_code == 202
        _esperar_fin(cliente)


def test_sin_atlas_no_se_lanza_la_ejecucion(
    repo: RepositorioEnMemoria, monkeypatch: pytest.MonkeyPatch
) -> None:
    def caido(*_: Any, **__: Any) -> None:
        raise ConnectionError("Atlas no responde")

    monkeypatch.setattr(state_repository, "create_run", caido)
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        respuesta = cliente.post("/runs", json={"requisitos": "tienda"})
        assert respuesta.status_code == 503
        assert cliente.app.state.gestor.activas() == []


def test_una_plataforma_sin_plantillas_es_error_del_servidor(
    repo: RepositorioEnMemoria, monkeypatch: pytest.MonkeyPatch
) -> None:
    from schemas.layers.psm import EstiloArquitectonico, PilaTecnologica
    from services import m2t_service

    monkeypatch.delitem(
        m2t_service.REGISTRO_PLANTILLAS,
        (PilaTecnologica.FASTAPI_POSTGRESQL, EstiloArquitectonico.POR_CAPAS),
    )
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        respuesta = cliente.post("/runs", json={"requisitos": "tienda"})

    assert respuesta.status_code == 500
    assert "DEFECTO_DE_PLANTILLA" in respuesta.json()["detail"]
    assert repo.runs == {}


# --------------------------------------------------------------------------
# Cancelacion
# --------------------------------------------------------------------------


def test_cancelar_detiene_la_ejecucion_entre_nodos(repo: RepositorioEnMemoria) -> None:
    motor = LLMConPausa(_respuestas(), pausar_en="PIMArtifact")
    with _cliente(_ejecutor(motor)) as cliente:
        run_id = _lanzar(cliente)
        assert motor.entro.wait(5)

        respuesta = cliente.post(f"/runs/{run_id}/cancel")
        assert respuesta.status_code == 202
        motor.seguir.set()
        eventos = _leer_stream(cliente, run_id)

    assert eventos[-1]["event"] == "ejecucion_cancelada"
    assert repo.runs[run_id]["status"] == RunStatus.CANCELLED.value
    # El nodo en curso termino, pero ninguna capa posterior llego a ejecutarse.
    assert motor.intentos_de("PIMArtifact") == 1
    assert motor.intentos_de("PSMArtifact") == 0
    detalle = json.loads(eventos[-1]["data"])["detail"]
    assert detalle["capas_aprobadas"] == ["REQUISITOS", "CIM"]


def test_cancelar_una_ejecucion_terminada_es_409(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        run_id = _lanzar(cliente)
        _esperar_fin(cliente)
        assert cliente.post(f"/runs/{run_id}/cancel").status_code == 409


def test_cancelar_una_ejecucion_inexistente_es_404(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        assert cliente.post("/runs/run-fantasma/cancel").status_code == 404


def test_run_pipeline_se_cancela_entre_nodos_sin_la_api() -> None:
    """La cancelacion vive en `run_pipeline`: sirve igual para scripts."""
    motor = LLMPorCapa(_respuestas())
    consultas = itertools.count()

    final = run_pipeline(
        "requisitos",
        llm=motor,
        persistir=False,
        run_id="",
        registro=build_layer_registry(macro_qa=False),
        # Se detiene tras la quinta comprobacion: estado inicial, requisitos_agente,
        # requisitos_qa, cim_agente, cim_qa.
        debe_detenerse=lambda: next(consultas) >= 4,
    )

    assert final["status"] is RunStatus.CANCELLED
    assert final["cim"] is not None
    assert final.get("pim") is None
    assert motor.intentos_de("PIMArtifact") == 0


# --------------------------------------------------------------------------
# Fallos no previstos
# --------------------------------------------------------------------------


def test_una_excepcion_en_el_hilo_cierra_la_ejecucion_como_fallida(
    repo: RepositorioEnMemoria,
) -> None:
    """Sin esto, el stream esperaria para siempre un evento terminal."""

    def explotar(*_: Any, **__: Any) -> None:
        raise RuntimeError("fallo inesperado")

    with _cliente(explotar) as cliente:
        run_id = _lanzar(cliente)
        eventos = _leer_stream(cliente, run_id)

    assert eventos[-1]["event"] == "ejecucion_fallida"
    assert "fallo inesperado" in json.loads(eventos[-1]["data"])["detail"]["error"]
    assert repo.runs[run_id]["status"] == RunStatus.FAILED.value


# --------------------------------------------------------------------------
# Lectura
# --------------------------------------------------------------------------


def test_el_resumen_lista_las_capas_sin_sus_artefactos(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        run_id = _lanzar(cliente)
        _esperar_fin(cliente)
        resumen = cliente.get(f"/runs/{run_id}").json()

    assert resumen["capas"] == ["REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "PSM", "CODE"]
    assert "artifacts" not in resumen
    assert resumen["activa"] is False


def test_leer_el_artefacto_de_una_capa(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        run_id = _lanzar(cliente)
        _esperar_fin(cliente)

        # Se guarda normalizado por el Micro-QA: condiciones como {texto, ocl} (ADR-022).
        normalizado = PIMArtifact.model_validate(pim_valido()).model_dump(mode="json")
        # El PIM guardado es el completo (M1): lo del modelo mas lo derivado del CIM, y
        # desde la reunion 03 el CRUD de los catalogos (refinamiento sin LLM).
        from services.transformaciones.cim_a_pim import desensamblar_pim
        from services.transformaciones.crud import completar_crud

        guardado = cliente.get(f"/runs/{run_id}/artifacts/PIM").json()
        assert desensamblar_pim(guardado) == completar_crud(normalizado, cim_valido())
        assert guardado["acceso"]["roles"]
        # Sin Macro-QA en este registro: la capa no existe.
        assert cliente.get(f"/runs/{run_id}/artifacts/DOCKER").status_code == 404
        # Capa inexistente en el enum: la valida FastAPI.
        assert cliente.get(f"/runs/{run_id}/artifacts/UML").status_code == 422
        assert cliente.get("/runs/run-fantasma").status_code == 404


def test_los_modelos_se_descargan_en_xmi_uml_y_ecore(repo: RepositorioEnMemoria) -> None:
    """M4b: el XMI de cada capa, el diagrama UML del PIM y del PSM, y sus metamodelos."""
    from services.mda.xmi import desde_xmi

    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        run_id = _lanzar(cliente)
        _esperar_fin(cliente)

        for capa in ("CIM", "PIM", "PSM"):
            respuesta = cliente.get(f"/runs/{run_id}/artifacts/{capa}/xmi")
            assert respuesta.status_code == 200, respuesta.text
            assert respuesta.headers["content-type"].startswith("application/xml")
            assert f'filename="{capa.lower()}.xmi"' in respuesta.headers["content-disposition"]
            vuelta = desde_xmi(capa.lower(), respuesta.text)
            guardado = cliente.get(f"/runs/{run_id}/artifacts/{capa}").json()
            assert {e["identificador"] for e in vuelta.get("entidades", [])} == {
                e["identificador"] for e in guardado.get("entidades", [])
            }
        assert cliente.get(f"/runs/{run_id}/artifacts/PIM/mmd").text.startswith("classDiagram")
        assert cliente.get(f"/runs/{run_id}/artifacts/PSM/mmd").text.startswith("erDiagram")
        assert "<ecore:EPackage" in cliente.get("/metamodelos/pim.ecore").text

        # Solo las capas de MDA tienen XMI, y solo PIM y PSM tienen diagrama.
        assert cliente.get(f"/runs/{run_id}/artifacts/CODE/xmi").status_code == 422
        assert cliente.get(f"/runs/{run_id}/artifacts/CIM/mmd").status_code == 422
        assert cliente.get("/metamodelos/code.ecore").status_code == 422
        assert cliente.get("/runs/run-fantasma/artifacts/PIM/xmi").status_code == 404


def test_el_historial_trae_lo_que_la_interfaz_lista(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        respuesta = cliente.post(
            "/runs",
            json={"requisitos": cargar_caso("facturacion_tienda"), "caso": "facturacion_tienda"},
        )
        _esperar_fin(cliente)
        filas = cliente.get("/runs").json()["runs"]

    fila = next(f for f in filas if f["run_id"] == respuesta.json()["run_id"])
    assert fila["status"] == RunStatus.COMPLETED.value
    assert fila["caso"] == "facturacion_tienda"
    assert fila["origen"] == "api"
    assert fila["intentos"] == {
        "REQUISITOS": 1, "CIM": 1, "PIM": 1, "ARQ": 1, "PSM": 1, "PATRONES": 1, "CODE": 1
    }
    # Seis capas con modelo, a 150 tokens por intento en el doble: el PSM se deriva
    # sin LLM (ADR-029) y no gasta tokens.
    assert fila["tokens_totales"] == 6 * 150
    # Sin capa DOCKER en este registro.
    assert fila["macro_qa"] is None


def test_el_historial_resume_el_veredicto_de_la_macro_qa(repo: RepositorioEnMemoria) -> None:
    repo.create_run("run-con-docker", "requisitos")
    repo.save_artifact("run-con-docker", "DOCKER", {"veredicto": "evaluado", "nivel_alcanzado": 3})

    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        fila = cliente.get("/runs").json()["runs"][0]

    assert fila["macro_qa"] == {"veredicto": "evaluado", "nivel": 3}


def test_el_grafo_se_expone_generado_del_codigo(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        grafo = cliente.get("/graph").json()

    assert "docker_agente" in grafo["nodos"]
    assert grafo["mermaid"].lstrip().startswith("---")
    reparaciones = [a for a in grafo["aristas"] if a["etiqueta"] == "reparar"]
    # Seis: ni la Macro-QA ni el PSM derivado (ADR-029) tienen arista de reparacion.
    assert len(reparaciones) == 6
    assert {"origen": "psm_qa", "destino": "psm_agente", "etiqueta": "reparar"} not in grafo["aristas"]
    assert {"origen": "docker_qa", "destino": "docker_agente", "etiqueta": "reparar"} not in grafo["aristas"]


def test_el_corpus_se_lista_y_se_lee_por_version(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        casos = cliente.get("/corpus").json()["casos"]
        caso = cliente.get("/corpus/facturacion_tienda").json()
        v1 = cliente.get("/corpus/facturacion_tienda", params={"version": 1})
        inexistente = cliente.get("/corpus/no_existe")
        sin_version = cliente.get("/corpus/facturacion_tienda", params={"version": 7})

    assert [c["nombre"] for c in casos] == nombres_casos()
    assert all(c["titulo"] and c["version_vigente"] == 1 for c in casos)
    assert caso["requisitos"] == cargar_caso("facturacion_tienda")
    assert v1.json()["hash"] == caso["hash"]
    assert inexistente.status_code == 404
    assert sin_version.status_code == 404


def test_crud_del_corpus_por_http(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        creado = cliente.post(
            "/corpus",
            json={"nombre": "gimnasio", "titulo": "Gimnasio", "requisitos": "Tengo un gimnasio"},
        )
        duplicado = cliente.post(
            "/corpus", json={"nombre": "gimnasio", "titulo": "Otro", "requisitos": "x"}
        )
        nombre_invalido = cliente.post(
            "/corpus", json={"nombre": "Con Espacios", "titulo": "X", "requisitos": "x"}
        )
        v2 = cliente.put(
            "/corpus/gimnasio",
            json={"requisitos": "Tengo un gimnasio con 200 socios", "version_base": 1, "nota": "cifra"},
        )
        conflicto = cliente.put(
            "/corpus/gimnasio", json={"requisitos": "otra cosa", "version_base": 1}
        )
        historial = cliente.get("/corpus/gimnasio/versiones").json()
        borrado = cliente.delete("/corpus/gimnasio")
        tras_borrar = cliente.get("/corpus/gimnasio")
        borrar_otra_vez = cliente.delete("/corpus/gimnasio")

    assert creado.status_code == 201 and creado.json()["version"] == 1
    assert duplicado.status_code == 409
    assert nombre_invalido.status_code == 422
    assert v2.status_code == 200 and v2.json()["version"] == 2
    assert conflicto.status_code == 409
    assert "version 2" in conflicto.json()["detail"]
    assert [v["version"] for v in historial["versiones"]] == [2, 1]
    assert historial["versiones"][0]["nota"] == "cifra"
    assert borrado.status_code == 204
    assert tras_borrar.status_code == 404
    assert borrar_otra_vez.status_code == 404


def test_una_ejecucion_con_el_texto_exacto_queda_ligada_a_la_version(
    repo: RepositorioEnMemoria,
) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        run_id = cliente.post(
            "/runs",
            json={
                "requisitos": cargar_caso("simple_tienda_barrio") + "\r\n",
                "caso": "simple_tienda_barrio",
                "version": 1,
            },
        ).json()["run_id"]
        _esperar_fin(cliente)
        fila = cliente.get("/runs").json()["runs"][0]

    metadata = repo.runs[run_id]["metadata"]
    assert metadata["caso"] == "simple_tienda_barrio"
    assert metadata["version_corpus"] == 1
    assert "editado" not in metadata
    assert fila["version_corpus"] == 1 and fila["editado"] is False


def test_una_ejecucion_con_el_texto_retocado_queda_como_editada(
    repo: RepositorioEnMemoria,
) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        run_id = cliente.post(
            "/runs",
            json={
                "requisitos": cargar_caso("simple_tienda_barrio") + " Y tambien juguetes.",
                "caso": "simple_tienda_barrio",
            },
        ).json()["run_id"]
        _esperar_fin(cliente)
        fila = cliente.get("/runs").json()["runs"][0]
        caso_inexistente = cliente.post("/runs", json={"requisitos": "x", "caso": "no_existe"})

    metadata = repo.runs[run_id]["metadata"]
    assert "caso" not in metadata
    assert metadata["caso_base"] == "simple_tienda_barrio"
    assert metadata["version_base"] == 1
    assert metadata["editado"] is True
    assert fila["caso"] is None and fila["editado"] is True
    assert fila["caso_base"] == "simple_tienda_barrio"
    assert caso_inexistente.status_code == 422


# --------------------------------------------------------------------------
# Atlas real
# --------------------------------------------------------------------------

requiere_mongo = pytest.mark.skipif(
    not state_repository.ping(),
    reason="Sin conexion a MongoDB Atlas: revisa .env y Network Access.",
)


@requiere_mongo
def test_el_stream_lee_la_bitacora_real_de_atlas(monkeypatch: pytest.MonkeyPatch) -> None:
    """Con motores dobles, pero lanzando, persistiendo y transmitiendo contra Atlas."""
    monkeypatch.setattr(get_settings(), "sse_poll_interval_s", 0.2)
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        run_id = _lanzar(cliente)
        try:
            eventos = _leer_stream(cliente, run_id)
            resumen = cliente.get(f"/runs/{run_id}").json()
        finally:
            _esperar_fin(cliente)
            state_repository.delete_run(run_id)

    assert eventos[0]["event"] == "ejecucion_iniciada"
    assert eventos[-1]["event"] == "ejecucion_completada"
    assert resumen["status"] == RunStatus.COMPLETED.value
    assert resumen["capas"] == ["REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "PSM", "CODE"]


# --------------------------------------------------------------------------
# Ejecucion desde un CIM aprobado (C4)
# --------------------------------------------------------------------------


def _ejecutor_con_inicio(motor: Any) -> Any:
    """Como `_ejecutor`, pero respeta la capa de inicio que pida el gestor."""

    def ejecutar(*posicionales: Any, **argumentos: Any) -> Any:
        registro = build_layer_registry(macro_qa=False, desde=argumentos.get("desde"))
        return run_pipeline(*posicionales, llm=motor, registro=registro, **argumentos)

    return ejecutar


def test_desde_cim_copia_el_cim_y_no_vuelve_a_generarlo(repo: RepositorioEnMemoria) -> None:
    from graph.pipeline import huella_de_artefacto

    motor = LLMPorCapa({**_respuestas(), "PIMArtifact": [pim_valido(), pim_valido()],
                        "DecisionArquitectonica": [arq_valido(), arq_valido()],
                        "DecisionPatrones": [patrones_valido(), patrones_valido()],
                        "CuerposDeOperaciones": [cuerpos_validos(), cuerpos_validos()]})
    with _cliente(_ejecutor_con_inicio(motor)) as cliente:
        origen = _lanzar(cliente)
        _esperar_fin(cliente)
        assert motor.intentos_de("CIMArtifact") == 1

        respuesta = cliente.post(f"/runs/{origen}/desde-cim", json={})
        assert respuesta.status_code == 202, respuesta.text
        nuevo = respuesta.json()["run_id"]
        _esperar_fin(cliente)

    assert motor.intentos_de("CIMArtifact") == 1
    documento = repo.runs[nuevo]
    assert documento["status"] == RunStatus.COMPLETED.value
    cim_origen = repo.runs[origen]["artifacts"]["CIM"]
    assert documento["artifacts"]["CIM"] == cim_origen
    assert documento["metadata"]["cim_aprobado"] == {
        "run_id": origen, "huella_cim": huella_de_artefacto(cim_origen),
    }
    assert documento["metadata"]["desde"] == "PIM"
    assert "PIM" in documento["artifacts"]


def test_desde_cim_de_una_ejecucion_inexistente_responde_404(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        assert cliente.post("/runs/no-existe/desde-cim", json={}).status_code == 404


def test_desde_cim_sin_cim_aprobado_responde_409(repo: RepositorioEnMemoria) -> None:
    repo.create_run("sin-cim", "requisitos de prueba")
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        respuesta = cliente.post("/runs/sin-cim/desde-cim", json={})
    assert respuesta.status_code == 409
    assert "CIM" in respuesta.json()["detail"]


# --------------------------------------------------------------------------
# Ejecucion desde un PIM editado (M6e)
# --------------------------------------------------------------------------


def test_desde_pim_propaga_el_renombre_y_hereda_los_cuerpos(repo: RepositorioEnMemoria) -> None:
    motor = LLMPorCapa({**_respuestas(), "CuerposDeOperaciones": [cuerpos_validos(), cuerpos_validos()]})
    with _cliente(_ejecutor_con_inicio(motor)) as cliente:
        origen = _lanzar(cliente)
        _esperar_fin(cliente)
        pedidos_origen = motor.intentos_de("CuerposDeOperaciones")
        pim = copy.deepcopy(repo.runs[origen]["artifacts"]["PIM"])
        # Un atributo que los cuerpos fijos del doble no usan: el doble no reescribe nada.
        # El CRUD derivado de los catalogos (reunion 03) sale de plantillas: no cuenta.
        from services.transformaciones.crud import PREFIJO

        propias = [o for o in pim["operaciones"] if not o["descripcion"].startswith(PREFIJO)]
        usados = json.dumps(cuerpos_validos()) + json.dumps(propias)
        entidad, atributo = next(
            (e, a) for e in pim["entidades"] for a in e["atributos"]
            if a["tipo_logico"] == "texto" and a["nombre"] not in usados
        )
        viejo = atributo["nombre"]
        atributo["nombre"] = f"{viejo}_nuevo"

        respuesta = cliente.post(f"/runs/{origen}/desde-pim", json={"pim": pim})
        assert respuesta.status_code == 202, respuesta.text
        nuevo = respuesta.json()["run_id"]
        _esperar_fin(cliente)

    documento = repo.runs[nuevo]
    assert documento["status"] == RunStatus.COMPLETED.value
    assert documento["metadata"]["desde"] == "PSM"
    editado = documento["metadata"]["pim_editado"]
    assert editado["run_id"] == origen and editado["editado"] is True
    assert editado["renombres"] == [{"entidad": entidad["identificador"], "de": viejo, "a": f"{viejo}_nuevo"}]
    assert documento["artifacts"]["CIM"] == repo.runs[origen]["artifacts"]["CIM"]
    assert motor.intentos_de("PIMArtifact") == 1  # el PIM no se vuelve a generar
    # M6f: el chat de la ejecución nueva empieza contando de dónde viene y qué cambió.
    origen_narrado = documento["conversaciones"]["PIM"][0]
    assert origen_narrado["rol"] == "sistema" and origen and origen in origen_narrado["texto"]
    assert any(f"{viejo}_nuevo" in linea for linea in origen_narrado["cambios"])
    # A lo sumo una peticion mas de cuerpos: solo los de contrato afectado.
    assert motor.intentos_de("CuerposDeOperaciones") <= pedidos_origen + 1


def test_desde_pim_sin_cambios_aplica_el_crud_que_el_origen_no_tenia(repo: RepositorioEnMemoria) -> None:
    """Reunion 03: un PIM aprobado antes del refinamiento recibe el CRUD de sus catalogos."""
    from services.transformaciones.crud import PREFIJO

    motor = LLMPorCapa({**_respuestas(), "CuerposDeOperaciones": [cuerpos_validos(), cuerpos_validos()]})
    with _cliente(_ejecutor_con_inicio(motor)) as cliente:
        origen = _lanzar(cliente)
        _esperar_fin(cliente)
        # Como una ejecucion anterior al refinamiento: el PIM guardado sin las derivadas.
        pim = repo.runs[origen]["artifacts"]["PIM"]
        pim["operaciones"] = [o for o in pim["operaciones"] if not o["descripcion"].startswith(PREFIJO)]
        respuesta = cliente.post(f"/runs/{origen}/desde-pim", json={})
        assert respuesta.status_code == 202, respuesta.text
        nuevo = respuesta.json()["run_id"]
        _esperar_fin(cliente)

    documento = repo.runs[nuevo]
    assert documento["metadata"]["pim_editado"]["editado"] is False
    derivadas = [o for o in documento["artifacts"]["PIM"]["operaciones"] if o["descripcion"].startswith(PREFIJO)]
    assert derivadas
    assert all(o["identificador"] in documento["artifacts"]["PIM"]["acceso"]["permisos"] for o in derivadas)


def test_desde_pim_con_un_pim_invalido_responde_422(repo: RepositorioEnMemoria) -> None:
    with _cliente(_ejecutor_con_inicio(LLMPorCapa(_respuestas()))) as cliente:
        origen = _lanzar(cliente)
        _esperar_fin(cliente)
        pim = copy.deepcopy(repo.runs[origen]["artifacts"]["PIM"])
        pim["operaciones"] = []
        respuesta = cliente.post(f"/runs/{origen}/desde-pim", json={"pim": pim})
    assert respuesta.status_code == 422


def test_desde_pim_sin_pim_aprobado_responde_409(repo: RepositorioEnMemoria) -> None:
    repo.create_run("sin-pim", "requisitos de prueba")
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        respuesta = cliente.post("/runs/sin-pim/desde-pim", json={})
    assert respuesta.status_code == 409


# --------------------------------------------------------------------------
# Chat de refinamiento (C4)
# --------------------------------------------------------------------------


def _en_revision(repo: RepositorioEnMemoria, capa: str = "REQUISITOS") -> str:
    repo.create_run("r-chat", "requisitos de prueba")
    repo.runs["r-chat"]["artifacts"]["REQUISITOS"] = requisitos_validos()
    repo.runs["r-chat"]["revision_pendiente"] = {"capa": capa}
    return "r-chat"


def _editor_doble(monkeypatch: pytest.MonkeyPatch, *respuestas: dict[str, Any]) -> LLMPorCapa:
    from agents.prompts import paquete_generico
    from api import routes

    motor = LLMPorCapa({"PropuestaEditor": list(respuestas)})
    monkeypatch.setattr(routes, "_paquete_del_editor", lambda _r: paquete_generico(LayerName.EDITOR))
    monkeypatch.setattr(routes, "_motor_del_editor", lambda _r: motor)
    return motor


def test_el_chat_propone_y_el_hilo_queda_guardado(repo: RepositorioEnMemoria, monkeypatch: pytest.MonkeyPatch) -> None:
    run_id = _en_revision(repo)
    propuesta = requisitos_validos()
    propuesta["requisitos_funcionales"][0]["criterios_aceptacion"].append("Cada venta guarda quien la registro")
    _editor_doble(monkeypatch, {"respuesta": "Agregue el criterio.", "artefacto": propuesta})

    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        respuesta = cliente.post(f"/runs/{run_id}/chat/REQUISITOS", json={"mensaje": "Agrega quien registra"})
        assert respuesta.status_code == 200, respuesta.text
        hilo = respuesta.json()
        assert [m["rol"] for m in hilo["mensajes"]] == ["usuario", "agente"]
        assert hilo["mensajes"][1]["valida"] is True
        assert hilo["vigente"] == propuesta

        guardado = cliente.get(f"/runs/{run_id}/chat/REQUISITOS").json()
    assert len(guardado["mensajes"]) == 2 and guardado["vigente"] == propuesta
    # El artefacto pendiente no cambia: la propuesta se aplica con la decision `editar`.
    assert repo.runs[run_id]["artifacts"]["REQUISITOS"] == requisitos_validos()


def test_el_chat_solo_responde_en_la_capa_que_espera_revision(repo: RepositorioEnMemoria, monkeypatch: pytest.MonkeyPatch) -> None:
    run_id = _en_revision(repo, capa="CIM")
    _editor_doble(monkeypatch)
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        respuesta = cliente.post(f"/runs/{run_id}/chat/REQUISITOS", json={"mensaje": "hola"})
    assert respuesta.status_code == 409


def test_el_chat_no_existe_en_la_macro_qa(repo: RepositorioEnMemoria, monkeypatch: pytest.MonkeyPatch) -> None:
    run_id = _en_revision(repo, capa="DOCKER")
    _editor_doble(monkeypatch)
    with _cliente(_ejecutor(LLMPorCapa(_respuestas()))) as cliente:
        respuesta = cliente.post(f"/runs/{run_id}/chat/DOCKER", json={"mensaje": "hola"})
    assert respuesta.status_code == 422

