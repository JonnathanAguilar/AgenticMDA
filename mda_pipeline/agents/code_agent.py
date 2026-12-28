"""Agente de la capa CODE: PSM -> codigo fuente ejecutable.

El esqueleto del proyecto lo genera `m2t_service` con plantillas. Los cuerpos que el PIM ya
especifica los deriva `cuerpos.py` sin IA. El modelo solo escribe los cuerpos restantes; si no queda
ninguno, la capa no gasta tokens.

Si el Micro-QA rechaza el codigo, el reintento conserva los cuerpos validos y vuelve a pedir solo
los senalados (C3).
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from dataclasses import asdict
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel

from agents.base import (
    AttemptResult,
    LayerResult,
    _acumular,
    build_repair_prompt,
    desenlace_de,
    invoke_once,
    registrar_intento,
    validate_candidate,
)
from agents.prompts import Paquete
from schemas.layers.code import CodeArtifact, CuerposDeOperaciones, contexto_code
from schemas.layers.psm import EstiloArquitectonico
from schemas.state import LayerName
from services.transformaciones.cuerpos import derivar_cuerpos
from services.m2t_service import (
    PuntoDeExtension,
    ensamblar,
    puntos_de_extension,
    render_esqueleto,
)


def _clases(psm: dict[str, Any]) -> list[dict[str, Any]]:
    """La arquitectura general que ve el modelo: los modelos, desde donde se importan y sus columnas."""
    from services.disposicion import disposicion_de
    from services.m2t_filtros import mapa_de_modelos

    disposicion = disposicion_de(psm.get("estilo_arquitectonico"))
    modelos = mapa_de_modelos(psm)
    paquete = disposicion.paquete_entidades or disposicion.paquete_orm
    return [
        {
            "clase": modelos[tabla["nombre"]]["clase"],
            "tabla": tabla["nombre"],
            "importable": f"{paquete}.{modelos[tabla['nombre']]['modulo']}",
            "repositorio": f"uow.{tabla['nombre']}" if disposicion.paquete_entidades else None,
            "columnas": [
                {"nombre": c["nombre"], "tipo_sql": c["tipo_sql"]} for c in tabla.get("columnas", [])
            ],
        }
        for tabla in psm.get("tablas", [])
    ]


def _punto(punto: PuntoDeExtension) -> dict[str, Any]:
    """Una operacion de dominio, o una politica de calculo (Strategy), como datos."""
    return {
        **asdict(punto),
        "tablas": punto.tablas_relacionadas or [punto.tabla],
    }


def huella_de_contrato(psm: dict[str, Any], punto: PuntoDeExtension) -> str:
    """Huella (SHA-256) de lo que el modelo ve para escribir un cuerpo: contrato, columnas y estilo.

    Si no cambia, el cuerpo se puede reutilizar (M6e).
    """
    datos = _punto(punto)
    tablas = set(datos["tablas"]) | {punto.tabla}
    contrato = {
        "punto": datos,
        "clases": [c for c in _clases(psm) if c["tabla"] in tablas],
        "estilo": psm.get("estilo_arquitectonico") or EstiloArquitectonico.POR_CAPAS.value,
    }
    canonico = json.dumps(contrato, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def cuerpos_heredables(psm: dict[str, Any], code: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Los cuerpos que el modelo escribio en una ejecucion, por la huella de su contrato.

    Una ejecucion nueva desde un PIM editado los reutiliza (M6e).
    """
    if not psm or not code:
        return {}
    derivacion = derivar_cuerpos(psm)
    puntos = puntos_para_el_modelo(psm, derivacion.derivadas)
    esqueleto = render_esqueleto(psm, derivadas=derivacion.derivadas)
    previos = cuerpos_previos(code, esqueleto, puntos)
    return {
        huella_de_contrato(psm, punto): previos[punto.identificador]
        for punto in puntos if punto.identificador in previos
    }


def build_user_prompt(
    psm: dict[str, Any],
    paquete: Paquete,
    derivadas: set[str] | None = None,
    solo: set[str] | None = None,
) -> str:
    """Arma la peticion de la capa de codigo: la arquitectura general y el contrato de cada operacion que el modelo debe escribir."""
    puntos = puntos_para_el_modelo(psm, derivadas)
    if solo is not None:
        # Reparacion con memoria (C3): solo las operaciones que se vuelven a pedir.
        puntos = [p for p in puntos if p.identificador in solo]
    return paquete.user(
        cantidad=len(puntos),
        clases=_clases(psm),
        puntos=[_punto(punto) for punto in puntos],
    )


def puntos_para_el_modelo(
    psm: dict[str, Any], derivadas: set[str] | None = None
) -> list[PuntoDeExtension]:
    """Los puntos de extension cuyo cuerpo tiene que escribir el modelo."""
    if derivadas is None:
        derivadas = derivar_cuerpos(psm).derivadas
    return [p for p in puntos_de_extension(psm) if p.identificador not in derivadas]


def generar_candidato(
    psm: dict[str, Any],
    feedback: str | None = None,
    intento: int = 1,
    run_id: str | None = None,
    llm: BaseChatModel | None = None,
    paquete: Paquete | None = None,
    rechazado: dict[str, Any] | None = None,
    previos: list[str] | None = None,
    heredados: dict[str, dict[str, Any]] | None = None,
) -> tuple[AttemptResult, dict[str, Any] | None]:
    """Produce un candidato de codigo en un solo intento.

    Une tres fuentes: el esqueleto de plantillas, los cuerpos derivados del PIM y los que escribe el
    modelo. El esqueleto se genera antes de llamar al proveedor: un defecto de plantillas no gasta
    tokens, y si todos los cuerpos se derivan no se llama al modelo.
    """
    derivacion = derivar_cuerpos(psm)
    esqueleto = render_esqueleto(psm, derivadas=derivacion.derivadas)
    puntos = puntos_de_extension(psm)
    estilo = psm.get("estilo_arquitectonico", EstiloArquitectonico.POR_CAPAS.value)

    def candidato_con(cuerpos_del_modelo: list[dict[str, Any]]) -> dict[str, Any]:
        archivos = ensamblar(esqueleto, derivacion.cuerpos + cuerpos_del_modelo, puntos)
        return {
            "pila": psm["pila"],
            "estilo_arquitectonico": estilo,
            "archivos": archivos,
            "cuerpos": [d.como_dict() for d in derivacion.decisiones],
        }

    del_modelo_previstos = puntos_para_el_modelo(psm, derivacion.derivadas)
    if not del_modelo_previstos:
        # Todo el comportamiento lo especifica el PIM: no hay nada que inferir.
        return AttemptResult(candidate={}, caracteres_peticion=0), candidato_con([])

    if paquete is None:
        from services.prompts_repository import paquete_activo

        paquete = paquete_activo(LayerName.CODE)

    # Reparacion con memoria (C3): que se conserva y que se vuelve a pedir.
    previos = cuerpos_previos(rechazado, esqueleto, del_modelo_previstos) if feedback else {}
    pedir, conservados = repartir_reparacion(feedback, del_modelo_previstos, previos)
    reutilizados = 0
    if not feedback and heredados:
        # M6e: el cuerpo de un contrato que no cambio se reutiliza sin llamar al modelo.
        for punto in del_modelo_previstos:
            if punto.tipo != "operacion":
                continue
            heredado = heredados.get(huella_de_contrato(psm, punto))
            if heredado is not None and punto.identificador in pedir:
                pedir.discard(punto.identificador)
                conservados.append({**heredado, "origen_pim": punto.identificador})
                reutilizados += 1
        if not pedir:
            resultado = AttemptResult(candidate={}, caracteres_peticion=0)
            resultado.regenerados = []
            resultado.conservados = reutilizados
            resultado.heredados = reutilizados
            return resultado, candidato_con(conservados)
    peticion = build_user_prompt(psm, paquete, derivacion.derivadas, solo=pedir)
    caracteres_peticion = len(peticion)
    if feedback:
        anteriores = [previos[i] for i in sorted(pedir) if i in previos]
        peticion = build_repair_prompt(
            peticion, feedback, intento, paquete,
            candidato={"cuerpos": anteriores} if anteriores else None,
            previos=previos,
        )

    resultado = invoke_once(
        schema=CuerposDeOperaciones,
        # El rol cambia con la arquitectura: por capas usa la sesion; la hexagonal, la
        # unidad de trabajo y las entidades de dominio (ADR-020).
        system_prompt=paquete.system(
            estilo=psm.get("estilo_arquitectonico") or EstiloArquitectonico.POR_CAPAS.value,
        ),
        user_prompt=peticion,
        layer=LayerName.CODE,
        paquete=paquete,
        run_id=run_id,
        attempt=intento,
        llm=llm,
    )

    resultado.caracteres_peticion = caracteres_peticion
    resultado.regenerados = sorted(pedir)
    resultado.conservados = len(conservados)
    resultado.heredados = reutilizados
    if resultado.candidate is None:
        return resultado, None

    # Los cuerpos se validan ANTES de ensamblar. Un candidato con la forma equivocada
    # —una lista de textos en lugar de objetos, por ejemplo— hacia fallar el
    # ensamblaje con un TypeError que abortaba la ejecucion entera, en lugar de
    # convertirse en un rechazo que el modelo pueda reparar (Fase 8b).
    validados, rechazo = validate_candidate(CuerposDeOperaciones, resultado.candidate)
    if validados is None:
        resultado.parsing_error = rechazo
        return resultado, None

    # Las politicas de calculo (Strategy) se inyectan igual que las operaciones. Un
    # cuerpo que el modelo escriba para una operacion ya derivada se ignora: el PIM
    # manda sobre la inferencia.
    del_modelo = [
        c for c in validados["cuerpos"]
        if c.get("origen_pim") not in derivacion.derivadas and c.get("origen_pim") in pedir
    ] + validados.get("politicas", [])
    # Lo que el rechazo no senalo vuelve tal cual estaba; si el modelo lo reescribio
    # igualmente, se ignora: la reparacion no debe romper lo que ya pasaba.
    return resultado, candidato_con(del_modelo + conservados)


def cuerpos_previos(
    rechazado: dict[str, Any] | None,
    esqueleto: dict[str, str],
    puntos: list[PuntoDeExtension],
) -> dict[str, dict[str, Any]]:
    """Los cuerpos que el modelo escribio en el candidato rechazado, por operacion, sacados del archivo de cada una."""
    if not rechazado:
        return {}
    archivos = {a["ruta"]: a.get("contenido", "") for a in rechazado.get("archivos", [])}
    origenes = {c.get("operacion"): c.get("origen") for c in rechazado.get("cuerpos", []) or []}
    previos: dict[str, dict[str, Any]] = {}
    for punto in puntos:
        if punto.tipo != "operacion" or origenes.get(punto.identificador, "llm") != "llm":
            continue
        contenido = archivos.get(punto.archivo)
        if not contenido:
            continue
        try:
            arbol = ast.parse(contenido)
        except SyntaxError:
            continue
        if not any(isinstance(n, ast.FunctionDef) and n.name == punto.nombre for n in arbol.body):
            continue
        cuerpo = [
            n for i, n in enumerate(arbol.body)
            if not isinstance(n, (ast.Import, ast.ImportFrom))
            and not (i == 0 and isinstance(n, ast.Expr) and isinstance(getattr(n, "value", None), ast.Constant))
        ]
        if not cuerpo:
            continue
        inicio = min([cuerpo[0].lineno] + [d.lineno for d in getattr(cuerpo[0], "decorator_list", [])])
        lineas = contenido.splitlines()
        base = esqueleto.get(punto.archivo, "")
        imports = [
            ast.get_source_segment(contenido, n) or ""
            for n in arbol.body
            if isinstance(n, (ast.Import, ast.ImportFrom)) and (ast.get_source_segment(contenido, n) or "") not in base
        ]
        previos[punto.identificador] = {
            "origen_pim": punto.identificador,
            "codigo": "\n".join(lineas[inicio - 1:]).strip("\n") + "\n",
            "imports": [i for i in imports if i],
        }
    return previos


_OPERACION = re.compile(r"\bOP-\d+\b")


def repartir_reparacion(
    feedback: str | None,
    puntos: list[PuntoDeExtension],
    previos: dict[str, dict[str, Any]],
) -> tuple[set[str], list[dict[str, Any]]]:
    """(operaciones a pedir, cuerpos que se conservan) para un intento.

    Sin rechazo, o si no se sabe cuales senala, se piden todas.
    """
    todas = {p.identificador for p in puntos}
    if not feedback or not previos or any(p.tipo != "operacion" for p in puntos):
        return todas, []
    senaladas = set(_OPERACION.findall(feedback)) | {p.identificador for p in puntos if p.archivo in feedback}
    senaladas &= todas
    if not senaladas:
        return todas, []
    pedir = senaladas | {i for i in todas if i not in previos}
    return pedir, [previos[i] for i in sorted(todas - pedir)]


def generate_code(
    psm: dict[str, Any],
    run_id: str | None = None,
    llm: BaseChatModel | None = None,
    max_attempts: int | None = None,
    prompts: Paquete | None = None,
) -> LayerResult:
    """Genera y valida el codigo a partir del PSM con su propio bucle, fuera del grafo."""
    if not psm or not psm.get("modelo_logico"):
        raise ValueError(
            "El PSM, con los contratos de las operaciones (modelo_logico), es obligatorio "
            "para generar el codigo."
        )

    from config.settings import get_settings

    limite = max_attempts or get_settings().max_self_healing_attempts
    contexto = contexto_code(psm)
    if prompts is None:
        from services.prompts_repository import paquete_activo

        prompts = paquete_activo(LayerName.CODE)
    resultado_capa = LayerResult(layer=LayerName.CODE)
    feedback: str | None = None
    rechazado: dict[str, Any] | None = None
    rechazos: list[str] = []

    for intento in range(1, limite + 1):
        resultado_capa.attempts = intento
        intento_actual, candidato = generar_candidato(
            psm=psm,
            feedback=feedback,
            intento=intento,
            run_id=run_id,
            llm=llm,
            paquete=prompts,
            rechazado=rechazado,
            previos=rechazos,
        )

        _acumular(resultado_capa.token_usage, intento_actual.token_usage)
        resultado_capa.elapsed += intento_actual.elapsed
        if intento_actual.raw:
            resultado_capa.raw_outputs.append(intento_actual.raw)

        if intento_actual.transport_error:
            resultado_capa.errors.append(f"[intento {intento}] {intento_actual.transport_error}")
            registrar_intento(resultado_capa, intento, intento_actual, "transporte")
            feedback = None
            continue

        artefacto, rechazo = validate_candidate(
            CodeArtifact,
            candidato,
            context=contexto,
            diagnostico=intento_actual.parsing_error,
            sin_candidato=prompts.diagnostico("sin_candidato"),
        )
        registrar_intento(
            resultado_capa, intento, intento_actual,
            desenlace_de(intento_actual, artefacto), rechazo,
        )
        if artefacto is not None:
            resultado_capa.artifact = artefacto
            return resultado_capa

        resultado_capa.errors.append(f"[intento {intento}] {rechazo}")
        feedback = rechazo
        rechazado = candidato
        if rechazo:
            rechazos.append(rechazo)

    return resultado_capa
