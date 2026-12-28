"""Endpoints HTTP del pipeline."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Header, HTTPException, Request, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from pymongo.errors import PyMongoError
from sse_starlette.event import ServerSentEvent
from sse_starlette.sse import EventSourceResponse

from agents.prompts import PIEZAS, juego_generico, variables_de
from api.ejecuciones import (
    CapacidadAgotada,
    CimNoAprobado,
    EdicionInvalida,
    EjecucionInexistente,
    GestorEjecuciones,
    PimNoAprobado,
    RevisionNoDisponible,
    SinRevisionPendiente,
)
from config.llm_factory import describe_active_llm
from config.logging_config import get_logger
from config.settings import get_settings
from schemas.state import EVENTOS_TERMINALES, LayerName, es_estado_terminal
from services import (
    corpus_repository,
    prompts_repository,
    referencias_repository,
    state_repository,
    vista_previa_prompts,
)
from services.m2t_service import ErrorDePlantillas

logger = get_logger(__name__)

router = APIRouter()

DEMO_HTML = Path(__file__).resolve().parent / "static" / "demo.html"
RESULTADOS_CONSOLIDADOS = (
    Path(__file__).resolve().parents[1]
    / "benchmarks"
    / "resultados"
    / "resultados.json"
)

PING_SSE_S = 15


def _gestor(request: Request) -> GestorEjecuciones:
    """Devuelve el gestor de ejecuciones que se creo al arrancar la API."""
    return request.app.state.gestor


@router.get("/health", tags=["health"], summary="Estado del servicio")
def health() -> dict[str, object]:
    """Sonda basica: version del servicio y motor de LLM activo."""
    settings = get_settings()
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "llm": describe_active_llm(),
    }


@router.get("/health/db", tags=["health"], summary="Conectividad con MongoDB Atlas")
def health_db() -> dict[str, object]:
    """Sonda de persistencia: ejecuta un ping real contra el cluster."""
    settings = get_settings()
    if not state_repository.ping():
        # 503 y no 500: el servicio funciona, la dependencia externa no.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Sin conexion con MongoDB. Revisa MONGODB_URI/USERNAME/PASSWORD "
                "en .env y que tu IP este autorizada en Atlas (Network Access)."
            ),
        )
    return {"status": "ok", "database": settings.mongodb_db}


# --- Ejecucion ---
class MacroQAResumen(BaseModel):
    """Resultado de la prueba final: veredicto y nivel (0 a 4)."""

    veredicto: str
    nivel: int


class EjecucionResumen(BaseModel):
    """Fila del historial: lo necesario para listar sin abrir cada ejecucion."""

    run_id: str
    status: str
    created_at: str | None = None
    updated_at: str | None = None
    caso: str | None = None
    version_corpus: int | None = None
    editado: bool = False
    caso_base: str | None = None
    dominio: str | None = None
    modelo: str | None = None
    origen: str | None = None
    modo_revision: str = "automatica"
    tokens_totales: int = 0
    intentos: dict[str, int] = Field(default_factory=dict)
    macro_qa: MacroQAResumen | None = None
    prompts: dict[str, str] = Field(
        default_factory=dict,
        description="Version de prompts por agente: 'v3', 'borrador' o 'generico'.",
    )


class ListaEjecuciones(BaseModel):
    runs: list[EjecucionResumen]


class ResumenEjecucion(BaseModel):
    """Estado de una ejecucion, sin sus artefactos."""

    run_id: str
    status: str
    nl_requirements: str = ""
    created_at: str | None = None
    updated_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, Any] = Field(default_factory=dict)
    validation_errors: list[str] = Field(default_factory=list)
    capas: list[str] = Field(default_factory=list)
    dominio: str | None = Field(
        default=None, description="El dominio del CIM aprobado, si lo hay."
    )
    activa: bool = False
    revision_pendiente: dict[str, Any] | None = Field(
        default=None,
        description="Capa que espera la decision del revisor humano (ADR-019), si alguna.",
    )
    revisiones: list[dict[str, Any]] = Field(
        default_factory=list, description="Revisiones humanas resueltas, en orden."
    )
    capas_editadas: list[str] = Field(
        default_factory=list, description="Capas cuyo artefacto edito el revisor."
    )


class EjecucionLanzada(BaseModel):
    run_id: str
    estado: str
    stream: str


class AristaGrafo(BaseModel):
    origen: str
    destino: str
    etiqueta: str | None = None


class Grafo(BaseModel):
    """Topologia real del grafo compilado, no un dibujo aparte."""

    mermaid: str
    nodos: list[str]
    aristas: list[AristaGrafo]


def _aplanar(documento: dict[str, Any]) -> EjecucionResumen:
    """Convierte un documento de `runs` en una fila del historial."""
    metadata = documento.get("metadata") or {}
    metricas = documento.get("metrics") or {}
    docker = (documento.get("artifacts") or {}).get("DOCKER") or {}
    tokens = sum(
        int((valores or {}).get("total", 0))
        for valores in (metricas.get("token_usage") or {}).values()
    )
    return EjecucionResumen(
        run_id=documento["run_id"],
        status=str(documento.get("status", "")),
        created_at=_texto(documento.get("created_at")),
        updated_at=_texto(documento.get("updated_at")),
        caso=metadata.get("caso"),
        version_corpus=metadata.get("version_corpus"),
        editado=bool(metadata.get("editado", False)),
        caso_base=metadata.get("caso_base"),
        dominio=((documento.get("artifacts") or {}).get("CIM") or {}).get("dominio")
        or None,
        modelo=metadata.get("modelo"),
        origen=metadata.get("origen"),
        modo_revision=metadata.get("modo_revision") or "automatica",
        tokens_totales=tokens,
        intentos=metricas.get("attempts") or {},
        macro_qa=(
            MacroQAResumen(
                veredicto=docker["veredicto"], nivel=docker["nivel_alcanzado"]
            )
            if "veredicto" in docker
            else None
        ),
        prompts={
            agente: _etiqueta_prompt(referencia)
            for agente, referencia in (metadata.get("prompts") or {}).items()
        },
    )


def _etiqueta_prompt(referencia: dict[str, Any]) -> str:
    """Texto corto de la version de prompts: 'v3', o su estado si no esta publicada."""
    if referencia.get("estado") == "publicada":
        return f"v{referencia.get('version')}"
    return str(referencia.get("estado"))


def _texto(valor: Any) -> str | None:
    """Convierte una fecha a texto; si no hay, devuelve None."""
    return None if valor is None else str(valor)


class PeticionEjecucion(BaseModel):
    """Cuerpo de `POST /runs`."""

    requisitos: str = Field(
        min_length=1, description="Requisitos del negocio en espanol."
    )
    revision_humana: bool = Field(
        default=False,
        description=(
            "Suspende la ejecucion tras cada capa para que un humano apruebe, edite o "
            "pida regenerar su artefacto (ADR-019)."
        ),
    )
    caso: str | None = Field(
        default=None, description="Caso del corpus del que provienen, si aplica."
    )
    version: int | None = Field(
        default=None, description="Version del caso; si se omite, la vigente."
    )
    prompts: dict[str, int | Literal["borrador"]] | None = Field(
        default=None,
        description=(
            "Version de prompts por agente (CIM, PIM, PSM, CODE): un numero o "
            "'borrador'. Los agentes omitidos usan su version activa."
        ),
    )
    modelos: dict[str, str] | None = Field(
        default=None,
        description=(
            "Modelo por capa, del catalogo de GET /modelos (ADR-023). Las capas omitidas "
            "usan la asignacion configurada o el motor por defecto."
        ),
    )


class PeticionDesdeCim(BaseModel):
    """Cuerpo de `POST /runs/{run_id}/desde-cim`: lo mismo que `POST /runs`, sin requisitos."""

    revision_humana: bool = False
    prompts: dict[str, int | Literal["borrador"]] | None = None
    modelos: dict[str, str] | None = None


class PeticionDesdePim(PeticionDesdeCim):
    """Cuerpo de `POST /runs/{run_id}/desde-pim`: el PIM editado, o nada para repetir el de origen."""

    pim: dict[str, Any] | None = Field(
        default=None,
        description=(
            "PIM editado. Pasa el Micro-QA del PIM y los atributos renombrados se propagan "
            "solos (OCL, entradas, resultado). Si se omite, se usa el PIM de origen."
        ),
    )


def _metadata_de_corpus(peticion: PeticionEjecucion) -> dict[str, Any]:
    """Liga la ejecucion al caso solo si el texto es exactamente el de esa version.

    Un texto elegido del corpus y retocado en el formulario ya no es el caso: se
    registra como `editado`, con el caso de partida en `caso_base`, para que el
    historial y la evaluacion no lo confundan con la entrada fija (ADR-015).
    """
    metadata: dict[str, Any] = {
        "hash_requisitos": corpus_repository.calcular_hash(peticion.requisitos)
    }
    if not peticion.caso:
        return metadata
    try:
        caso = corpus_repository.obtener(peticion.caso, peticion.version)
    except corpus_repository.CasoInexistente as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "No se pudo leer el corpus en MongoDB Atlas.",
        ) from exc
    if caso["hash"] == metadata["hash_requisitos"]:
        metadata.update(caso=caso["nombre"], version_corpus=caso["version"])
    else:
        metadata.update(
            caso_base=caso["nombre"], version_base=caso["version"], editado=True
        )
    return metadata


@router.get("/runs", tags=["runs"], summary="Ejecuciones recientes")
def list_runs(limit: int = 20) -> ListaEjecuciones:
    """Historial de ejecuciones, con lo que la interfaz lista sin abrir cada una."""
    return ListaEjecuciones(
        runs=[_aplanar(d) for d in state_repository.list_runs(limit=limit)]
    )


@router.post(
    "/runs",
    tags=["runs"],
    summary="Lanza una ejecucion en segundo plano",
    status_code=status.HTTP_202_ACCEPTED,
)
def lanzar_ejecucion(peticion: PeticionEjecucion, request: Request) -> EjecucionLanzada:
    """Registra la ejecucion, la arranca y responde sin esperar a que termine.

    202 y no 201: la ejecucion se acepto pero su resultado aun no existe. El
    cliente la sigue por `stream`.
    """
    metadata = _metadata_de_corpus(peticion)
    try:
        run_id = _gestor(request).lanzar(
            peticion.requisitos,
            metadata=metadata,
            prompts=peticion.prompts,
            revision_humana=peticion.revision_humana,
            modelos=peticion.modelos,
        )
    except RevisionNoDisponible as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except prompts_repository.PromptInexistente as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except prompts_repository.PromptsNoDisponibles as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except ErrorDePlantillas as exc:
        # Defecto de configuracion del servidor, no de la peticion.
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from exc
    except CapacidadAgotada as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        # Sin Atlas no hay bitacora que transmitir: se rechaza en vez de lanzar
        # una ejecucion invisible.
        logger.warning("No se pudo registrar la ejecucion: %s", exc)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "No se pudo registrar la ejecucion en MongoDB Atlas.",
        ) from exc

    return EjecucionLanzada(
        run_id=run_id, estado="corriendo", stream=f"/runs/{run_id}/events"
    )


@router.post(
    "/runs/{run_id}/desde-cim",
    tags=["runs"],
    summary="Lanza una ejecucion nueva desde el CIM aprobado de otra",
    status_code=status.HTTP_202_ACCEPTED,
)
def lanzar_desde_cim(
    run_id: str, peticion: PeticionDesdeCim, request: Request
) -> EjecucionLanzada:
    """Arranca en el PIM con REQUISITOS y el CIM de `run_id`, sin volver a generarlos (C4).

    Es la entrada congelada de los experimentos: todas las corridas parten del mismo
    CIM, cuya huella queda en la metadata (`cim_aprobado`).
    """
    try:
        nuevo = _gestor(request).lanzar_desde_cim(
            run_id,
            prompts=peticion.prompts,
            revision_humana=peticion.revision_humana,
            modelos=peticion.modelos,
        )
    except EjecucionInexistente as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except CimNoAprobado as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except RevisionNoDisponible as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except prompts_repository.PromptInexistente as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except prompts_repository.PromptsNoDisponibles as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except CapacidadAgotada as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    return EjecucionLanzada(
        run_id=nuevo, estado="corriendo", stream=f"/runs/{nuevo}/events"
    )


@router.post(
    "/runs/{run_id}/desde-pim",
    tags=["runs"],
    summary="Lanza una ejecucion nueva desde el PIM (editado) de otra",
    status_code=status.HTTP_202_ACCEPTED,
)
def lanzar_desde_pim(
    run_id: str, peticion: PeticionDesdePim, request: Request
) -> EjecucionLanzada:
    """Arranca en el PSM con REQUISITOS, el CIM, ARQ y PATRONES de `run_id` y el PIM editado (M6e).

    Hereda las marcas del PSM y los cuerpos que escribio el LLM: los de contrato
    intacto se reutilizan, de modo que el LLM solo reescribe lo que el cambio afecto.
    """
    try:
        nuevo = _gestor(request).lanzar_desde_pim(
            run_id,
            pim=peticion.pim,
            prompts=peticion.prompts,
            revision_humana=peticion.revision_humana,
            modelos=peticion.modelos,
        )
    except EjecucionInexistente as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PimNoAprobado as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except EdicionInvalida as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except RevisionNoDisponible as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except prompts_repository.PromptInexistente as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except prompts_repository.PromptsNoDisponibles as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except CapacidadAgotada as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    return EjecucionLanzada(
        run_id=nuevo, estado="corriendo", stream=f"/runs/{nuevo}/events"
    )


@router.get(
    "/runs/{run_id}", tags=["runs"], summary="Estado y metricas de una ejecucion"
)
def obtener_ejecucion(run_id: str, request: Request) -> ResumenEjecucion:
    """Estado y numeros de una ejecucion, sin sus resultados; `activa` dice si sigue corriendo."""
    resumen = state_repository.get_run_summary(run_id)
    if resumen is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"No existe la ejecucion '{run_id}'."
        )
    return ResumenEjecucion(
        **{
            **resumen,
            "status": str(resumen.get("status", "")),
            "created_at": _texto(resumen.get("created_at")),
            "updated_at": _texto(resumen.get("updated_at")),
            "activa": _gestor(request).esta_activa(run_id),
        }
    )


@router.get(
    "/runs/{run_id}/artifacts/{capa}",
    tags=["runs"],
    summary="Artefacto aprobado de una capa",
)
def obtener_artefacto(run_id: str, capa: LayerName) -> dict[str, Any]:
    """Resultado ya aprobado de una capa."""
    artefacto = state_repository.get_artifact(run_id, capa)
    if artefacto is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"La ejecucion '{run_id}' no tiene artefacto de la capa {capa.value}.",
        )
    return artefacto


# --------------------------------------------------------------------------
# Capa OMG (M4b, ADR-043): los modelos en XMI y UML, y sus metamodelos Ecore
# --------------------------------------------------------------------------


def _descarga(contenido: str, nombre: str, tipo: str) -> Response:
    """Prepara la respuesta para que el navegador baje un archivo."""
    return Response(
        contenido,
        media_type=f"{tipo}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


def _artefacto_o_404(run_id: str, capa: str) -> dict[str, Any]:
    """Resultado de la capa, o error 404 si todavia no existe."""
    artefacto = state_repository.get_artifact(run_id, LayerName(capa))
    if artefacto is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"La ejecucion '{run_id}' no tiene artefacto de la capa {capa}.",
        )
    return artefacto


@router.get(
    "/runs/{run_id}/artifacts/{capa}/xmi",
    tags=["runs"],
    summary="Modelo de una capa en XMI, sobre su metamodelo Ecore",
    response_class=Response,
)
def obtener_xmi(run_id: str, capa: Literal["CIM", "PIM", "PSM"]) -> Response:
    """Baja el modelo de la capa como archivo XMI. Da error 422 si es de una version anterior."""
    from services.mda.xmi import a_xmi

    artefacto = _artefacto_o_404(run_id, capa)
    try:
        xmi = a_xmi(capa.lower(), artefacto)
    except ValueError as exc:
        # Un artefacto anterior al esquema vigente no es un modelo conforme.
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"El {capa} no se puede exportar: {exc}",
        ) from exc
    return _descarga(xmi, f"{capa.lower()}.xmi", "application/xml")


@router.get(
    "/runs/{run_id}/artifacts/{capa}/mmd",
    tags=["runs"],
    summary="Diagrama UML (Mermaid) del PIM o del PSM",
    response_class=Response,
)
def obtener_diagrama(run_id: str, capa: Literal["PIM", "PSM"]) -> Response:
    """Baja el diagrama de la capa (Mermaid). El del PIM tambien muestra los patrones del PSM."""
    from services.mda.diagramas import diagrama_pim, diagrama_psm

    artefacto = _artefacto_o_404(run_id, capa)
    if capa == "PIM":
        psm = state_repository.get_artifact(run_id, LayerName.PSM) or {}
        texto = diagrama_pim(artefacto, psm.get("politicas"))
    else:
        texto = diagrama_psm(artefacto)
    return _descarga(texto, f"{capa.lower()}.mmd", "text/plain")


@router.get(
    "/metamodelos/{nombre}",
    tags=["runs"],
    summary="Metamodelo Ecore (EMOF) de una capa, derivado de sus esquemas",
    response_class=Response,
)
def obtener_metamodelo(
    nombre: Literal["cim.ecore", "pim.ecore", "psm.ecore"],
) -> Response:
    """Baja el metamodelo Ecore de la capa."""
    from services.mda.ecore import textos_ecore

    return _descarga(textos_ecore()[nombre], nombre, "application/xml")


@router.post(
    "/runs/{run_id}/cancel",
    tags=["runs"],
    summary="Solicita detener una ejecucion en curso",
    status_code=status.HTTP_202_ACCEPTED,
)
def cancelar_ejecucion(run_id: str, request: Request) -> dict[str, object]:
    """Cancelacion cooperativa: surte efecto al terminar el nodo en curso.

    Es `POST .../cancel` y no `DELETE /runs/{id}`: la ejecucion no se borra —su
    bitacora es inmutable y queda registrada como cancelada—, se detiene.
    """
    if _gestor(request).cancelar(run_id):
        return {"run_id": run_id, "estado": "cancelando"}
    if state_repository.get_run_summary(run_id) is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"No existe la ejecucion '{run_id}'."
        )
    raise HTTPException(
        status.HTTP_409_CONFLICT,
        f"La ejecucion '{run_id}' no esta en curso en este servidor.",
    )


# --------------------------------------------------------------------------
# Revision humana (ADR-019)
# --------------------------------------------------------------------------


class RevisionPendiente(BaseModel):
    """Lo que la interfaz necesita para revisar una capa en una sola consulta."""

    pendiente: dict[str, Any] | None = Field(
        default=None,
        description="Capa, intento, regeneraciones y errores de la ultima edicion.",
    )
    artefacto: dict[str, Any] | None = Field(
        default=None, description="Artefacto vigente de la capa en revision."
    )
    original: dict[str, Any] | None = Field(
        default=None,
        description="Artefacto que genero el pipeline, si el revisor ya lo edito.",
    )


class PeticionRevision(BaseModel):
    """Cuerpo de `POST /runs/{id}/revision`: la decision del revisor."""

    decision: Literal["aprobar", "editar", "regenerar"]
    artefacto: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Artefacto editado. Obligatorio para 'editar', donde debe superar el "
            "Micro-QA. Opcional en 'regenerar': el agente parte de esa edicion y el "
            "resultado pasa por el Micro-QA."
        ),
    )
    comentario: str | None = Field(
        default=None,
        description="Que cambiar; obligatorio para 'regenerar' y opcional en lo demas.",
    )
    acepta_fuera_de_alcance: bool = Field(
        default=False,
        description=(
            "En REQUISITOS, si la lista dice que el negocio queda fuera del alcance: el usuario "
            "confirma que continua de todos modos (M6a). Queda en el registro de la revision."
        ),
    )


class PeticionValidacion(BaseModel):
    """Datos para comprobar un resultado editado."""

    artefacto: dict[str, Any]


class ResultadoValidacion(BaseModel):
    """Dice si la edicion es valida; si no, trae los errores, y si si, lo que cambio."""

    valido: bool
    errores: str | None = None
    # M6f: lo que cambia la edicion respecto del artefacto de la ejecucion, narrado sin LLM
    # (en el PIM, con los renombres ya propagados).
    cambios: list[str] = Field(default_factory=list)


def _resumen_o_404(run_id: str) -> dict[str, Any]:
    """Resumen de la ejecucion, o error 404 si no existe."""
    resumen = state_repository.get_run_summary(run_id)
    if resumen is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"No existe la ejecucion '{run_id}'."
        )
    return resumen


def _validar(
    run_id: str, capa: LayerName, artefacto: dict[str, Any]
) -> ResultadoValidacion:
    """Comprueba una edicion con las mismas reglas que usa la capa."""
    from graph.pipeline import validar_artefacto

    from services.narracion import narrar_edicion

    artefactos = state_repository.get_artifacts(run_id)
    valido, errores = validar_artefacto(capa, artefacto, artefactos)
    vigente = artefactos.get(capa.value)
    cambios = (
        narrar_edicion(capa, vigente, artefacto)
        if valido is not None and vigente
        else []
    )
    return ResultadoValidacion(
        valido=valido is not None, errores=errores, cambios=cambios
    )


@router.get(
    "/runs/{run_id}/revision",
    tags=["revision"],
    summary="Revision humana pendiente de una ejecucion",
)
def obtener_revision(run_id: str) -> RevisionPendiente:
    """Dice que capa espera al revisor, con su resultado y el original. Vacio si no hay ninguna."""
    pendiente = _resumen_o_404(run_id).get("revision_pendiente")
    if not pendiente:
        return RevisionPendiente()
    capa = pendiente.get("capa")
    return RevisionPendiente(
        pendiente=pendiente,
        artefacto=state_repository.get_artifact(run_id, capa),
        original=state_repository.get_original_artifact(run_id, capa),
    )


@router.post(
    "/runs/{run_id}/revision",
    tags=["revision"],
    summary="Aprueba, edita o pide regenerar la capa en revision",
    status_code=status.HTTP_202_ACCEPTED,
)
def resolver_revision(
    run_id: str, peticion: PeticionRevision, request: Request
) -> dict[str, object]:
    """Recibe la decision del revisor (aprobar, editar o regenerar) y sigue la ejecucion.

    Antes revisa la peticion: regenerar pide un comentario y editar debe ser valido.
    Si algo falla responde con error y la ejecucion sigue esperando.
    """
    pendiente = _resumen_o_404(run_id).get("revision_pendiente")
    if not pendiente:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"La ejecucion '{run_id}' no espera una revision."
        )
    if peticion.decision == "regenerar" and not (peticion.comentario or "").strip():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Regenerar exige un comentario que explique que cambiar.",
        )
    if peticion.decision == "editar":
        if peticion.artefacto is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "Editar exige el artefacto editado.",
            )
        resultado = _validar(run_id, LayerName(pendiente["capa"]), peticion.artefacto)
        if not resultado.valido:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                {
                    "mensaje": "La edicion no supera el Micro-QA.",
                    "errores": resultado.errores,
                },
            )
    if peticion.decision != "regenerar" and not peticion.acepta_fuera_de_alcance:
        from graph.revision import AVISO_FUERA_DE_ALCANCE, negocio_fuera_de_alcance

        vigente = (
            peticion.artefacto
            if peticion.decision == "editar"
            else (state_repository.get_artifact(run_id, pendiente["capa"]))
        )
        if negocio_fuera_de_alcance(pendiente["capa"], vigente):
            raise HTTPException(status.HTTP_409_CONFLICT, AVISO_FUERA_DE_ALCANCE)

    capa = LayerName(pendiente["capa"])
    antes = (
        state_repository.get_artifact(run_id, capa)
        if peticion.decision == "editar"
        else None
    )
    try:
        _gestor(request).reanudar(run_id, peticion.model_dump(exclude_none=True))
    except SinRevisionPendiente as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except RevisionNoDisponible as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except CapacidadAgotada as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    _narrar_revision(run_id, capa, peticion, antes, pendiente.get("reparacion"))
    return {"run_id": run_id, "capa": pendiente["capa"], "decision": peticion.decision}


@router.post(
    "/runs/{run_id}/validar/{capa}",
    tags=["revision"],
    summary="Valida un artefacto editado sin reanudar la ejecucion",
)
def validar_edicion(
    run_id: str, capa: LayerName, peticion: PeticionValidacion
) -> ResultadoValidacion:
    """Aplica el Micro-QA de la capa con los artefactos aprobados de la ejecucion.

    Lo usa el editor para mostrar los errores mientras el revisor edita, sin
    comprometer la decision.
    """
    _resumen_o_404(run_id)
    return _validar(run_id, capa, peticion.artefacto)


@router.get(
    "/runs/{run_id}/artifacts/{capa}/original",
    tags=["revision"],
    summary="Artefacto generado antes de la edicion humana",
)
def obtener_original(run_id: str, capa: LayerName) -> dict[str, Any]:
    """Resultado que genero el sistema, antes de que el revisor lo editara."""
    original = state_repository.get_original_artifact(run_id, capa)
    if original is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"La capa {capa.value} de '{run_id}' no fue editada por el revisor.",
        )
    return original


# --------------------------------------------------------------------------
# Chat de refinamiento de las capas con chat (C4, M6f)
# --------------------------------------------------------------------------


class PeticionChat(BaseModel):
    """Un mensaje del usuario para el chat."""

    mensaje: str = Field(
        min_length=1, description="Lo que el usuario quiere cambiar o preguntar."
    )


class HiloChat(BaseModel):
    """Mensajes del chat de una capa y el resultado sobre el que se habla."""

    capa: LayerName
    mensajes: list[dict[str, Any]]
    # El artefacto sobre el que se conversa: la ultima propuesta valida o el pendiente.
    vigente: dict[str, Any] | None = None


class HiloUnico(BaseModel):
    """El chat unico de la ejecucion (M6f): todos los mensajes de todas las capas, en orden."""

    mensajes: list[dict[str, Any]]
    # La capa que espera la revision, si alguna: es donde el siguiente mensaje actua.
    capa_en_revision: LayerName | None = None


def _vigente(
    run_id: str, capa: LayerName, mensajes: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Ultima propuesta valida del agente; si no hay, el resultado guardado de la capa."""
    for mensaje in reversed(mensajes):
        if (
            mensaje.get("rol") == "agente"
            and mensaje.get("valida")
            and mensaje.get("propuesta")
        ):
            return mensaje["propuesta"]
    return state_repository.get_artifact(run_id, capa)


def _paquete_del_editor(resumen: dict[str, Any]) -> Any:
    """La version del EDITOR registrada en la ejecucion; si no, la activa."""
    referencia = ((resumen.get("metadata") or {}).get("prompts") or {}).get(
        LayerName.EDITOR.value
    ) or {}
    version = (
        referencia.get("version") if referencia.get("estado") == "publicada" else None
    )
    return prompts_repository.resolver(LayerName.EDITOR, version)


def _motor_del_editor(resumen: dict[str, Any]) -> Any:
    """El modelo asignado al EDITOR en la ejecucion o en la configuracion; si no, el de defecto."""
    from services.modelos_por_capa import asignacion, motores

    asignada = asignacion((resumen.get("metadata") or {}).get("modelos_por_capa"))
    return (
        motores(asignada).get(LayerName.EDITOR)
        if LayerName.EDITOR.value in asignada
        else None
    )


def _capa_con_chat(capa: LayerName) -> None:
    """Da error 422 si la capa no tiene chat."""
    from agents.editor_agent import CAPAS_CON_CHAT

    if capa not in CAPAS_CON_CHAT:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"El chat solo esta disponible en {[c.value for c in CAPAS_CON_CHAT]}.",
        )


@router.get(
    "/runs/{run_id}/chat", tags=["revision"], summary="Chat unico de la ejecucion"
)
def obtener_chat_unico(run_id: str) -> HiloUnico:
    """Los mensajes de todas las capas en un solo hilo, cada uno con su capa (M6f).

    Incluye los del sistema: cada decision de revision y lo que cambio una edicion manual,
    narrado sin LLM.
    """
    from agents.editor_agent import CAPAS_CON_CHAT

    resumen = _resumen_o_404(run_id)
    mensajes = [
        {**mensaje, "capa": capa.value}
        for capa in CAPAS_CON_CHAT
        for mensaje in state_repository.get_conversacion(run_id, capa)
    ]
    mensajes.sort(key=lambda m: m.get("momento") or "")
    pendiente = (resumen.get("revision_pendiente") or {}).get("capa")
    return HiloUnico(
        mensajes=mensajes, capa_en_revision=LayerName(pendiente) if pendiente else None
    )


def _narrar_revision(
    run_id: str,
    capa: LayerName,
    peticion: PeticionRevision,
    antes: dict[str, Any] | None = None,
    reparacion: dict[str, Any] | None = None,
) -> None:
    """Deja en el chat unico la decision del revisor y, si edito, que cambio (M6f)."""
    from agents.editor_agent import CAPAS_CON_CHAT
    from schemas.state import utc_now_iso
    from services.narracion import narrar_decision, narrar_edicion

    if capa not in CAPAS_CON_CHAT:
        return
    cambios: list[str] = []
    if peticion.decision == "editar":
        cambios = narrar_edicion(capa, antes, peticion.artefacto)
    try:
        state_repository.append_mensaje_chat(
            run_id,
            capa,
            {
                "rol": "sistema",
                "texto": narrar_decision(
                    capa, peticion.decision, peticion.comentario, reparacion
                ),
                "decision": peticion.decision,
                "cambios": cambios,
                "momento": utc_now_iso(),
            },
        )
    except Exception as exc:  # noqa: BLE001 - la bitacora del chat no bloquea la revision
        logger.warning(
            "No se pudo narrar la revision de %s en %s: %s", capa.value, run_id, exc
        )


@router.get(
    "/runs/{run_id}/chat/{capa}", tags=["revision"], summary="Hilo del chat de una capa"
)
def obtener_chat(run_id: str, capa: LayerName) -> HiloChat:
    """Mensajes del chat de una capa y su resultado actual."""
    _resumen_o_404(run_id)
    _capa_con_chat(capa)
    mensajes = state_repository.get_conversacion(run_id, capa)
    return HiloChat(
        capa=capa, mensajes=mensajes, vigente=_vigente(run_id, capa, mensajes)
    )


@router.post(
    "/runs/{run_id}/chat/{capa}",
    tags=["revision"],
    summary="Envia un mensaje al chat de la capa en revision",
)
def enviar_chat(run_id: str, capa: LayerName, peticion: PeticionChat) -> HiloChat:
    """Un turno del chat sobre el artefacto pendiente de revision (C4).

    La propuesta del agente pasa el Micro-QA de la capa o la respuesta explica por que
    no. No se aplica: el usuario la aplica con la decision `editar` de la revision.
    """
    from agents.editor_agent import conversar
    from schemas.state import utc_now_iso

    resumen = _resumen_o_404(run_id)
    _capa_con_chat(capa)
    if (resumen.get("revision_pendiente") or {}).get("capa") != capa.value:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"El chat de {capa.value} solo esta disponible mientras esa capa espera la revision.",
        )
    mensajes = state_repository.get_conversacion(run_id, capa)
    vigente = _vigente(run_id, capa, mensajes)
    if vigente is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"La capa {capa.value} no tiene artefacto pendiente.",
        )
    try:
        paquete = _paquete_del_editor(resumen)
    except prompts_repository.PromptInexistente as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc

    usuario = {"rol": "usuario", "texto": peticion.mensaje, "momento": utc_now_iso()}
    resultado = conversar(
        capa,
        vigente,
        mensajes,
        peticion.mensaje,
        state_repository.get_artifacts(run_id),
        paquete,
        llm=_motor_del_editor(resumen),
        run_id=run_id,
    )
    agente = {
        **resultado.como_mensaje(),
        "momento": utc_now_iso(),
        "prompt_version": paquete.version,
    }
    state_repository.append_mensaje_chat(run_id, capa, usuario)
    state_repository.append_mensaje_chat(run_id, capa, agente)
    mensajes = [*mensajes, usuario, agente]
    return HiloChat(
        capa=capa, mensajes=mensajes, vigente=_vigente(run_id, capa, mensajes)
    )


@router.get("/runs/{run_id}/events", tags=["runs"], summary="Bitacora en vivo (SSE)")
async def transmitir_eventos(
    run_id: str,
    request: Request,
    last_event_id: str | None = Header(default=None),
) -> Response:
    """Envia en vivo lo que pasa en la ejecucion: primero lo ya ocurrido y luego lo nuevo.

    Cada aviso lleva un `id`, para que el navegador retome donde se quedo si se corta.
    """
    resumen = await asyncio.to_thread(state_repository.get_run_summary, run_id)
    if resumen is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"No existe la ejecucion '{run_id}'."
        )

    if last_event_id:
        try:
            pendientes = await asyncio.to_thread(
                state_repository.get_events_after, run_id, last_event_id, 1
            )
        except ValueError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        if not pendientes and es_estado_terminal(resumen.get("status")):
            # `EventSource` reconecta solo al cerrarse el stream. Un 204 es la
            # unica senal estandar que lo detiene: sin el, un cliente que no llame
            # a `close()` reconectaria cada pocos segundos para siempre.
            return Response(status_code=status.HTTP_204_NO_CONTENT)

    return EventSourceResponse(_emitir(run_id, last_event_id, request), ping=PING_SSE_S)


async def _emitir(
    run_id: str, desde: str | None, request: Request
) -> AsyncIterator[ServerSentEvent]:
    """Revisa cada cierto tiempo si hay avisos nuevos y los envia hasta que la ejecucion termina.

    La consulta va en un hilo aparte para no frenar a los demas usuarios.
    """
    intervalo = get_settings().sse_poll_interval_s
    ultimo = desde
    confirmar_cierre = False

    while not await request.is_disconnected():
        eventos = await asyncio.to_thread(
            state_repository.get_events_after, run_id, ultimo
        )
        for evento in eventos:
            ultimo = evento["id"]
            yield ServerSentEvent(
                data=json.dumps(evento, ensure_ascii=False, default=str),
                event=evento["type"],
                id=evento["id"],
            )
            if evento["type"] in EVENTOS_TERMINALES:
                return

        if eventos:
            continue
        if confirmar_cierre:
            # Estado terminal sin evento terminal: una ejecucion lanzada por un
            # script antiguo, o cerrada por un proceso que murio. No hay nada mas
            # que esperar.
            return

        resumen = await asyncio.to_thread(state_repository.get_run_summary, run_id)
        if resumen is None or es_estado_terminal(resumen.get("status")):
            # Una consulta mas antes de cerrar: el evento terminal se escribe
            # antes que el estado, y pudo llegar entre las dos lecturas.
            confirmar_cierre = True
            continue
        await asyncio.sleep(intervalo)


# --------------------------------------------------------------------------
# Topologia
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# Aplicacion generada: despliegue de demostracion (ADR-021)
# --------------------------------------------------------------------------


class EstadoAplicacion(BaseModel):
    """Estado de la demostracion de un sistema generado."""

    estado: Literal[
        "detenida", "apagada", "levantando", "lista", "apagando", "eliminando", "error"
    ] = Field(
        description="detenida: no existe en Docker. apagada: sus contenedores existen parados, con sus datos."
    )
    url: str | None = None
    detalle: str = ""
    etapas: list[str] = Field(default_factory=list)


def _estado_aplicacion(run_id: str) -> EstadoAplicacion:
    """Estado actual de la app generada."""
    from services.despliegue import gestor

    estado = gestor.estado(run_id)
    return EstadoAplicacion(
        estado=estado.estado,
        url=estado.url,
        detalle=estado.detalle,
        etapas=estado.etapas,
    )


@router.get(
    "/runs/{run_id}/app",
    tags=["aplicacion"],
    summary="Estado de la aplicacion generada",
)
def obtener_aplicacion(run_id: str) -> EstadoAplicacion:
    """Dice si la app generada esta detenida, levantandose o lista."""
    return _estado_aplicacion(run_id)


@router.post(
    "/runs/{run_id}/app",
    tags=["aplicacion"],
    summary="Levanta la aplicacion generada para usarla",
    status_code=status.HTTP_202_ACCEPTED,
)
def levantar_aplicacion(run_id: str, demostracion: bool = False) -> EstadoAplicacion:
    """Levanta con Docker la app generada.

    Arranca vacia y sin cuentas: la primera visita crea al administrador. Con
    `demostracion=true` carga datos de ejemplo y un usuario de prueba por rol.
    Solo cuenta la primera vez: si la base ya existe, se conservan sus datos.
    Tarda lo que tarda en construirse; el avance se consulta con `GET`.
    Da error 409 si la ejecucion no tiene codigo.
    """
    from services.despliegue import gestor

    code = state_repository.get_artifact(run_id, LayerName.CODE)
    psm = state_repository.get_artifact(run_id, LayerName.PSM)
    if not code or not psm:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"La ejecucion '{run_id}' no tiene codigo generado que levantar.",
        )
    gestor.levantar(run_id, psm, code, demostracion=demostracion)
    return _estado_aplicacion(run_id)


@router.post(
    "/runs/{run_id}/app/apagar",
    tags=["aplicacion"],
    summary="Apaga la aplicacion generada sin borrarla",
    status_code=status.HTTP_202_ACCEPTED,
)
def apagar_aplicacion(run_id: str) -> EstadoAplicacion:
    """Para sus contenedores (`compose stop`). La base y sus datos se conservan: al
    volver a levantarla, arranca tal como estaba."""
    from services.despliegue import gestor

    gestor.apagar(run_id)
    return _estado_aplicacion(run_id)


@router.delete(
    "/runs/{run_id}/app",
    tags=["aplicacion"],
    summary="Elimina la aplicacion generada con sus datos",
    status_code=status.HTTP_202_ACCEPTED,
)
def eliminar_aplicacion(run_id: str) -> EstadoAplicacion:
    """Borra sus contenedores, su volumen —los datos— y sus imagenes (`compose down -v`)."""
    from services.despliegue import gestor

    gestor.eliminar(run_id)
    return _estado_aplicacion(run_id)


class EstiloDisponible(BaseModel):
    estilo: str
    descripcion: str
    plantillas: bool = Field(
        description="Si el motor de plantillas ya puede generar este estilo."
    )


class Plataforma(BaseModel):
    pila: str
    estilos: list[EstiloDisponible]


@router.get(
    "/plataforma", tags=["graph"], summary="Pila objetivo y estilos arquitectonicos"
)
def obtener_plataforma() -> Plataforma:
    """Los estilos que el agente arquitecto puede recomendar y si ya se pueden generar.

    La interfaz lo usa para avisar al usuario, antes de aprobar, si elige un estilo
    cuyas plantillas aun no existen: la ejecucion fallaria en la capa de codigo.
    """
    from schemas.layers.arquitectura import CATALOGO_ESTILOS
    from services.m2t_service import REGISTRO_PLANTILLAS

    pila = get_settings().target_stack
    return Plataforma(
        pila=pila.value,
        estilos=[
            EstiloDisponible(
                estilo=estilo.value,
                descripcion=descripcion,
                plantillas=(pila, estilo) in REGISTRO_PLANTILLAS,
            )
            for estilo, descripcion in CATALOGO_ESTILOS.items()
        ],
    )


class ModeloAsignable(BaseModel):
    """Un modelo del catalogo de la comparativa que se puede asignar a una capa."""

    nombre: str
    proveedor: str
    entrada_usd_millon: float | None = None
    salida_usd_millon: float | None = None
    disponible: bool = Field(
        description="Si el proveedor tiene clave configurada en el servidor."
    )


class CatalogoModelos(BaseModel):
    """Lo que la interfaz necesita para elegir un modelo por capa (ADR-023)."""

    modelos: list[ModeloAsignable]
    por_defecto: str = Field(
        description="Motor de las capas sin asignacion (LLM_MODEL)."
    )
    asignacion_configurada: dict[str, str] = Field(
        description="Modelo por capa configurado en el servidor (MODELOS_POR_CAPA)."
    )
    capas: list[str]


@router.get("/modelos", tags=["graph"], summary="Modelos asignables por capa")
def obtener_modelos() -> CatalogoModelos:
    """El catalogo de la comparativa, con tarifas y disponibilidad, y la asignacion vigente."""
    from services.modelos_por_capa import catalogo_para_la_interfaz

    return CatalogoModelos(**catalogo_para_la_interfaz())


@router.get("/graph", tags=["graph"], summary="Topologia del grafo compilado")
def obtener_grafo() -> Grafo:
    """El diagrama se genera del codigo, como `scripts/export_graph.py`."""
    return _grafo()


@lru_cache(maxsize=1)
def _grafo() -> Grafo:
    # Import local: compilar el grafo importa todos los agentes, y no hace falta
    # pagarlo al arrancar el servidor si nadie pide la topologia.
    from graph.pipeline import build_pipeline

    # La topologia no depende del texto de los prompts: el generico evita leer Atlas.
    grafo = build_pipeline(prompts=juego_generico()).get_graph()
    return Grafo(
        mermaid=grafo.draw_mermaid(),
        nodos=sorted(grafo.nodes),
        aristas=[
            AristaGrafo(
                origen=a.source,
                destino=a.target,
                etiqueta=str(a.data) if a.data is not None else None,
            )
            for a in grafo.edges
        ],
    )


# --------------------------------------------------------------------------
# Demostracion
# --------------------------------------------------------------------------


@router.get(
    "/demo",
    tags=["demo"],
    summary="Cliente HTML de demostracion",
    include_in_schema=False,
)
def demo() -> FileResponse:
    """Muestra una pagina HTML simple de prueba."""
    return FileResponse(DEMO_HTML, media_type="text/html; charset=utf-8")


# --------------------------------------------------------------------------
# Corpus
# --------------------------------------------------------------------------


class CasoResumen(BaseModel):
    """Caso del corpus sin su texto: lo que lista la interfaz."""

    nombre: str
    titulo: str
    descripcion: str = ""
    version_vigente: int
    actualizado: str | None = None


class ListaCasos(BaseModel):
    casos: list[CasoResumen]


class CasoDetalle(BaseModel):
    """Una version concreta de un caso, con su texto."""

    nombre: str
    titulo: str
    descripcion: str = ""
    version: int
    version_vigente: int
    requisitos: str
    hash: str
    nota: str = ""
    creado: str | None = None


class VersionCaso(BaseModel):
    version: int
    hash: str
    nota: str = ""
    creado: str | None = None


class HistorialCaso(BaseModel):
    nombre: str
    versiones: list[VersionCaso]


class PeticionCrearCaso(BaseModel):
    nombre: str = Field(
        pattern=corpus_repository.PATRON_NOMBRE.pattern,
        description="Clave estable del caso: minusculas, digitos y guion bajo.",
    )
    titulo: str = Field(min_length=1)
    descripcion: str = ""
    requisitos: str = Field(min_length=1)
    nota: str = ""


class PeticionGuardarCaso(BaseModel):
    requisitos: str = Field(min_length=1)
    version_base: int = Field(
        ge=1, description="Version sobre la que se edito; si ya no es la vigente, 409."
    )
    nota: str = ""
    titulo: str | None = None
    descripcion: str | None = None


def _caso_o_404(nombre: str, version: int | None = None) -> CasoDetalle:
    """Version del caso (la ultima si no se indica), o error 404."""
    try:
        return CasoDetalle(**corpus_repository.obtener(nombre, version))
    except corpus_repository.CasoInexistente as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get(
    "/resultados", tags=["resultados"], summary="Resultados consolidados de la tesis"
)
def obtener_resultados() -> dict[str, Any]:
    """La regresion por fase, el OE3 y la trazabilidad agregada (pagina «Resultados»).

    Lo escribe `scripts/consolidar_resultados.py` a partir de lo guardado, sin invocar a
    ningun modelo; se vuelve a correr tras cada regresion o etapa del OE3.
    """
    if not RESULTADOS_CONSOLIDADOS.is_file():
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Aun no hay resultados consolidados: corre python scripts/consolidar_resultados.py.",
        )
    return json.loads(RESULTADOS_CONSOLIDADOS.read_text(encoding="utf-8"))


@router.get("/corpus", tags=["corpus"], summary="Casos del corpus")
def listar_corpus() -> ListaCasos:
    """Lista los casos de ejemplo con su ultima version, sin el texto."""
    return ListaCasos(casos=[CasoResumen(**c) for c in corpus_repository.listar()])


@router.get("/corpus/{nombre}", tags=["corpus"], summary="Texto de un caso")
def obtener_caso(nombre: str, version: int | None = None) -> CasoDetalle:
    """La version vigente, o la indicada: las anteriores siguen disponibles."""
    return _caso_o_404(nombre, version)


@router.get(
    "/corpus/{nombre}/versiones", tags=["corpus"], summary="Historial de un caso"
)
def historial_caso(nombre: str) -> HistorialCaso:
    """Todas las versiones de un caso."""
    try:
        filas = corpus_repository.versiones(nombre)
    except corpus_repository.CasoInexistente as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return HistorialCaso(nombre=nombre, versiones=[VersionCaso(**f) for f in filas])


@router.post(
    "/corpus",
    tags=["corpus"],
    summary="Da de alta un caso",
    status_code=status.HTTP_201_CREATED,
)
def crear_caso(peticion: PeticionCrearCaso) -> CasoDetalle:
    """Crea un caso nuevo. Da error 409 si el nombre ya existe."""
    try:
        caso = corpus_repository.crear(
            peticion.nombre,
            peticion.titulo,
            peticion.requisitos,
            peticion.descripcion,
            peticion.nota,
        )
    except corpus_repository.CasoDuplicado as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return CasoDetalle(**caso)


@router.put(
    "/corpus/{nombre}", tags=["corpus"], summary="Guarda una version nueva de un caso"
)
def guardar_caso(nombre: str, peticion: PeticionGuardarCaso) -> CasoDetalle:
    """Nunca reescribe una version: el texto nuevo es la version N+1 (ADR-015).

    Si el texto no cambio, no se crea version y solo se actualizan titulo y
    descripcion, que no son entrada del pipeline.
    """
    try:
        caso = corpus_repository.guardar_version(
            nombre,
            peticion.requisitos,
            peticion.version_base,
            peticion.nota,
            peticion.titulo,
            peticion.descripcion,
        )
    except corpus_repository.CasoInexistente as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except corpus_repository.ConflictoDeVersion as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return CasoDetalle(**caso)


@router.delete(
    "/corpus/{nombre}",
    tags=["corpus"],
    summary="Elimina un caso y sus versiones",
    status_code=status.HTTP_204_NO_CONTENT,
)
def eliminar_caso(nombre: str) -> Response:
    """Las ejecuciones pasadas conservan su texto en `nl_requirements`."""
    try:
        corpus_repository.eliminar(nombre)
    except corpus_repository.CasoInexistente as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------
# Referencias congeladas
# --------------------------------------------------------------------------


class ValidacionCapa(BaseModel):
    presente: bool
    valida: bool
    error: str | None = None


class ReferenciaResumen(BaseModel):
    caso: str
    version: str
    estado: str
    capas_validas: list[str]


class ListaReferencias(BaseModel):
    referencias: list[ReferenciaResumen]


class ReferenciaDetalle(BaseModel):
    """La cadena completa de un caso, con el diagnostico de cada capa."""

    caso: str
    version: str
    estado: str
    requisitos: str | None = None
    capas: dict[str, dict[str, Any] | None]
    validacion: dict[str, ValidacionCapa]
    manifiesto: dict[str, Any] | None = None
    sinonimos: dict[str, str] = Field(default_factory=dict)
    canonicos: list[str] = Field(
        default_factory=list,
        description="Identificadores que la referencia declara; un sinonimo solo puede apuntar a uno de ellos.",
    )


class PeticionCapaReferencia(BaseModel):
    artefacto: dict[str, Any] = Field(description="Artefacto completo de la capa.")


class PeticionSinonimos(BaseModel):
    alias: dict[str, str] = Field(description="alias -> identificador canonico.")


class PeticionCongelar(BaseModel):
    redactor: str | None = Field(
        default=None, description="Modelo que redacto el borrador."
    )
    corpus: dict[str, Any] | None = Field(
        default=None, description="Caso y version del corpus."
    )


def _referencia_o_404(caso: str, version: str) -> ReferenciaDetalle:
    """Referencia del caso, o error 404."""
    try:
        return ReferenciaDetalle(**referencias_repository.leer(caso, version))
    except referencias_repository.ReferenciaInexistente as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get(
    "/referencias", tags=["referencias"], summary="Referencias congeladas por caso"
)
def listar_referencias() -> ListaReferencias:
    """Lista las referencias y las capas que ya son validas."""
    return ListaReferencias(
        referencias=[ReferenciaResumen(**r) for r in referencias_repository.listar()]
    )


@router.get(
    "/referencias/{caso}/{version}",
    tags=["referencias"],
    summary="Cadena de referencia de un caso",
)
def obtener_referencia(caso: str, version: str) -> ReferenciaDetalle:
    """Capas de la referencia y si cada una es valida."""
    return _referencia_o_404(caso, version)


@router.put(
    "/referencias/{caso}/{version}/sinonimos",
    tags=["referencias"],
    summary="Tabla de sinonimos del caso",
)
def guardar_sinonimos(
    caso: str, version: str, peticion: PeticionSinonimos
) -> ReferenciaDetalle:
    """Alias explicitos del emparejamiento por nombre canonico (ADR-016, Fase 9)."""
    try:
        referencias_repository.guardar_sinonimos(caso, peticion.alias)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return _referencia_o_404(caso, version)


@router.put(
    "/referencias/{caso}/{version}/{capa}",
    tags=["referencias"],
    summary="Guarda una capa de la referencia",
)
def guardar_capa_referencia(
    caso: str, version: str, capa: str, peticion: PeticionCapaReferencia
) -> ReferenciaDetalle:
    """El Micro-QA valida contra la referencia anterior; un rechazo es 422 con su texto.

    El archivo conserva el JSON recibido, de modo que las anotaciones de revision
    (`_clave_objeto`) sobreviven aunque el esquema no las declare.
    """
    try:
        referencias_repository.guardar_capa(
            caso, version, capa.upper(), peticion.artefacto
        )
    except referencias_repository.CapaInvalida as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except referencias_repository.FaltaLaCapaAnterior as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _referencia_o_404(caso, version)


@router.post(
    "/referencias/{caso}/{version}/congelar",
    tags=["referencias"],
    summary="Congela la referencia con el hash de cada archivo",
)
def congelar_referencia(
    caso: str, version: str, peticion: PeticionCongelar
) -> ReferenciaDetalle:
    """Una referencia incompleta no se congela: seria un patron de oro invalido."""
    try:
        referencias_repository.congelar(
            caso, version, peticion.redactor, peticion.corpus
        )
    except referencias_repository.CapaInvalida as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return _referencia_o_404(caso, version)


# --------------------------------------------------------------------------
# Prompts
# --------------------------------------------------------------------------


class PiezaCatalogo(BaseModel):
    """Una pieza del paquete y las variables que admite."""

    nombre: str
    obligatorias: list[str]
    opcionales: list[str]


class PromptResumen(BaseModel):
    agente: str
    version_activa: int
    borrador: int | None = None
    actualizado: str | None = None
    piezas: list[PiezaCatalogo]


class ListaPrompts(BaseModel):
    agentes: list[PromptResumen]


class VersionPrompt(BaseModel):
    """Una version del paquete, sin sus piezas."""

    agente: str
    version: int
    estado: Literal["borrador", "publicada"]
    hash: str
    nota: str = ""
    base: int | None = Field(
        default=None, description="Version de la que partio el borrador."
    )
    activa: bool = False
    creado: str | None = None
    actualizado: str | None = None
    publicado: str | None = None


class PromptDetalle(VersionPrompt):
    piezas: dict[str, str]


class Activacion(BaseModel):
    version: int
    fecha: str


class HistorialPrompts(BaseModel):
    agente: str
    versiones: list[VersionPrompt]
    activaciones: list[Activacion]


class PeticionBorrador(BaseModel):
    desde: int | None = Field(
        default=None,
        ge=1,
        description="Version publicada de partida; por defecto, la activa.",
    )


class PeticionGuardarBorrador(BaseModel):
    piezas: dict[str, str]
    hash_base: str = Field(
        description="Hash del borrador que se edito; si cambio, 409."
    )
    nota: str = ""


class PeticionPublicar(BaseModel):
    nota: str = Field(min_length=1, description="Que cambia y por que.")


class PeticionActivar(BaseModel):
    version: int = Field(ge=1)


class PeticionVistaPrevia(BaseModel):
    piezas: dict[str, str]
    caso: str = Field(description="Caso con entradas congeladas que aporta la entrada.")
    version_referencia: str = Field(
        default="v3", description="Version de las entradas congeladas (M6c: v3)."
    )


class VistaPreviaPrompt(BaseModel):
    system: str | None = None
    user: str | None = None
    tokens_system: int | None = None
    tokens_user: int | None = None
    codificacion: str
    errores: dict[str, str] = Field(default_factory=dict)


def _agente_o_404(agente: str) -> str:
    """Nombre oficial del agente, o error 404."""
    try:
        return prompts_repository.agente_de(agente).value
    except prompts_repository.PromptInexistente as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


def _catalogo(agente: str) -> list[PiezaCatalogo]:
    """Piezas del prompt de un agente y las variables que acepta cada una."""
    capa = prompts_repository.agente_de(agente)
    return [
        PiezaCatalogo(
            nombre=pieza,
            obligatorias=list(variables_de(capa, pieza).obligatorias),
            opcionales=list(variables_de(capa, pieza).opcionales),
        )
        for pieza in PIEZAS
    ]


def _errores_de_prompts(exc: Exception) -> HTTPException:
    """Traduce las excepciones del repositorio a su codigo HTTP."""
    if isinstance(exc, prompts_repository.PromptInexistente):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    if isinstance(
        exc,
        (
            prompts_repository.BorradorExistente,
            prompts_repository.ConflictoDeEdicion,
            prompts_repository.SinCambios,
        ),
    ):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))


_ERRORES_PROMPTS = (
    prompts_repository.PromptInexistente,
    prompts_repository.BorradorExistente,
    prompts_repository.ConflictoDeEdicion,
    ValueError,
)


@router.get("/prompts", tags=["prompts"], summary="Prompts de cada agente")
def listar_prompts() -> ListaPrompts:
    """Version activa y borrador de cada agente, con el catalogo de piezas."""
    return ListaPrompts(
        agentes=[
            PromptResumen(**fila, piezas=_catalogo(fila["agente"]))
            for fila in prompts_repository.listar()
        ]
    )


@router.get("/prompts/{agente}", tags=["prompts"], summary="Una version de los prompts")
def obtener_prompt(agente: str, version: str | None = None) -> PromptDetalle:
    """La version activa, un numero concreto o `?version=borrador`."""
    seleccion: int | str | None = version
    if version is not None and version != "borrador":
        if not version.isdigit():
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "version debe ser un numero o 'borrador'.",
            )
        seleccion = int(version)
    try:
        return PromptDetalle(
            **prompts_repository.obtener(_agente_o_404(agente), seleccion)
        )
    except _ERRORES_PROMPTS as exc:
        raise _errores_de_prompts(exc) from exc


@router.get(
    "/prompts/{agente}/versiones", tags=["prompts"], summary="Historial de un agente"
)
def historial_prompts(agente: str) -> HistorialPrompts:
    """Versiones de los prompts de un agente y cuando se uso cada una."""
    agente = _agente_o_404(agente)
    try:
        return HistorialPrompts(
            agente=agente,
            versiones=[
                VersionPrompt(**f) for f in prompts_repository.versiones(agente)
            ],
            activaciones=[
                Activacion(**a) for a in prompts_repository.activaciones(agente)
            ],
        )
    except _ERRORES_PROMPTS as exc:
        raise _errores_de_prompts(exc) from exc


@router.post(
    "/prompts/{agente}/borrador",
    tags=["prompts"],
    summary="Abre un borrador",
    status_code=status.HTTP_201_CREATED,
)
def crear_borrador_prompt(agente: str, peticion: PeticionBorrador) -> PromptDetalle:
    """Copia una version publicada; solo puede haber un borrador por agente."""
    try:
        return PromptDetalle(
            **prompts_repository.crear_borrador(_agente_o_404(agente), peticion.desde)
        )
    except _ERRORES_PROMPTS as exc:
        raise _errores_de_prompts(exc) from exc


@router.put(
    "/prompts/{agente}/borrador", tags=["prompts"], summary="Guarda el borrador"
)
def guardar_borrador_prompt(
    agente: str, peticion: PeticionGuardarBorrador
) -> PromptDetalle:
    """Valida cada pieza (sintaxis y variables); un rechazo es 422 con su motivo."""
    try:
        return PromptDetalle(
            **prompts_repository.guardar_borrador(
                _agente_o_404(agente),
                peticion.piezas,
                peticion.hash_base,
                peticion.nota,
            )
        )
    except _ERRORES_PROMPTS as exc:
        raise _errores_de_prompts(exc) from exc


@router.delete(
    "/prompts/{agente}/borrador",
    tags=["prompts"],
    summary="Descarta el borrador",
    status_code=status.HTTP_204_NO_CONTENT,
)
def descartar_borrador_prompt(agente: str) -> Response:
    """Las ejecuciones que corrieron con el borrador conservan su copia."""
    try:
        prompts_repository.descartar_borrador(_agente_o_404(agente))
    except _ERRORES_PROMPTS as exc:
        raise _errores_de_prompts(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/prompts/{agente}/publicar", tags=["prompts"], summary="Publica el borrador"
)
def publicar_prompt(agente: str, peticion: PeticionPublicar) -> PromptDetalle:
    """Congela el borrador y lo deja activo. La nota es obligatoria."""
    try:
        return PromptDetalle(
            **prompts_repository.publicar(_agente_o_404(agente), peticion.nota)
        )
    except (*_ERRORES_PROMPTS, prompts_repository.SinCambios) as exc:
        raise _errores_de_prompts(exc) from exc


@router.post(
    "/prompts/{agente}/activar",
    tags=["prompts"],
    summary="Reactiva una version publicada",
)
def activar_prompt(agente: str, peticion: PeticionActivar) -> PromptDetalle:
    """Rollback: no crea version, solo cambia cual esta activa."""
    try:
        return PromptDetalle(
            **prompts_repository.activar(_agente_o_404(agente), peticion.version)
        )
    except _ERRORES_PROMPTS as exc:
        raise _errores_de_prompts(exc) from exc


@router.post(
    "/prompts/{agente}/vista-previa",
    tags=["prompts"],
    summary="Renderiza un paquete con la entrada de un caso",
)
def vista_previa_prompt(
    agente: str, peticion: PeticionVistaPrevia
) -> VistaPreviaPrompt:
    """No guarda nada. Un paquete invalido responde 200 con los errores por pieza."""
    capa = prompts_repository.agente_de(_agente_o_404(agente))
    try:
        vista = vista_previa_prompts.generar(
            capa,
            peticion.piezas,
            peticion.caso,
            peticion.version_referencia,
        )
    except vista_previa_prompts.EntradaNoDisponible as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return VistaPreviaPrompt(**vars(vista))
