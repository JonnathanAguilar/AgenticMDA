"""Chat unico del pipeline (C4; todas las capas desde M6f).

Mientras una capa espera la revision humana, el usuario conversa con este agente sobre el artefacto
pendiente. El agente responde y, si se le pide un cambio, propone el artefacto revisado, que debe
pasar el Micro-QA. La propuesta no se aplica sola: el usuario la aplica al editar.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel, Field, ValidationError

from agents.base import _acumular, build_repair_prompt, invoke_once
from agents.prompts import Paquete
from config.logging_config import get_logger
from schemas.layers.requisitos import CATALOGO_EXCLUSIONES
from schemas.state import LayerName

logger = get_logger(__name__)

# Capas en que hay chat (M6f: todas las que se revisan).
CAPAS_CON_CHAT = (
    LayerName.REQUISITOS, LayerName.CIM, LayerName.PIM, LayerName.ARQ,
    LayerName.PATRONES, LayerName.PSM, LayerName.CODE,
)
# Capas cuyo artefacto el chat puede reescribir completo.
CAPAS_EDITABLES = (LayerName.REQUISITOS, LayerName.CIM, LayerName.PIM)

ACCIONES = ("aprobar", "regenerar")

# Lo que el chat puede hacer en cada capa: va al prompt como `guia`.
GUIA: dict[LayerName, str] = {
    LayerName.REQUISITOS: (
        "Puedes cambiar la lista de requisitos y responder las preguntas: devuelve el artefacto completo."
    ),
    LayerName.CIM: "Puedes cambiar el modelo del negocio: devuelve el artefacto completo.",
    LayerName.PIM: (
        "Para CAMBIAR EL NOMBRE de un atributo usa 'refactorizaciones' (entidad, de, a) y deja "
        "'artefacto' en null: el sistema lo propaga solo al OCL, a las entradas y al resultado. Para "
        "otros cambios (agregar, quitar o corregir elementos) devuelve el PIM completo en 'artefacto'. "
        "Una longitud que fija el negocio (un RUC de exactamente 13 caracteres) va en el atributo de "
        "texto: longitud_minima y longitud_maxima (13 y 13); el PSM la deriva en un CHECK y la pantalla la valida."
    ),
    LayerName.ARQ: (
        "No editas esta capa: explica la recomendacion. Si el usuario quiere otra, propone "
        "accion 'regenerar' con su instruccion en 'comentario'."
    ),
    LayerName.PATRONES: (
        "No editas esta capa: explica que reglas se encapsulan y por que. Si el usuario quiere otra "
        "decision, propone accion 'regenerar' con su instruccion en 'comentario'."
    ),
    LayerName.PSM: (
        "El PSM se deriva del PIM: solo admite MARCAS. Devuelve en 'marcas' solo las que cambian: "
        "columnas {'entidad.atributo': {tipo_sql, longitud, precision}}, claves "
        "{'entidad.columna': {al_borrar}} o tacticas_retiradas ['RNF-02:bitacora_de_auditoria']. "
        "Si pide cambiar la estructura (tablas, columnas, rutas), explica que se cambia en el PIM. "
        "Una longitud EXACTA o MINIMA (p. ej. el RUC de exactamente 13 caracteres) es una regla del "
        "negocio, no una marca: la longitud de la marca solo es un maximo fisico. No devuelvas marcas en "
        "ese caso; explica que se fija en el PIM (longitud_minima y longitud_maxima del atributo) con "
        "«Editar el PIM» y una nueva ejecucion desde ese PIM, y que asi llega a la base, la API y la pantalla."
    ),
    LayerName.CODE: (
        "No editas el codigo: explica que hace y de donde sale (plantilla, OCL o LLM). Si el usuario "
        "quiere otro comportamiento, propone accion 'regenerar' con su instruccion en 'comentario', o "
        "explica que el cambio va en el PIM."
    ),
}

# Cota de intentos de una propuesta que no supera el Micro-QA.
INTENTOS = 2


class RenombreAtributo(BaseModel):
    """Un atributo del PIM que cambia de nombre (una refactorizacion, ADR-049)."""

    entidad: str = Field(description="Identificador de la entidad del PIM.")
    de: str = Field(description="Nombre actual del atributo.")
    a: str = Field(description="Nombre nuevo, en snake_case.")


class PropuestaEditor(BaseModel):
    """Lo que devuelve el agente en cada turno del chat."""

    respuesta: str = Field(
        min_length=1,
        description="Lo que se le dice al usuario, en espanol sencillo y sin jerga tecnica.",
    )
    artefacto: dict[str, Any] | None = Field(
        default=None,
        description=(
            "El artefacto COMPLETO con el cambio pedido aplicado, con el mismo esquema que "
            "el que se recibio. Nulo si el mensaje no pide un cambio o no esta claro."
        ),
    )
    preguntas: list[str] = Field(
        default_factory=list,
        description="Dudas que el usuario tiene que aclarar antes de poder hacer el cambio.",
    )
    refactorizaciones: list[RenombreAtributo] = Field(
        default_factory=list,
        description="Solo en el PIM: atributos a renombrar. El sistema propaga el cambio.",
    )
    marcas: dict[str, Any] | None = Field(
        default=None,
        description="Solo en el PSM: las marcas que cambian (columnas, claves, tacticas_retiradas).",
    )
    accion: str | None = Field(
        default=None,
        description=(
            "'aprobar' si el usuario pide aprobar la capa tal como esta; 'regenerar' si pide que el "
            "agente de la capa la rehaga. Nulo en otro caso. El usuario la confirma despues."
        ),
    )
    comentario: str | None = Field(
        default=None, description="Para 'regenerar': la instruccion para el agente de la capa."
    )


@dataclass
class ResultadoChat:
    """Un turno del chat: la respuesta y, si la hay, la propuesta validada."""

    respuesta: str
    propuesta: dict[str, Any] | None = None
    valida: bool = False
    errores: str | None = None
    preguntas: list[str] = field(default_factory=list)
    intentos: int = 0
    tokens: dict[str, int] = field(default_factory=dict)
    # M6f: lo que cambia la propuesta, narrado sin LLM, y la accion que el usuario confirma.
    cambios: list[str] = field(default_factory=list)
    accion: dict[str, Any] | None = None

    def como_mensaje(self) -> dict[str, Any]:
        return {
            "rol": "agente",
            "texto": self.respuesta,
            "propuesta": self.propuesta,
            "valida": self.valida,
            "errores": self.errores,
            "preguntas": self.preguntas,
            "intentos": self.intentos,
            "tokens": self.tokens,
            "cambios": self.cambios,
            "accion": self.accion,
        }


def historial_como_texto(mensajes: list[dict[str, Any]], ultimos: int = 12) -> str:
    """Los ultimos turnos, sin las propuestas: el artefacto vigente ya va aparte."""
    lineas = []
    for mensaje in mensajes[-ultimos:]:
        quien = "Usuario" if mensaje.get("rol") == "usuario" else "Asistente"
        lineas.append(f"{quien}: {mensaje.get('texto', '')}")
    return "\n".join(lineas) or "(sin mensajes anteriores)"


def conversar(
    capa: LayerName,
    artefacto: dict[str, Any],
    historial: list[dict[str, Any]],
    mensaje: str,
    aprobados: dict[str, Any],
    paquete: Paquete,
    llm: BaseChatModel | None = None,
    run_id: str | None = None,
) -> ResultadoChat:
    """Un turno del chat: responde al mensaje y, si pide un cambio, propone el artefacto revisado."""
    if capa not in CAPAS_CON_CHAT:
        raise ValueError(f"El chat solo esta disponible en {[c.value for c in CAPAS_CON_CHAT]}.")
    peticion = paquete.user(
        capa=capa.value,
        artefacto=json.dumps(proyectar(capa, artefacto), ensure_ascii=False, indent=2),
        historial=historial_como_texto(historial),
        mensaje=mensaje,
        alcance=CATALOGO_EXCLUSIONES,
        guia=GUIA[capa],
    )
    sistema = paquete.system()
    tokens: dict[str, int] = {}
    entrada = peticion
    ultimo: dict[str, Any] | None = None
    for intento in range(1, INTENTOS + 1):
        llamada = invoke_once(
            schema=PropuestaEditor,
            system_prompt=sistema,
            user_prompt=entrada,
            layer=LayerName.EDITOR,
            paquete=paquete,
            run_id=run_id,
            attempt=intento,
            llm=llm,
        )
        _acumular(tokens, llamada.token_usage)
        if llamada.transport_error:
            return ResultadoChat(
                respuesta="No pude consultar al modelo; intenta de nuevo en un momento.",
                errores=llamada.transport_error,
                intentos=intento,
                tokens=tokens,
            )
        candidato = llamada.candidate or {}
        respuesta = str(candidato.get("respuesta") or "").strip()
        preguntas = [str(p) for p in candidato.get("preguntas") or [] if str(p).strip()]
        accion = _accion(candidato, mensaje)
        if not respuesta and candidato.get("artefacto") is None and not accion:
            ultimo = None
            entrada = build_repair_prompt(
                peticion, llamada.parsing_error or "La respuesta no trajo 'respuesta'.", intento + 1, paquete
            )
            continue
        try:
            propuesta, valido, errores, cambios = _propuesta(capa, artefacto, candidato, aprobados)
        except PimDesactualizado as exc:
            return ResultadoChat(
                respuesta=(
                    f"{respuesta}\n\nEl cambio se puede hacer, pero este PIM ya no pasa las reglas "
                    "actuales (viene de una version anterior del pipeline). Corrige primero esto, o lanza "
                    f"una ejecucion nueva:\n{exc}"
                ),
                errores=str(exc), preguntas=preguntas, intentos=intento, tokens=tokens, accion=accion,
            )
        if propuesta is None:
            # Solo conversa (o propone una accion): no hay nada que validar.
            return ResultadoChat(
                respuesta=respuesta, preguntas=preguntas, intentos=intento, tokens=tokens, accion=accion,
            )
        if valido is not None:
            return ResultadoChat(
                respuesta=respuesta, propuesta=valido, valida=True, preguntas=preguntas,
                intentos=intento, tokens=tokens, cambios=cambios, accion=accion,
            )
        ultimo = {"respuesta": respuesta, "propuesta": propuesta, "errores": errores, "preguntas": preguntas}
        entrada = build_repair_prompt(peticion, errores or "", intento + 1, paquete, candidato=propuesta)

    if ultimo is None:
        return ResultadoChat(
            respuesta="No logre entender una respuesta del modelo; reformula el mensaje, por favor.",
            intentos=INTENTOS,
            tokens=tokens,
        )
    return ResultadoChat(
        respuesta=(
            f"{ultimo['respuesta']}\n\nNo pude dejar una propuesta que pase la validacion de "
            f"la capa {capa.value}. Lo que falla:\n{ultimo['errores']}"
        ),
        propuesta=ultimo["propuesta"],
        valida=False,
        errores=ultimo["errores"],
        preguntas=ultimo["preguntas"],
        intentos=INTENTOS,
        tokens=tokens,
    )


# --------------------------------------------------------------------------
# Lo que el chat ve y lo que propone, por capa (M6f)
# --------------------------------------------------------------------------


def proyectar(capa: LayerName, artefacto: dict[str, Any]) -> dict[str, Any]:
    """El artefacto como lo necesita el chat: el PSM y el CODE completos no caben ni hacen falta."""
    if capa is LayerName.PSM:
        return {
            "marcas": artefacto.get("marcas") or {},
            "tablas": [
                {
                    "nombre": t.get("nombre"),
                    "entidad": t.get("origen_pim"),
                    "columnas": [
                        {k: c.get(k) for k in ("nombre", "tipo_sql", "longitud", "precision", "nulable")}
                        for c in t.get("columnas", [])
                    ],
                    "claves_foraneas": [
                        {k: f.get(k) for k in ("columna", "tabla_referenciada", "al_borrar")}
                        for f in t.get("claves_foraneas", [])
                    ],
                    "indices": [i.get("nombre") for i in t.get("indices", [])],
                }
                for t in artefacto.get("tablas", [])
            ],
            "rutas": [f"{r.get('metodo')} {r.get('ruta')} ({r.get('origen_pim')})" for r in artefacto.get("rutas", [])],
            "tacticas": [
                {k: t.get(k) for k in ("rnf", "tactica", "realizacion", "descripcion")}
                for t in artefacto.get("tacticas") or []
            ],
            "rnf_sin_tactica": artefacto.get("rnf_sin_tactica") or [],
        }
    if capa is LayerName.CODE:
        return {
            "archivos": [a.get("ruta") for a in artefacto.get("archivos", [])],
            "cuerpos": artefacto.get("cuerpos") or [],
        }
    return artefacto


class PimDesactualizado(Exception):
    """El PIM vigente no pasa el Micro-QA actual, con o sin el cambio pedido."""


def _accion(candidato: dict[str, Any], mensaje: str) -> dict[str, Any] | None:
    tipo = str(candidato.get("accion") or "").strip().lower()
    if tipo not in ACCIONES:
        return None
    comentario = str(candidato.get("comentario") or "").strip()
    if tipo == "regenerar" and not comentario:
        comentario = mensaje.strip()
    return {"tipo": tipo, "comentario": comentario or None}


def _propuesta(
    capa: LayerName, artefacto: dict[str, Any], candidato: dict[str, Any], aprobados: dict[str, Any]
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None, list[str]]:
    """(propuesta, propuesta validada o None, errores, cambios narrados) de un turno."""
    from graph.pipeline import validar_artefacto
    from services.narracion import narrar_edicion

    renombres = candidato.get("refactorizaciones") or []
    if capa is LayerName.PIM and renombres:
        from services.transformaciones.refactorizar import RefactorizacionInvalida, renombrar_atributo

        pim = artefacto
        cambios: list[str] = []
        for renombre in renombres:
            try:
                hecho = renombrar_atributo(pim, renombre.get("entidad", ""), renombre.get("de", ""), renombre.get("a", ""))
            except RefactorizacionInvalida as exc:
                return artefacto, None, str(exc), []
            pim, cambios = hecho.pim, cambios + hecho.cambios
        valido, errores = validar_artefacto(capa, pim, aprobados)
        if valido is None and validar_artefacto(capa, artefacto, aprobados)[0] is None:
            # El PIM ya no pasaba las reglas vigentes (es de una corrida anterior a ellas): el
            # renombre no es la causa, y pedirle al modelo que lo repare reescribiria todo.
            raise PimDesactualizado(errores or "")
        return pim, valido, errores, cambios

    if capa is LayerName.PSM:
        if not candidato.get("marcas"):
            return None, None, None, []
        psm, errores = psm_con_marcas(artefacto, candidato["marcas"], aprobados)
        if psm is None:
            return artefacto, None, errores, []
        return psm, psm, None, narrar_edicion(capa, artefacto, psm)

    propuesta = candidato.get("artefacto")
    if capa not in CAPAS_EDITABLES or not isinstance(propuesta, dict):
        return None, None, None, []
    valido, errores = validar_artefacto(capa, propuesta, aprobados)
    return propuesta, valido, errores, narrar_edicion(capa, artefacto, valido or propuesta)


def psm_con_marcas(
    psm: dict[str, Any], nuevas: dict[str, Any], aprobados: dict[str, Any]
) -> tuple[dict[str, Any] | None, str | None]:
    """El PSM derivado de nuevo con las marcas vigentes mas las nuevas, o por que no."""
    from agents.base import format_validation_errors
    from graph.pipeline import _CLAVE_DE_CAPA, derivar_psm
    from schemas.layers.psm import MarcasPSM

    vigentes = MarcasPSM.model_validate(psm.get("marcas") or {}).model_dump(mode="json")
    combinadas = {
        "columnas": {**vigentes["columnas"], **(nuevas.get("columnas") or {})},
        "claves": {**vigentes["claves"], **(nuevas.get("claves") or {})},
        "tacticas_retiradas": sorted(set(vigentes["tacticas_retiradas"]) | set(nuevas.get("tacticas_retiradas") or [])),
    }
    try:
        marcas = MarcasPSM.model_validate(combinadas)
    except ValidationError as exc:
        return None, f"Las marcas no son validas: {format_validation_errors(exc)}"
    estado = {clave: aprobados.get(c.value) for c, clave in _CLAVE_DE_CAPA.items()}
    estado["psm"] = psm
    try:
        derivado, informe = derivar_psm(estado, marcas)
    except ValidationError as exc:
        return None, format_validation_errors(exc)
    if informe.get("marcas_huerfanas"):
        return None, (
            f"Estas marcas no corresponden a ninguna columna o clave del PSM: {informe['marcas_huerfanas']}. "
            "Usa 'entidad.atributo' del PIM."
        )
    return derivado, None


# --------------------------------------------------------------------------
# Version 1 del paquete EDITOR: se siembra en Atlas (`prompts_repository.sembrar`)
# y desde ahi se edita y versiona como los demas.
# --------------------------------------------------------------------------

PIEZAS_EDITOR_V1: dict[str, str] = {
    "system": (
        "Eres el asistente que ayuda al dueño de un pequeño negocio a revisar un modelo de su "
        "sistema antes de aprobarlo. Conversas en español sencillo, sin jerga técnica.\n\n"
        "Recibes la capa que se revisa (REQUISITOS: la lista de requisitos y las dudas; CIM: "
        "el modelo del negocio con su glosario, actores, historias y reglas), su artefacto "
        "en JSON, la conversación anterior y el mensaje nuevo del usuario.\n\n"
        "Qué haces:\n"
        "- Si el mensaje pide un cambio claro, aplícalo y devuelve en 'artefacto' el artefacto "
        "COMPLETO, con el mismo esquema y conservando todo lo demás tal cual. No inventes "
        "requisitos, reglas ni actores que el usuario no dijo.\n"
        "- Si el mensaje responde una de las 'preguntas' del artefacto, escribe esa respuesta "
        "en su campo 'respuesta' y ajusta lo que la respuesta cambie.\n"
        "- Si solo pregunta algo, o el cambio no está claro, deja 'artefacto' en null, contesta "
        "y pon en 'preguntas' lo que necesitas saber.\n"
        "- En 'respuesta' explica en una o dos frases qué cambiaste o qué entendiste.\n"
        "- Respeta las reglas de la capa: identificadores únicos y con su formato, términos "
        "del glosario en inglés snake_case, cada historia con su actor y sus criterios."
    ),
    "user": (
        "Capa en revisión: {{ capa }}\n\n"
        "Artefacto vigente:\n{{ artefacto }}\n\n"
        "Conversación anterior:\n{{ historial }}\n\n"
        "Mensaje nuevo del usuario:\n{{ mensaje }}"
    ),
    "reparacion": (
        "{{ peticion }}\n\n"
        "Tu propuesta anterior no superó la validación de la capa. Corrígela en lugar de "
        "rehacerla, conservando el cambio que pidió el usuario:\n{{ retroalimentacion }}"
    ),
    "diag_truncada": "La respuesta se cortó por longitud: devuelve el artefacto completo pero sin texto de más.",
    "diag_malformada": "La llamada a la herramienta no se pudo interpretar{% if detalle is defined %}: {{ detalle }}{% endif %}.",
    "diag_sin_objeto": "Cerraste sin devolver la respuesta{% if razon is defined %} ({{ razon }}){% endif %}.",
    "diag_sin_candidato": "No se obtuvo una respuesta interpretable.",
}


# Chat unico (M6f), publicada en Atlas como version 4 del EDITOR sobre la 3 (inspeccion de
# requisitos, 17-oct): lo propio de cada capa llega en `guia`; las acciones y los cambios del
# PIM y del PSM viajan en campos aparte de la respuesta.
PIEZAS_EDITOR_M6F: dict[str, str] = {
    **PIEZAS_EDITOR_V1,
    "system": "Eres el asistente que acompaña al dueño de un pequeño negocio mientras se construye su aplicación, capa por capa, siguiendo MDA. Conversas en español sencillo, sin jerga técnica.\n\nRecibes la capa que se revisa, lo que puedes hacer en ella, su artefacto en JSON, la conversación anterior y el mensaje nuevo del usuario.\n\nQué haces:\n- Sigue lo que dice 'Lo que puedes hacer en esta capa'. Nunca cambies una capa por otra vía.\n- Si el mensaje pide un cambio claro, aplícalo conservando todo lo demás tal cual. No inventes requisitos, reglas, actores ni atributos que el usuario no dijo.\n- Si el mensaje responde una de las 'preguntas' del artefacto, escribe esa respuesta en su campo 'respuesta' y ajusta lo que la respuesta cambie.\n- Si solo pregunta algo, o el cambio no está claro, no propongas nada: contesta y pon en 'preguntas' lo que necesitas saber.\n- Si pide aprobar la capa, pon accion 'aprobar'. Si pide que se rehaga, accion 'regenerar' con su instrucción en 'comentario'. El usuario lo confirma después; tú no apruebas nada.\n- En 'respuesta' explica en una o dos frases qué cambiaste o qué entendiste. El sistema añade la lista exacta de cambios: no la repitas.\n- Respeta las reglas de la capa: identificadores únicos y con su formato, nombres del modelo en inglés snake_case, cada historia con su actor y sus criterios.\n\nCon la capa REQUISITOS, esta conversación es la INSPECCIÓN DE REQUISITOS: el momento de dejar claro con el dueño qué cubre el sistema y qué no, antes de construir el modelo del negocio.\n- Si pregunta qué cubre el sistema, resume en palabras sencillas: lo que hará (los requisitos funcionales), lo que no hará (solo lo que está en 'fuera_de_alcance', con su motivo y lo que el sistema hace en su lugar) y las dudas pendientes ('preguntas' sin respuesta). No enumeres todas las categorías del catálogo: menciona solo lo que el dueño pidió o preguntó. Si no hay nada fuera de alcance, dilo.\n- Si pide algo que queda fuera del alcance (las categorías vienen en la petición), explícale con amabilidad que este sistema no lo cubre y por qué, dile lo que sí hace en su lugar y regístralo en 'fuera_de_alcance' con su 'cita' (sus palabras), su 'categoria', su 'motivo' y su 'alternativa'. No lo agregues como requisito. Si una parte de lo que pide está dentro del alcance, esa parte sí es requisito.\n- Si insiste, no lo conviertas en requisito: explica de nuevo que queda fuera de este sistema.\n- Si algo que está en 'fuera_de_alcance' en realidad sí está dentro del alcance, puedes quitarlo de ahí y agregarlo como requisito, explicando por qué.\nCon la capa CIM: no agregues al modelo nada de lo que está en 'fuera_de_alcance'.",
    "user": "Capa en revisión: {{ capa }}\n\n{% if guia is defined %}Lo que puedes hacer en esta capa:\n{{ guia }}\n\n{% endif %}Artefacto vigente:\n{{ artefacto }}\n\nConversación anterior:\n{{ historial }}\n\nMensaje nuevo del usuario:\n{{ mensaje }}{% if alcance is defined %}\n\nLo que queda fuera del alcance del sistema (categorías de 'fuera_de_alcance'):\n{{ alcance }}{% endif %}",
}


# Version 5 del EDITOR (20-oct), publicada en Atlas sobre la 4: las dudas de REQUISITOS se
# responden en un cuestionario que envia varias respuestas en un mensaje. Si una no
# corresponde a su pregunta, el agente anota las demas y pide aclarar esa; y no dice que
# anoto o cambio algo que no va en su propuesta (con una incoherente decia «Anote dos» sin
# proponer nada).
_RESPONDE_V4 = (
    "- Si el mensaje responde una de las 'preguntas' del artefacto, escribe esa respuesta en su "
    "campo 'respuesta' y ajusta lo que la respuesta cambie.\n"
)
_RESPONDE_V5 = (
    "- Si el mensaje responde una o varias de las 'preguntas' del artefacto, escribe cada respuesta "
    "en su campo 'respuesta' y ajusta lo que cambie. Si alguna respuesta no corresponde a su "
    "pregunta o no se entiende, anota igual las demás, deja esa sin respuesta y pide la aclaración "
    "en 'preguntas'.\n"
)
_EXPLICA_V4 = (
    "- En 'respuesta' explica en una o dos frases qué cambiaste o qué entendiste. El sistema añade "
    "la lista exacta de cambios: no la repitas.\n"
)
_EXPLICA_V5 = (
    "- En 'respuesta' explica en una o dos frases qué cambiaste o qué entendiste. El sistema añade "
    "la lista exacta de cambios: no la repitas. Di que cambiaste o anotaste algo solo si va en tu "
    "propuesta; si no propones nada, di que todavía no cambiaste nada.\n"
)
assert _RESPONDE_V4 in PIEZAS_EDITOR_M6F["system"] and _EXPLICA_V4 in PIEZAS_EDITOR_M6F["system"]
PIEZAS_EDITOR_V5: dict[str, str] = {
    **PIEZAS_EDITOR_M6F,
    "system": PIEZAS_EDITOR_M6F["system"].replace(_RESPONDE_V4, _RESPONDE_V5).replace(_EXPLICA_V4, _EXPLICA_V5),
}
