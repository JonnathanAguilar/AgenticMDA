"""Juez LLM del OE3: correccion semantica de CIM, PIM y CODE (ADR-056).

El juez no pone una nota global. Recibe lo que la capa anterior aprobo (la entrada
congelada) y el artefacto candidato, y revisa elemento por elemento:

    cobertura   cada elemento aprobado -> cubierto | parcial | ausente | abstencion
    fidelidad   cada elemento del candidato -> trazado | inventado | contradice | abstencion

Las cifras las calcula este modulo, sin LLM:

    cobertura = (cubiertos + 0,5 * parciales) / evaluables
    fidelidad = 1 - (inventados + contradice) / evaluables del candidato
    f1        = media armonica de las dos

    CIM   aprobados: RF y RNF de la lista aprobada; candidato: historias y reglas
    PIM   aprobados: historias y reglas del CIM;   candidato: entidades, operaciones e invariantes
    CODE  solo los cuerpos de origen `llm` frente a su contrato OCL (informativo)

El juez solo evalua ensayos ya terminados: dentro del pipeline ninguna decision la toma
un LLM juez (ADR-041 sigue vigente).
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, Field

PROMPTS = Path(__file__).resolve().parent / "juez_prompts"
AGENTES_JUZGADOS = ("REQUISITOS", "CIM", "PIM", "CODE")


# --------------------------------------------------------------------------
# Esquemas del veredicto
# --------------------------------------------------------------------------


class EstadoCobertura(str, Enum):
    CUBIERTO = "cubierto"
    PARCIAL = "parcial"
    AUSENTE = "ausente"
    ABSTENCION = "abstencion"


class EstadoTraza(str, Enum):
    TRAZADO = "trazado"
    INVENTADO = "inventado"
    CONTRADICE = "contradice"
    ABSTENCION = "abstencion"


class EstadoCuerpo(str, Enum):
    CUMPLE = "cumple"
    PARCIAL = "parcial"
    NO_CUMPLE = "no_cumple"
    ABSTENCION = "abstencion"


class VeredictoCobertura(BaseModel):
    """Si el candidato cubre un elemento aprobado de la entrada."""

    identificador: str = Field(description="Identificador del elemento APROBADO, tal como aparece en la lista.")
    estado: EstadoCobertura
    evidencia: list[str] = Field(
        default_factory=list,
        description="Identificadores del CANDIDATO que lo cubren (p. ej. HU-03, RN-02, OP-05, sale).",
    )
    justificacion: str = Field(max_length=400, description="Una o dos frases.")


class VeredictoTraza(BaseModel):
    """Si un elemento del candidato se apoya en la entrada aprobada."""

    identificador: str = Field(description="Identificador del elemento del CANDIDATO, tal como aparece en la lista.")
    estado: EstadoTraza
    origen: list[str] = Field(
        default_factory=list,
        description="Identificadores de la ENTRADA aprobada en que se apoya (vacio si es inventado).",
    )
    justificacion: str = Field(max_length=400, description="Una o dos frases.")


class EstadoCoberturaTexto(str, Enum):
    """Cobertura de una oracion del texto del dueno (REQUISITOS, ADR-060)."""

    CUBIERTO = "cubierto"
    PARCIAL = "parcial"
    AUSENTE = "ausente"
    CONTEXTO = "contexto"
    ABSTENCION = "abstencion"


class VeredictoCoberturaTexto(VeredictoCobertura):
    """Si la lista de requisitos recoge lo que pide una oracion del texto."""

    estado: EstadoCoberturaTexto  # type: ignore[assignment]


class JuicioRequisitos(BaseModel):
    """Veredicto del juez sobre una lista de requisitos (ADR-060)."""

    cobertura: list[VeredictoCoberturaTexto] = Field(description="Un veredicto por cada oracion del texto.")
    fidelidad: list[VeredictoTraza] = Field(description="Un veredicto por cada RF y RNF del candidato.")


class JuicioModelo(BaseModel):
    """Veredicto del juez sobre un CIM o un PIM."""

    cobertura: list[VeredictoCobertura] = Field(description="Un veredicto por cada elemento aprobado de la lista.")
    fidelidad: list[VeredictoTraza] = Field(description="Un veredicto por cada elemento del candidato de la lista.")


class VeredictoCuerpo(BaseModel):
    identificador: str = Field(description="Operacion del PIM (OP-xx) que implementa el cuerpo.")
    estado: EstadoCuerpo
    justificacion: str = Field(max_length=400, description="Una o dos frases.")


class JuicioCodigo(BaseModel):
    """Veredicto del juez sobre los cuerpos que escribio el LLM."""

    cuerpos: list[VeredictoCuerpo] = Field(description="Un veredicto por cada cuerpo de la lista.")


# --------------------------------------------------------------------------
# Lo que se juzga: elementos y contexto por agente
# --------------------------------------------------------------------------


@dataclass
class Tarea:
    """Todo lo que el juez recibe para un artefacto, sin saber que modelo lo genero."""

    agente: str
    aprobados: list[str]  # identificadores que deben cubrirse
    candidatos: list[str]  # identificadores del candidato que deben trazarse
    entrada: dict[str, Any]
    candidato: dict[str, Any]
    extra: dict[str, Any] = field(default_factory=dict)


def _ids(elementos: list[dict[str, Any]] | None) -> list[str]:
    return [e["identificador"] for e in elementos or [] if e.get("identificador")]


def _aclaraciones(aprobados: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"identificador": p.get("identificador"), "pregunta": p.get("pregunta"), "respuesta": p.get("respuesta")}
        for p in aprobados.get("preguntas") or []
        if p.get("respuesta")
    ]


_FIN_DE_ORACION = re.compile(r"(?<=[.!?;:])\s+(?=[A-ZÁÉÍÓÚÑ¿¡0-9«\"(])")


def segmentar_texto(texto: str) -> list[dict[str, str]]:
    """El texto del dueno en oraciones numeradas T-01, T-02... (determinista, ADR-060)."""
    oraciones: list[str] = []
    for linea in texto.splitlines():
        linea = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", linea).strip()
        if linea and not linea.startswith("#"):
            oraciones += [o.strip() for o in _FIN_DE_ORACION.split(linea) if o.strip()]
    return [{"identificador": f"T-{i:02d}", "texto": o} for i, o in enumerate(oraciones, start=1)]


def tarea_requisitos(requisitos: dict[str, Any], texto: str) -> Tarea:
    oraciones = segmentar_texto(texto)
    candidato = {k: requisitos.get(k, []) for k in
                 ("requisitos_funcionales", "requisitos_no_funcionales", "preguntas", "fuera_de_alcance")}
    return Tarea(
        agente="REQUISITOS",
        aprobados=_ids(oraciones),
        candidatos=_ids(candidato["requisitos_funcionales"]) + _ids(candidato["requisitos_no_funcionales"]),
        entrada={"texto_del_negocio_por_oraciones": oraciones},
        candidato=candidato,
    )


def tarea_cim(cim: dict[str, Any], aprobados: dict[str, Any], texto: str) -> Tarea:
    entrada = {
        "texto_del_negocio": texto,
        "requisitos_funcionales": aprobados.get("requisitos_funcionales", []),
        "requisitos_no_funcionales": aprobados.get("requisitos_no_funcionales", []),
        "aclaraciones": _aclaraciones(aprobados),
        "fuera_de_alcance": aprobados.get("fuera_de_alcance", []),
    }
    candidato = {
        "actores": cim.get("actores", []),
        "glosario": cim.get("glosario", []),
        "historias_usuario": cim.get("historias_usuario", []),
        "reglas_negocio": cim.get("reglas_negocio", []),
    }
    return Tarea(
        agente="CIM",
        aprobados=_ids(entrada["requisitos_funcionales"]) + _ids(entrada["requisitos_no_funcionales"]),
        candidatos=_ids(candidato["historias_usuario"]) + _ids(candidato["reglas_negocio"]),
        entrada=entrada,
        candidato=candidato,
    )


def _invariantes(pim: dict[str, Any]) -> list[dict[str, Any]]:
    """Las invariantes con un identificador propio (INV-<entidad>-<n>), para poder trazarlas."""
    salida = []
    for entidad in pim.get("entidades", []):
        for n, inv in enumerate(entidad.get("invariantes") or [], start=1):
            salida.append({"identificador": f"INV-{entidad['identificador']}-{n}", **inv})
    return salida


def tarea_pim(pim: dict[str, Any], cim: dict[str, Any]) -> Tarea:
    entrada = {
        "actores": cim.get("actores", []),
        "glosario": cim.get("glosario", []),
        "historias_usuario": cim.get("historias_usuario", []),
        "reglas_negocio": cim.get("reglas_negocio", []),
    }
    entidades = [
        {k: v for k, v in e.items() if k != "invariantes"} for e in pim.get("entidades", [])
    ]
    candidato = {
        "entidades": entidades,
        "relaciones": pim.get("relaciones", []),
        "invariantes": _invariantes(pim),
        "operaciones": pim.get("operaciones", []),
    }
    return Tarea(
        agente="PIM",
        aprobados=_ids(entrada["historias_usuario"]) + _ids(entrada["reglas_negocio"]),
        candidatos=_ids(entidades) + _ids(candidato["operaciones"]) + _ids(candidato["invariantes"]),
        entrada=entrada,
        candidato=candidato,
    )


def _funcion(archivos: list[dict[str, Any]], nombre: str) -> str | None:
    """El codigo fuente de `def nombre` en los archivos generados."""
    for archivo in archivos:
        contenido = archivo.get("contenido") or ""
        if f"def {nombre}(" not in contenido:
            continue
        try:
            arbol = ast.parse(contenido)
        except SyntaxError:
            continue
        for nodo in ast.walk(arbol):
            if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)) and nodo.name == nombre:
                return ast.get_source_segment(contenido, nodo)
    return None


def tarea_code(code: dict[str, Any], pim: dict[str, Any]) -> Tarea | None:
    """Los cuerpos que escribio el LLM con su contrato. None si el motor derivo todos."""
    operaciones = {o["identificador"]: o for o in pim.get("operaciones", [])}
    cuerpos = []
    for decision in code.get("cuerpos", []):
        if str(decision.get("origen")) not in ("llm", "OrigenCuerpo.LLM"):
            continue
        operacion = operaciones.get(decision["operacion"])
        codigo = _funcion(code.get("archivos", []), decision["nombre"])
        if operacion is None or codigo is None:
            continue
        contrato = {k: operacion.get(k) for k in (
            "identificador", "nombre", "descripcion", "entidad_propietaria", "entradas",
            "precondiciones", "postcondiciones", "resultado", "salida")}
        cuerpos.append({"identificador": decision["operacion"], "contrato": contrato, "codigo": codigo})
    if not cuerpos:
        return None
    return Tarea(
        agente="CODE",
        aprobados=[c["identificador"] for c in cuerpos],
        candidatos=[],
        entrada={"entidades": pim.get("entidades", [])},
        candidato={"cuerpos": cuerpos},
    )


def tarea_del_ensayo(agente: str, artefacto: dict[str, Any], entradas: Any) -> Tarea | None:
    """La tarea del juez para el artefacto de un ensayo, con su entrada congelada."""
    if agente == "REQUISITOS":
        return tarea_requisitos(artefacto, entradas.requisitos)
    if agente == "CIM":
        return tarea_cim(artefacto, entradas.requisitos_aprobados, entradas.requisitos)
    if agente == "PIM":
        return tarea_pim(artefacto, entradas.cim)
    if agente == "CODE":
        return tarea_code(artefacto, entradas.pim)
    raise ValueError(f"El juez no evalua {agente}")


def tarea_de_la_ancla(agente: str, entradas: Any) -> Tarea | None:
    """La misma tarea sobre el artefacto aprobado por una persona (la entrada congelada)."""
    if agente == "REQUISITOS":
        return tarea_requisitos(entradas.requisitos_aprobados, entradas.requisitos)
    if agente == "CIM":
        return tarea_cim(entradas.cim, entradas.requisitos_aprobados, entradas.requisitos)
    if agente == "PIM":
        return tarea_pim(entradas.pim, entradas.cim)
    return None


# --------------------------------------------------------------------------
# Prompt
# --------------------------------------------------------------------------


def prompt_del_juez(agente: str) -> str:
    return (PROMPTS / f"{agente.lower()}.md").read_text(encoding="utf-8")


def huellas_de_los_prompts() -> dict[str, str]:
    """SHA-256 de cada prompt del juez: se registra con los umbrales (umbrales_v3.json)."""
    return {
        agente: hashlib.sha256(prompt_del_juez(agente).encode("utf-8")).hexdigest()
        for agente in AGENTES_JUZGADOS
    }


def _bloque(nombre: str, valor: Any) -> str:
    return f"<{nombre}>\n{json.dumps(valor, ensure_ascii=False, indent=1)}\n</{nombre}>"


def mensajes(tarea: Tarea) -> list[tuple[str, str]]:
    partes = [_bloque("entrada_aprobada", tarea.entrada), _bloque("artefacto_candidato", tarea.candidato)]
    if tarea.agente == "CODE":
        partes.append(_bloque("cuerpos_a_juzgar", tarea.aprobados))
    else:
        partes.append(_bloque("aprobados_a_cubrir", tarea.aprobados))
        partes.append(_bloque("elementos_del_candidato_a_trazar", tarea.candidatos))
    return [("system", prompt_del_juez(tarea.agente)), ("human", "\n\n".join(partes))]


# --------------------------------------------------------------------------
# Puntuacion (sin LLM)
# --------------------------------------------------------------------------

_VALOR_COBERTURA = {"cubierto": 1.0, "parcial": 0.5, "ausente": 0.0}
_VALOR_CUERPO = {"cumple": 1.0, "parcial": 0.5, "no_cumple": 0.0}


def _estado(v: dict[str, Any]) -> str:
    return str(v.get("estado", "")).split(".")[-1].lower()


def _por_id(veredictos: list[dict[str, Any]], esperados: list[str]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Los veredictos de los identificadores esperados y los que el juez no devolvio."""
    vistos = {v.get("identificador"): v for v in veredictos if v.get("identificador") in esperados}
    return vistos, [i for i in esperados if i not in vistos]


def _f1(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    return 0.0 if a + b == 0 else 2 * a * b / (a + b)


def _r(valor: float | None) -> float | None:
    return None if valor is None else round(valor, 4)


def puntuar(tarea: Tarea, juicio: dict[str, Any]) -> dict[str, Any]:
    """Cobertura, fidelidad y F1 juzgada de un veredicto. Lo que falta cuenta como abstencion."""
    if tarea.agente == "CODE":
        vistos, faltan = _por_id(juicio.get("cuerpos", []), tarea.aprobados)
        valores = [_VALOR_CUERPO[_estado(v)] for v in vistos.values() if _estado(v) in _VALOR_CUERPO]
        return {
            "cumplimiento_cuerpos": _r(sum(valores) / len(valores)) if valores else None,
            "cuerpos": len(tarea.aprobados),
            "abstenciones": len(tarea.aprobados) - len(valores),
            "sin_veredicto": faltan,
        }
    cob, falta_cob = _por_id(juicio.get("cobertura", []), tarea.aprobados)
    fid, falta_fid = _por_id(juicio.get("fidelidad", []), tarea.candidatos)
    valores = [_VALOR_COBERTURA[_estado(v)] for v in cob.values() if _estado(v) in _VALOR_COBERTURA]
    trazas = [_estado(v) for v in fid.values() if _estado(v) != "abstencion"]
    contexto = sum(1 for v in cob.values() if _estado(v) == "contexto")
    cobertura = sum(valores) / len(valores) if valores else None
    fidelidad = 1 - sum(1 for e in trazas if e in ("inventado", "contradice")) / len(trazas) if trazas else None
    return {
        "cobertura": _r(cobertura),
        "fidelidad": _r(fidelidad),
        "f1": _r(_f1(cobertura, fidelidad)),
        "aprobados": len(tarea.aprobados),
        "candidatos": len(tarea.candidatos),
        "ausentes": sorted(i for i, v in cob.items() if _estado(v) == "ausente"),
        "inventados": sorted(i for i, v in fid.items() if _estado(v) in ("inventado", "contradice")),
        "contexto": contexto,
        "abstenciones": (len(tarea.aprobados) - len(valores) - contexto) + (len(tarea.candidatos) - len(trazas)),
        "sin_veredicto": falta_cob + falta_fid,
    }


# --------------------------------------------------------------------------
# Invocacion
# --------------------------------------------------------------------------


def _parsear(respuesta: dict[str, Any], esquema: type[BaseModel]) -> dict[str, Any]:
    parsed = respuesta.get("parsed")
    if isinstance(parsed, BaseModel):
        return parsed.model_dump(mode="json")
    if isinstance(parsed, dict):
        return esquema.model_validate(parsed).model_dump(mode="json")
    raw = respuesta.get("raw")
    texto = getattr(raw, "content", raw)
    if isinstance(texto, list):
        texto = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in texto)
    return esquema.model_validate_json(str(texto)).model_dump(mode="json")


def juzgar(tarea: Tarea, llm: Any) -> tuple[dict[str, Any], dict[str, int]]:
    """Una llamada al juez. Si devuelve menos veredictos de los pedidos, se le pide una vez lo que falta."""
    from agents.base import extract_token_usage, invocar_estructurado

    esquema = {"CODE": JuicioCodigo, "REQUISITOS": JuicioRequisitos}.get(tarea.agente, JuicioModelo)
    conversacion = mensajes(tarea)
    respuesta, _ = invocar_estructurado(llm, esquema, conversacion)
    juicio = _parsear(respuesta, esquema)
    tokens = extract_token_usage(respuesta.get("raw"))
    faltan = puntuar(tarea, juicio)["sin_veredicto"]
    if faltan:
        conversacion = conversacion + [
            ("ai", json.dumps(juicio, ensure_ascii=False)),
            ("human", "Faltan veredictos para estos identificadores; devuelve el juicio COMPLETO otra vez, "
                      f"incluyendolos: {json.dumps(faltan, ensure_ascii=False)}"),
        ]
        respuesta, _ = invocar_estructurado(llm, esquema, conversacion)
        juicio = _parsear(respuesta, esquema)
        extra = extract_token_usage(respuesta.get("raw"))
        tokens = {k: tokens.get(k, 0) + extra.get(k, 0) for k in set(tokens) | set(extra)}
    return juicio, tokens


# --------------------------------------------------------------------------
# Mutaciones semanticas para la calibracion (siguen siendo artefactos validos)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class MutacionSemantica:
    identificador: str
    agente: str
    descripcion: str
    aplicar: Callable[[dict[str, Any]], dict[str, Any]]


def _quitar_historia_mas_citada(cim: dict[str, Any]) -> dict[str, Any]:
    """Quita la historia de la que dependen mas RF: la cobertura debe bajar."""
    mutado = copy.deepcopy(cim)
    citas: dict[str, int] = {}
    for rf in mutado.get("requisitos_funcionales", []):
        for hu in rf.get("historias") or []:
            citas[hu] = citas.get(hu, 0) + 1
    if not mutado.get("historias_usuario"):
        raise ValueError("sin historias")
    objetivo = max(citas, key=citas.get) if citas else mutado["historias_usuario"][0]["identificador"]
    mutado["historias_usuario"] = [h for h in mutado["historias_usuario"] if h["identificador"] != objetivo]
    return mutado


def _inventar_regla(cim: dict[str, Any]) -> dict[str, Any]:
    mutado = copy.deepcopy(cim)
    terminos = [t["identificador"] for t in mutado.get("glosario", [])][:1]
    mutado.setdefault("reglas_negocio", []).append({
        "identificador": "RN-90",
        "tipo": "restriccion",
        "enunciado": "Todo cliente que acumule cinco compras en el mes recibe un bono de puntos canjeable "
                     "por productos gratis, y los puntos caducan a los noventa dias.",
        "terminos_glosario": terminos,
    })
    return mutado


def _inventar_historia(cim: dict[str, Any]) -> dict[str, Any]:
    mutado = copy.deepcopy(cim)
    actor = (mutado.get("actores") or [{"identificador": "owner"}])[0]["identificador"]
    mutado.setdefault("historias_usuario", []).append({
        "identificador": "HU-90",
        "actor": actor,
        "necesidad": "publicar los productos en una tienda en linea y recibir pedidos con pago por tarjeta",
        "beneficio": "vender por internet a clientes de otras ciudades",
        "criterios_aceptacion": ["El pedido en linea queda pagado con tarjeta y aparece en la lista de despachos."],
        "otros_actores": [],
    })
    return mutado


def _quitar_operacion_de_creacion(pim: dict[str, Any]) -> dict[str, Any]:
    mutado = copy.deepcopy(pim)
    operaciones = mutado.get("operaciones", [])
    objetivo = next((o for o in operaciones if o.get("naturaleza") == "creacion"), operaciones[0] if operaciones else None)
    if objetivo is None:
        raise ValueError("sin operaciones")
    mutado["operaciones"] = [o for o in operaciones if o["identificador"] != objetivo["identificador"]]
    return mutado


def _inventar_entidad(pim: dict[str, Any]) -> dict[str, Any]:
    mutado = copy.deepcopy(pim)
    mutado.setdefault("entidades", []).append({
        "identificador": "loyalty_card",
        "descripcion": "Tarjeta de fidelidad del cliente con puntos acumulados por sus compras.",
        "identificador_natural": ["card_number"],
        "atributos": [
            {"nombre": "card_number", "tipo_logico": "texto", "obligatorio": True,
             "descripcion": "Numero impreso en la tarjeta.", "valores_admitidos": []},
            {"nombre": "points", "tipo_logico": "entero", "obligatorio": True,
             "descripcion": "Puntos acumulados.", "valores_admitidos": []},
        ],
        "invariantes": [],
    })
    return mutado


def _quitar_precondiciones(pim: dict[str, Any]) -> dict[str, Any]:
    """Borra las precondiciones de la operacion que mas tiene: deja reglas del CIM sin formalizar."""
    mutado = copy.deepcopy(pim)
    operaciones = mutado.get("operaciones", [])
    if not operaciones:
        raise ValueError("sin operaciones")
    objetivo = max(operaciones, key=lambda o: len(o.get("precondiciones") or []))
    if not objetivo.get("precondiciones"):
        raise ValueError("sin precondiciones")
    objetivo["precondiciones"] = []
    for entidad in mutado.get("entidades", []):
        entidad["invariantes"] = []
    return mutado


MUTACIONES: tuple[MutacionSemantica, ...] = (
    MutacionSemantica("cim-quitar-historia", "CIM", "Se quita la historia que cubre mas RF.", _quitar_historia_mas_citada),
    MutacionSemantica("cim-inventar-regla", "CIM", "Se agrega una regla de puntos que nadie pidio.", _inventar_regla),
    MutacionSemantica("cim-inventar-historia", "CIM", "Se agrega una historia de venta en linea.", _inventar_historia),
    MutacionSemantica("pim-quitar-creacion", "PIM", "Se quita la primera operacion de creacion.", _quitar_operacion_de_creacion),
    MutacionSemantica("pim-inventar-entidad", "PIM", "Se agrega una entidad de fidelidad.", _inventar_entidad),
    MutacionSemantica("pim-sin-reglas", "PIM", "Se borran precondiciones e invariantes.", _quitar_precondiciones),
)


def mutaciones_de(agente: str) -> list[MutacionSemantica]:
    return [m for m in MUTACIONES if m.agente == agente]


# El elemento que cada mutacion de invencion inyecta: el juez debe marcarlo.
INYECTADOS = {"cim-inventar-regla": "RN-90", "cim-inventar-historia": "HU-90", "pim-inventar-entidad": "loyalty_card"}


def defecto_detectado(mutacion: str, juicio: dict[str, Any], juicios_ancla: list[dict[str, Any]]) -> bool:
    """Si el juez senalo el defecto inyectado, elemento por elemento.

    Invencion: el elemento inyectado queda 'inventado' o 'contradice'. Omision: aparece un
    elemento aprobado sin cubrir (ausente o parcial) que no lo estaba en NINGUNA pasada del ancla.
    """
    if mutacion in INYECTADOS:
        estados = {v.get("identificador"): _estado(v) for v in juicio.get("fidelidad", [])}
        return estados.get(INYECTADOS[mutacion]) in ("inventado", "contradice")

    def sin_cubrir(j: dict[str, Any]) -> set[str]:
        return {v.get("identificador") for v in j.get("cobertura", []) if _estado(v) in ("ausente", "parcial")}

    previos = set().union(*(sin_cubrir(a) for a in juicios_ancla)) if juicios_ancla else set()
    return bool(sin_cubrir(juicio) - previos)


# --------------------------------------------------------------------------
# Acuerdo (calibracion)
# --------------------------------------------------------------------------

_ORDINAL = {"ausente": 0, "parcial": 1, "cubierto": 2, "no_cumple": 0, "cumple": 2,
            "inventado": 0, "contradice": 0, "trazado": 2}


def kappa_ponderada(pares: list[tuple[str, str]]) -> float | None:
    """Kappa de Cohen con pesos cuadraticos sobre etiquetas ordinales (abstenciones fuera)."""
    datos = [(_ORDINAL[a], _ORDINAL[b]) for a, b in pares if a in _ORDINAL and b in _ORDINAL]
    if not datos:
        return None
    categorias = (0, 1, 2)
    n = len(datos)
    observada = {(i, j): 0 for i in categorias for j in categorias}
    for a, b in datos:
        observada[(a, b)] += 1
    fila = {i: sum(observada[(i, j)] for j in categorias) for i in categorias}
    columna = {j: sum(observada[(i, j)] for i in categorias) for j in categorias}
    peso = {(i, j): (i - j) ** 2 / 4 for i in categorias for j in categorias}
    desacuerdo_obs = sum(peso[k] * observada[k] for k in observada) / n
    desacuerdo_esp = sum(peso[(i, j)] * fila[i] * columna[j] for i in categorias for j in categorias) / n**2
    if desacuerdo_esp == 0:
        return 1.0
    return round(1 - desacuerdo_obs / desacuerdo_esp, 4)


def spearman(x: list[float], y: list[float]) -> float | None:
    if len(x) != len(y) or len(x) < 3:
        return None

    def rangos(v: list[float]) -> list[float]:
        orden = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(orden):
            j = i
            while j + 1 < len(orden) and v[orden[j + 1]] == v[orden[i]]:
                j += 1
            for k in range(i, j + 1):
                r[orden[k]] = (i + j) / 2 + 1
            i = j + 1
        return r

    rx, ry = rangos(x), rangos(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sx = sum((a - mx) ** 2 for a in rx) ** 0.5
    sy = sum((b - my) ** 2 for b in ry) ** 0.5
    return None if sx == 0 or sy == 0 else round(cov / (sx * sy), 4)
