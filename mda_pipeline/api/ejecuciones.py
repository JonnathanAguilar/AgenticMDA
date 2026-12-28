"""Maneja las ejecuciones que la API pone a correr en segundo plano.

Una ejecucion tarda minutos, asi que corre en su propio hilo y la API responde enseguida.
Con revision humana, la ejecucion se pausa tras cada capa y `reanudar` la continua.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from agents.prompts import JuegoDePrompts, referencia_del_juego
from config.logging_config import get_logger, layer_context
from graph.pipeline import (
    CAPAS_PREVIAS,
    cancelar_en_espera,
    huella_de_artefacto,
    reanudar_pipeline,
    registrar_ejecucion,
    run_pipeline,
    validar_entrada,
)
from schemas.state import (
    EventType,
    LayerName,
    RunStatus,
    make_event,
    new_run_id,
    utc_now_iso,
)
from services import state_repository

logger = get_logger(__name__)

# Firma compatible con `run_pipeline`; las pruebas inyectan una con motores dobles.
Ejecutor = Callable[..., Any]


class CapacidadAgotada(RuntimeError):
    """Ya hay el maximo de ejecuciones corriendo."""


class RevisionNoDisponible(RuntimeError):
    """Se pidio revision humana, pero el servidor no puede pausar ejecuciones."""


class SinRevisionPendiente(RuntimeError):
    """La ejecucion no esta suspendida esperando una revision."""


class EjecucionInexistente(LookupError):
    """No existe la ejecucion de origen."""


class CimNoAprobado(RuntimeError):
    """La ejecucion de origen no tiene un CIM aprobado."""


class PimNoAprobado(RuntimeError):
    """La ejecucion de origen no tiene un PIM aprobado."""


class EdicionInvalida(ValueError):
    """El PIM editado no pasa las validaciones; se le muestra el motivo al usuario."""


@dataclass
class _Suspendida:
    """Datos para rearmar una ejecucion pausada cuando se reanuda."""

    prompts: JuegoDePrompts
    # Modelo por capa con que arranco (ADR-023); vacio, el motor por defecto.
    modelos: dict[str, str] | None = None
    # Capa en que arranco si partio de un CIM aprobado (C4); el grafo no tiene las anteriores.
    desde: LayerName | None = None


@dataclass
class _Activa:
    """Una ejecucion que esta corriendo: su tarea y la senal para detenerla."""

    futuro: Future
    detener: threading.Event


class GestorEjecuciones:
    """Lanza, sigue, pausa y cancela las ejecuciones, cada una en su propio hilo."""

    def __init__(
        self,
        max_concurrentes: int = 1,
        ejecutor: Ejecutor | None = None,
        checkpointer: Any | None = None,
        reanudador: Ejecutor | None = None,
    ) -> None:
        """Crea el gestor. `ejecutor` y `reanudador` se cambian en las pruebas.

        Sin `checkpointer` no hay revision humana.
        """
        self._max = max_concurrentes
        self._pool = ThreadPoolExecutor(
            max_workers=max_concurrentes, thread_name_prefix="mda-ejecucion"
        )
        self._ejecutor = ejecutor or run_pipeline
        self._reanudador = reanudador or reanudar_pipeline
        self._checkpointer = checkpointer
        self._activas: dict[str, _Activa] = {}
        self._suspendidas: dict[str, _Suspendida] = {}
        self._lock = threading.Lock()

    @property
    def admite_revision(self) -> bool:
        """Si el servidor puede pausar ejecuciones para la revision humana."""
        return self._checkpointer is not None

    # --- consulta -------------------------------------------------------

    def activas(self) -> list[str]:
        """Ids de las ejecuciones que estan corriendo."""
        with self._lock:
            return list(self._activas)

    def esta_activa(self, run_id: str) -> bool:
        """Si la ejecucion esta corriendo ahora."""
        with self._lock:
            return run_id in self._activas

    # --- ciclo de vida --------------------------------------------------

    def lanzar(
        self,
        requisitos: str,
        metadata: dict[str, Any] | None = None,
        prompts: dict[str, int | str | None] | None = None,
        revision_humana: bool = False,
        modelos: dict[str, str] | None = None,
        semilla: dict[LayerName, dict[str, Any]] | None = None,
        desde: LayerName | None = None,
        herencia: dict[str, Any] | None = None,
    ) -> str:
        """Registra una ejecucion nueva y la pone a correr en segundo plano. Devuelve su id.

        Falla antes de empezar si los requisitos estan vacios, si falta una version de
        prompts, si ya hay el maximo de ejecuciones o si no se puede guardar el registro.
        """
        # Antes de tomar el cerrojo y antes de escribir nada: una entrada invalida
        # o una plataforma imposible no deben dejar rastro en Atlas.
        validar_entrada(requisitos)
        if revision_humana and not self.admite_revision:
            raise RevisionNoDisponible(
                "La revision humana no esta disponible: el servidor no tiene "
                "checkpointer (revisa MONGODB_URI)."
            )
        from services.modelos_por_capa import asignacion, motores
        from services.prompts_repository import resolver_juego

        juego = resolver_juego(prompts)
        asignada = asignacion(modelos)

        with self._lock:
            if len(self._activas) >= self._max:
                raise CapacidadAgotada(
                    f"Ya hay {len(self._activas)} ejecucion(es) en curso; la cota es "
                    f"{self._max}."
                )
            run_id = new_run_id()
            registrar_ejecucion(
                run_id,
                requisitos,
                metadata={
                    "origen": "api",
                    "prompts": referencia_del_juego(juego),
                    "modo_revision": "humana" if revision_humana else "automatica",
                    **({"modelos_por_capa": asignada} if asignada else {}),
                    **({"desde": desde.value} if desde else {}),
                    **(metadata or {}),
                },
                estricto=True,
            )
            # Las capas copiadas quedan en la ejecucion nueva como si las hubiera aprobado.
            for capa, artefacto in (semilla or {}).items():
                state_repository.save_artifact(run_id, capa, artefacto)
            detener = threading.Event()
            argumentos: dict[str, Any] = {
                "run_id": run_id,
                "prompts": juego,
                # La ejecucion ya quedo registrada en `lanzar`.
                "persistir": False,
                "debe_detenerse": detener.is_set,
            }
            if asignada:
                argumentos["llms"] = motores(asignada)
            if desde:
                argumentos.update(semilla=semilla, desde=desde)
            if herencia:
                argumentos["herencia"] = herencia
            if revision_humana:
                argumentos.update(revision_humana=True, checkpointer=self._checkpointer)
                self._suspendidas[run_id] = _Suspendida(juego, asignada or None, desde)
            futuro = self._pool.submit(
                self._correr, run_id, self._ejecutor, (requisitos,), argumentos
            )
            self._activas[run_id] = _Activa(futuro, detener)

        logger.info("Ejecucion lanzada desde la API", extra=layer_context(run_id))
        return run_id

    def lanzar_desde_cim(
        self,
        run_origen: str,
        prompts: dict[str, int | str | None] | None = None,
        revision_humana: bool = False,
        modelos: dict[str, str] | None = None,
    ) -> str:
        """Lanza una ejecucion nueva que parte del CIM aprobado de otra.

        Copia los requisitos y el CIM sin volver a generarlos, para que todas las
        pruebas de un experimento partan de lo mismo.
        """
        resumen = state_repository.get_run_summary(run_origen)
        if resumen is None:
            raise EjecucionInexistente(f"No existe la ejecucion '{run_origen}'.")
        if ((resumen.get("revision_pendiente") or {}).get("capa")) in (
            LayerName.REQUISITOS.value,
            LayerName.CIM.value,
        ):
            raise CimNoAprobado(
                f"El CIM de '{run_origen}' espera todavia la revision humana."
            )
        artefactos = state_repository.get_artifacts(run_origen)
        previas = CAPAS_PREVIAS[LayerName.PIM]
        faltan = [c.value for c in previas if not artefactos.get(c.value)]
        if faltan:
            raise CimNoAprobado(
                f"La ejecucion '{run_origen}' no tiene aprobadas las capas {faltan}."
            )
        semilla = {c: artefactos[c.value] for c in previas}
        return self.lanzar(
            resumen.get("nl_requirements") or "",
            metadata={
                "cim_aprobado": {
                    "run_id": run_origen,
                    "huella_cim": huella_de_artefacto(semilla[LayerName.CIM]),
                },
                **{
                    k: v
                    for k, v in (resumen.get("metadata") or {}).items()
                    if k
                    in (
                        "caso",
                        "version_corpus",
                        "hash_requisitos",
                        "caso_base",
                        "version_base",
                        "editado",
                    )
                },
            },
            prompts=prompts,
            revision_humana=revision_humana,
            modelos=modelos,
            semilla=semilla,
            desde=LayerName.PIM,
        )

    def lanzar_desde_pim(
        self,
        run_origen: str,
        pim: dict[str, Any] | None = None,
        prompts: dict[str, int | str | None] | None = None,
        revision_humana: bool = False,
        modelos: dict[str, str] | None = None,
    ) -> str:
        """Lanza una ejecucion nueva que parte del PIM de otra, con cambios del usuario o sin ellos.

        Copia las capas anteriores y reutiliza el codigo que sigue valido: solo se vuelve
        a escribir lo que el cambio afecta.
        """
        from agents.code_agent import cuerpos_heredables
        from graph.pipeline import editar_pim
        from services.transformaciones.refactorizar import (
            propagar_renombres,
            renombrar_en_marcas,
        )

        resumen = state_repository.get_run_summary(run_origen)
        if resumen is None:
            raise EjecucionInexistente(f"No existe la ejecucion '{run_origen}'.")
        pendiente = (resumen.get("revision_pendiente") or {}).get("capa")
        if pendiente in (
            LayerName.REQUISITOS.value,
            LayerName.CIM.value,
            LayerName.PIM.value,
        ):
            raise PimNoAprobado(
                f"El PIM de '{run_origen}' espera todavia la revision humana."
            )
        artefactos = state_repository.get_artifacts(run_origen)
        previas = CAPAS_PREVIAS[LayerName.PSM]
        faltan = [c.value for c in previas if not artefactos.get(c.value)]
        if faltan:
            raise PimNoAprobado(
                f"La ejecucion '{run_origen}' no tiene aprobadas las capas {faltan}."
            )

        original = artefactos[LayerName.PIM.value]
        renombres: list[tuple[str, str, str]] = []
        cambios: list[str] = []
        editado = pim is not None
        contexto = {
            "requisitos": artefactos[LayerName.REQUISITOS.value],
            "cim": artefactos[LayerName.CIM.value],
            "pim": original,
        }
        if pim is not None:
            propagado = propagar_renombres(original, pim)
            renombres, cambios = propagado.renombres, propagado.cambios
            pim, error = editar_pim(contexto, pim)
            if pim is None:
                raise EdicionInvalida(error or "El PIM editado no es valido.")
        else:
            # Sin cambios del usuario el PIM pasa igual por la capa: los refinamientos
            # deterministas (el CRUD de los catalogos, reunion 03) que el de origen no
            # tenia llegan tambien a la ejecucion nueva.
            pim, error = editar_pim(contexto, original)
            if pim is None:
                raise EdicionInvalida(error or "El PIM de origen ya no es valido.")

        semilla = {c: artefactos[c.value] for c in previas}
        semilla[LayerName.PIM] = pim
        for capa in (LayerName.ARQ, LayerName.PATRONES):
            if artefactos.get(capa.value):
                semilla[capa] = artefactos[capa.value]

        psm_origen = artefactos.get(LayerName.PSM.value) or {}
        marcas = psm_origen.get("marcas")
        for entidad, viejo, nuevo in renombres:
            marcas = renombrar_en_marcas(marcas, entidad, viejo, nuevo)
        try:
            cuerpos = cuerpos_heredables(
                psm_origen, artefactos.get(LayerName.CODE.value)
            )
        except Exception as exc:  # noqa: BLE001 - sin cuerpos heredados, el LLM los escribe todos
            logger.warning(
                "No se pudieron recuperar los cuerpos de %s: %s", run_origen, exc
            )
            cuerpos = {}
        herencia = {"run_id": run_origen, "marcas_psm": marcas, "cuerpos": cuerpos}
        nuevo = self.lanzar(
            resumen.get("nl_requirements") or "",
            metadata={
                "pim_editado": {
                    "run_id": run_origen,
                    "editado": editado,
                    "huella_pim": huella_de_artefacto(pim),
                    "renombres": [
                        {"entidad": e, "de": v, "a": n} for e, v, n in renombres
                    ],
                    "cambios": cambios,
                    "cuerpos_heredables": len(cuerpos),
                },
                **{
                    k: v
                    for k, v in (resumen.get("metadata") or {}).items()
                    if k
                    in (
                        "caso",
                        "version_corpus",
                        "hash_requisitos",
                        "caso_base",
                        "version_base",
                        "editado",
                    )
                },
            },
            prompts=prompts,
            revision_humana=revision_humana,
            modelos=modelos,
            semilla=semilla,
            desde=LayerName.PSM,
            herencia=herencia,
        )
        # M6f: el chat único de la ejecución nueva empieza contando de dónde viene.
        from services.narracion import narrar_edicion

        try:
            state_repository.append_mensaje_chat(
                nuevo,
                LayerName.PIM,
                {
                    "rol": "sistema",
                    "texto": (
                        f"Esta ejecución parte del PIM de {run_origen}"
                        + (", con tus cambios." if editado else ", sin cambios.")
                        + f" Los cuerpos del LLM con el contrato intacto se reutilizan ({len(cuerpos)} disponibles)."
                    ),
                    "decision": "desde_pim",
                    "cambios": narrar_edicion(LayerName.PIM, original, pim)
                    if editado
                    else [],
                    "momento": utc_now_iso(),
                },
            )
        except Exception as exc:  # noqa: BLE001 - la bitacora del chat no impide lanzar
            logger.warning("No se pudo narrar el origen de %s: %s", nuevo, exc)
        return nuevo

    def reanudar(self, run_id: str, respuesta: dict[str, Any]) -> None:
        """Continua una ejecucion pausada con la decision del revisor.

        Falla si la ejecucion no esta esperando revision o si ya hay el maximo corriendo.
        """
        if not self.admite_revision:
            raise RevisionNoDisponible("El servidor no tiene checkpointer.")
        resumen = state_repository.get_run_summary(run_id)
        pendiente = (resumen or {}).get("revision_pendiente")
        if (
            resumen is None
            or not pendiente
            or resumen.get("status") != RunStatus.WAITING_REVIEW.value
        ):
            raise SinRevisionPendiente(
                f"La ejecucion '{run_id}' no espera una revision."
            )

        suspendida = self._suspendida(run_id, resumen)
        with self._lock:
            if run_id in self._activas:
                # Dos decisiones simultaneas: solo la primera reanuda.
                raise SinRevisionPendiente(
                    f"La ejecucion '{run_id}' ya se esta reanudando."
                )
            if len(self._activas) >= self._max:
                raise CapacidadAgotada(
                    f"Ya hay {len(self._activas)} ejecucion(es) en curso; la cota es "
                    f"{self._max}."
                )
            state_repository.set_revision_pendiente(run_id, None)
            state_repository.update_run_status(run_id, RunStatus.RUNNING)
            detener = threading.Event()
            argumentos = {
                "checkpointer": self._checkpointer,
                "prompts": suspendida.prompts,
                "debe_detenerse": detener.is_set,
            }
            if suspendida.modelos:
                # Mismos motores con que arranco: el grafo se reconstruye igual.
                from services.modelos_por_capa import motores

                argumentos["llms"] = motores(suspendida.modelos)
            if suspendida.desde:
                argumentos["desde"] = suspendida.desde
            # El nodo mide cuanto tardo el revisor desde que se le pidio la revision.
            respuesta = {**respuesta, "solicitada_en": pendiente.get("solicitada_en")}
            futuro = self._pool.submit(
                self._correr, run_id, self._reanudador, (run_id, respuesta), argumentos
            )
            self._activas[run_id] = _Activa(futuro, detener)
        logger.info("Ejecucion reanudada tras revision", extra=layer_context(run_id))

    def _suspendida(self, run_id: str, resumen: dict[str, Any]) -> _Suspendida:
        """Recupera los prompts y modelos de una ejecucion pausada, para rearmarla.

        Si el servidor se reinicio, los vuelve a buscar con lo que quedo guardado.
        """
        with self._lock:
            conocida = self._suspendidas.get(run_id)
        if conocida is not None:
            return conocida
        from services.prompts_repository import resolver_juego

        metadata = resumen.get("metadata") or {}
        versiones: dict[str, int | str | None] = {
            agente: (
                ref.get("version") if ref.get("estado") == "publicada" else "borrador"
            )
            for agente, ref in (metadata.get("prompts") or {}).items()
        }
        suspendida = _Suspendida(
            resolver_juego(versiones),
            metadata.get("modelos_por_capa") or None,
            LayerName(metadata["desde"]) if metadata.get("desde") else None,
        )
        with self._lock:
            self._suspendidas[run_id] = suspendida
        return suspendida

    def cancelar(self, run_id: str) -> bool:
        """Pide detener una ejecucion. Devuelve si estaba corriendo o pausada."""
        with self._lock:
            activa = self._activas.get(run_id)
        if activa is None:
            resumen = state_repository.get_run_summary(run_id)
            if (resumen or {}).get("status") != RunStatus.WAITING_REVIEW.value:
                return False
            # Suspendida: no hay hilo al que avisar, se cierra directamente.
            cancelar_en_espera(run_id, self._checkpointer)
            with self._lock:
                self._suspendidas.pop(run_id, None)
            logger.info("Ejecucion en espera cancelada", extra=layer_context(run_id))
            return True
        activa.detener.set()
        logger.info("Cancelacion solicitada", extra=layer_context(run_id))
        return True

    def cerrar(self) -> None:
        """Detiene todas las ejecuciones y espera a que cada una termine su paso actual.

        Se espera para que la prueba en Docker alcance a apagar sus contenedores.
        """
        with self._lock:
            pendientes = list(self._activas.values())
        for activa in pendientes:
            activa.detener.set()
        self._pool.shutdown(wait=True, cancel_futures=True)

    # --- hilo de trabajo ------------------------------------------------

    def _correr(
        self,
        run_id: str,
        funcion: Ejecutor,
        posicionales: tuple[Any, ...],
        argumentos: dict[str, Any],
    ) -> None:
        """Corre la ejecucion en este hilo y, al terminar, la saca de las activas.

        Si se cae por un error inesperado, la marca como fallida.
        """
        final: Any = None
        try:
            final = funcion(*posicionales, **argumentos)
        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "La ejecucion fallo por una excepcion no prevista",
                extra=layer_context(run_id),
            )
            _registrar_fallo(run_id, exc)
        finally:
            suspendida = (
                isinstance(final, dict)
                and final.get("status") == RunStatus.WAITING_REVIEW
            )
            with self._lock:
                self._activas.pop(run_id, None)
                if not suspendida:
                    # Terminada: ya no habra que reconstruir su grafo.
                    self._suspendidas.pop(run_id, None)


def _registrar_fallo(run_id: str, exc: BaseException) -> None:
    """Marca como fallida, en la base de datos, una ejecucion que se cayo por un error inesperado."""
    evento = make_event(
        EventType.RUN_FAILED,
        detail={
            "motivo": "excepcion no prevista durante la ejecucion",
            "clasificacion": RunStatus.FAILED.value,
            "error": f"{type(exc).__name__}: {exc}"[:1000],
        },
    )
    try:
        state_repository.append_event(run_id, evento)
        state_repository.update_run_status(run_id, RunStatus.FAILED)
    except Exception as persistencia:  # noqa: BLE001
        logger.error("No se pudo registrar el fallo de %s: %s", run_id, persistencia)
