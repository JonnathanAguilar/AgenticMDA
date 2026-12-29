"""Arnes de ensayos por agente con entradas congeladas (Fases 8c y 9)."""

from __future__ import annotations

import hashlib
import json
import tempfile
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

from agents.base import LayerResult
from agents.prompts import PUBLICADA, JuegoDePrompts, Paquete
from schemas.state import LayerName, utc_now_iso

# Agentes que invocan un modelo (el PSM se deriva sin LLM, ADR-029).
AGENTES = ("REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "CODE")

REFERENCIAS = Path(__file__).resolve().parent / "referencias"


@dataclass(frozen=True)
class ConfigEnsayo:
    experimento: str
    agente: str
    modelo: str
    caso: str
    repeticion: int

    def __post_init__(self) -> None:
        if self.agente not in AGENTES:
            raise ValueError(f"Agente desconocido: {self.agente}. Validos: {AGENTES}.")


@dataclass(frozen=True)
class Entradas:
    """Lo que un caso aporta a los ensayos: el texto del corpus y las referencias."""

    caso: str
    version: str
    requisitos: str
    cim: dict[str, Any]
    pim: dict[str, Any]
    psm: dict[str, Any]
    # v3 (M6c): la lista que aprobo la corrida de la que salen las entradas.
    aprobados: dict[str, Any] | None = None

    @property
    def requisitos_aprobados(self) -> dict[str, Any]:
        """La lista que el primer paso habria aprobado: la de la referencia del CIM."""
        if self.aprobados is not None:
            return self.aprobados
        from schemas.layers.cim import requisitos_de_cim

        requisitos = requisitos_de_cim(self.cim)
        if not requisitos["requisitos_funcionales"]:
            raise ValueError(
                f"La referencia CIM de '{self.caso}' ({self.version}) no tiene requisitos "
                "funcionales: el agente CIM necesita la lista aprobada (referencias v2)."
            )
        return requisitos


class Registro(Protocol):
    def existe(self, clave: dict[str, Any]) -> bool: ...
    def guardar(self, documento: dict[str, Any]) -> bool: ...


def huella(valor: Any) -> str:
    """SHA-256 de un texto o de un JSON canonico: identifica la entrada exacta."""
    texto = valor if isinstance(valor, str) else json.dumps(valor, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def entrada_del_agente(agente: str, entradas: Entradas) -> Any:
    if agente == "CIM":
        # Aparte: la lista aprobada falla con las referencias v1, y solo debe fallar
        # cuando el ensayo es del CIM.
        return {"requisitos": entradas.requisitos, "aprobados": entradas.requisitos_aprobados}
    return {
        "REQUISITOS": entradas.requisitos,
        "PIM": entradas.cim,
        "ARQ": {"cim": entradas.cim, "pim": entradas.pim},
        "PATRONES": {"cim": entradas.cim, "pim": entradas.pim, "psm": entradas.psm},
        "CODE": {"psm": entradas.psm, "pim": entradas.pim},
    }[agente]


def invocar_agente(
    agente: str,
    entradas: Entradas,
    llm: Any,
    max_intentos: int | None,
    paquete: Paquete,
) -> LayerResult:
    """Ejecuta el agente con su funcion `generate_*` y la entrada de referencia."""
    comunes = {"llm": llm, "max_attempts": max_intentos, "prompts": paquete}
    if agente == "REQUISITOS":
        from agents.requisitos_agent import generate_requisitos

        return generate_requisitos(entradas.requisitos, **comunes)
    if agente == "CIM":
        from agents.cim_agent import generate_cim

        return generate_cim(entradas.requisitos, entradas.requisitos_aprobados, **comunes)
    if agente == "PIM":
        from agents.pim_agent import generate_pim

        return generate_pim(entradas.cim, **comunes)
    if agente == "ARQ":
        from agents.arq_agent import generate_arq

        return generate_arq(entradas.cim, entradas.pim, **comunes)
    if agente == "PATRONES":
        from agents.patrones_agent import generate_patrones

        return generate_patrones(
            entradas.cim, entradas.pim, entradas.psm.get("estilo_arquitectonico"), **comunes
        )
    from agents.code_agent import generate_code
    from services.vista_psm import psm_con_contratos

    # Las referencias son anteriores a M1: el PSM se completa con los contratos del PIM.
    return generate_code(psm_con_contratos(entradas.psm, entradas.pim, cim=entradas.cim), **comunes)


def prompts_del_experimento(
    fijadas: dict[str, int] | None = None,
) -> JuegoDePrompts:
    """Un paquete publicado por agente: el fijado o el activo. Nunca un borrador."""
    from services.prompts_repository import resolver_juego

    return resolver_juego(fijadas, permitir_borrador=False)


def _exigir_publicado(paquete: Paquete) -> None:
    if paquete.estado != PUBLICADA:
        raise ValueError(
            f"Los experimentos solo aceptan prompts publicados; {paquete.agente.value} "
            f"esta en estado '{paquete.estado}'."
        )


def conflictos_de_prompts(
    ensayos: Iterable[dict[str, Any]], prompts: JuegoDePrompts
) -> list[str]:
    """Agentes cuyos ensayos ya registrados corrieron con otros prompts."""
    conflictos = set()
    for ensayo in ensayos:
        paquete = prompts.get(LayerName(ensayo["agente"]))
        registrado = (ensayo.get("prompt") or {}).get("hash")
        if paquete is not None and registrado != paquete.hash:
            conflictos.add(ensayo["agente"])
    return sorted(conflictos)


PLANES_ACEPTACION = Path(__file__).resolve().parent / "planes_aceptacion"


def plan_congelado(caso: str) -> dict[str, Any] | None:
    """El plan de aceptacion de la ejecucion v5 aprobada del caso, si esta congelado."""
    ruta = PLANES_ACEPTACION / f"{caso}.json"
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else None


def _macro_qa(
    entradas: Entradas, code: dict[str, Any], ensayo_id: str, aceptacion: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Levanta el codigo del ensayo y lo sondea. Solo para el agente CODE."""
    from agents.qa_agent import ejecutar_macro_qa

    estado: dict[str, Any] = {"run_id": ensayo_id, "psm": entradas.psm, "pim": entradas.pim, "code": code}
    extra: dict[str, Any] = {}
    if aceptacion is not None:
        from services.aceptacion_congelada import congelados_de

        criterios = congelados_de(entradas.caso)
        if criterios is not None:
            estado["cim"] = entradas.cim
            estado["criterios_aceptacion"] = criterios.model_dump(mode="json")
            extra = {"paquete_aceptacion": aceptacion["paquete"], "llm": aceptacion["llm"]}
            # El plan de aceptacion es parte del instrumento: el mismo para todos los ensayos.
            plan = plan_congelado(entradas.caso)
            if plan is not None:
                extra["plan_previo"] = plan
    with tempfile.TemporaryDirectory(prefix="mda-ensayo-") as directorio:
        return ejecutar_macro_qa(estado, directorio_base=directorio, **extra)


def ejecutar_ensayo(
    config: ConfigEnsayo,
    entradas: Entradas,
    llm: Any,
    costear: Callable[[str, dict[str, int]], float | None] | None = None,
    macro_qa: bool = False,
    max_intentos: int | None = None,
    metadatos: dict[str, Any] | None = None,
    prompts: JuegoDePrompts | None = None,
    aceptacion: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Ejecuta un ensayo y devuelve su documento, listo para registrar."""
    from config.settings import get_settings

    ensayo_id = f"ens-{uuid.uuid4().hex[:12]}"
    limite = max_intentos or get_settings().max_self_healing_attempts
    paquete = (prompts or prompts_del_experimento())[LayerName(config.agente)]
    _exigir_publicado(paquete)
    inicio = time.perf_counter()
    documento: dict[str, Any] = {
        **asdict(config),
        "ensayo_id": ensayo_id,
        "version_entrada": entradas.version,
        "hash_entrada": huella(entrada_del_agente(config.agente, entradas)),
        "max_intentos": limite,
        "prompt": paquete.referencia(),
        "creado": utc_now_iso(),
        **(metadatos or {}),
    }

    try:
        resultado = invocar_agente(config.agente, entradas, llm, limite, paquete)
    except Exception as exc:  # noqa: BLE001
        documento.update(
            estado="error",
            error=f"{type(exc).__name__}: {exc}"[:2000],
            intentos=0,
            detalle_intentos=[],
            tokens={"input": 0, "output": 0, "total": 0},
            segundos=round(time.perf_counter() - inicio, 3),
            costo_usd=None,
            artefacto=None,
        )
        return documento

    costo = costear(config.modelo, resultado.token_usage) if costear else None
    documento.update(
        estado="valido" if resultado.is_valid else "agotado",
        intentos=resultado.attempts,
        detalle_intentos=resultado.detalle_intentos,
        tokens=dict(resultado.token_usage),
        segundos=round(time.perf_counter() - inicio, 3),
        costo_usd=costo,
        artefacto=resultado.artifact,
    )
    for intento in documento["detalle_intentos"]:
        intento["costo_usd"] = costear(config.modelo, intento["tokens"]) if costear else None

    if macro_qa and config.agente == "CODE" and resultado.artifact:
        documento["macro_qa"] = _macro_qa(entradas, resultado.artifact, ensayo_id, aceptacion)
    return documento


def matriz(
    experimento: str,
    agentes: Iterable[str],
    modelos: Iterable[str],
    casos: Iterable[str],
    repeticiones: int,
) -> list[ConfigEnsayo]:
    """Todas las configuraciones de un experimento, en un orden que reparte el riesgo."""
    agentes, modelos, casos = map(list, (agentes, modelos, casos))
    return [
        ConfigEnsayo(experimento, agente, modelo, caso, repeticion)
        for repeticion in range(1, repeticiones + 1)
        for caso in casos
        for agente in agentes
        for modelo in modelos
    ]


def ejecutar_matriz(
    configuraciones: list[ConfigEnsayo],
    cargar_entradas: Callable[[str], Entradas],
    construir_llm: Callable[[str], Any],
    registro: Registro,
    costear: Callable[[str, dict[str, int]], float | None] | None = None,
    macro_qa: bool = False,
    max_intentos: int | None = None,
    metadatos: dict[str, Any] | None = None,
    al_terminar: Callable[[dict[str, Any]], None] | None = None,
    prompts: JuegoDePrompts | None = None,
    aceptacion: dict[str, Any] | None = None,
) -> Iterator[dict[str, Any]]:
    """Ejecuta las configuraciones que falten y produce el documento de cada una."""
    prompts = prompts or prompts_del_experimento()
    entradas_por_caso: dict[str, Entradas] = {}
    motores: dict[str, Any] = {}
    for config in configuraciones:
        clave = asdict(config)
        if registro.existe(clave):
            continue
        if config.caso not in entradas_por_caso:
            entradas_por_caso[config.caso] = cargar_entradas(config.caso)
        if config.modelo not in motores:
            motores[config.modelo] = construir_llm(config.modelo)

        documento = ejecutar_ensayo(
            config,
            entradas_por_caso[config.caso],
            motores[config.modelo],
            costear=costear,
            macro_qa=macro_qa,
            max_intentos=max_intentos,
            metadatos=metadatos,
            prompts=prompts,
            aceptacion=aceptacion,
        )
        registro.guardar(documento)
        if al_terminar:
            al_terminar(documento)
        yield documento


def cargar_referencias(caso: str, version: str = "v1", raiz: Path = REFERENCIAS) -> Entradas:
    """Entradas congeladas de un caso: `referencias/<caso>/<version>/`."""
    directorio = raiz / caso / version
    if not directorio.is_dir():
        raise FileNotFoundError(
            f"No hay referencias congeladas en {directorio}. Se crean en la Fase 8b."
        )

    def leer(nombre: str) -> dict[str, Any]:
        return json.loads((directorio / f"{nombre}.json").read_text(encoding="utf-8"))

    if (directorio / "origen.json").is_file():
        # v3 (M6c): congeladas desde una corrida, con su SHA-256: no se mide con otras.
        from benchmarks.congelar_entradas import verificar

        verificar(caso, version)
    aprobados = directorio / "requisitos_aprobados.json"
    return Entradas(
        caso=caso,
        version=version,
        requisitos=(directorio / "requisitos.txt").read_text(encoding="utf-8"),
        cim=leer("cim"),
        pim=leer("pim"),
        psm=leer("psm"),
        aprobados=leer("requisitos_aprobados") if aprobados.is_file() else None,
    )
