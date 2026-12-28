"""Piezas comunes a todos los agentes: llamar al modelo, validar y reparar.

`invoke_once` hace una llamada y deja un candidato sin validar. `validate_candidate` es el Micro-QA.
`invoke_with_repair` repite ambas hasta lograr un artefacto valido; el grafo usa las dos primeras
como nodos.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, TypeVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

from agents.prompts import Paquete
from config.logging_config import get_logger, layer_context
from config.settings import get_settings
from schemas.state import LayerName

logger = get_logger(__name__)

TEsquema = TypeVar("TEsquema", bound=BaseModel)


@dataclass
class AttemptResult:
    """Resultado de una sola llamada al modelo: el candidato sin validar, tokens, tiempo y errores."""

    # Candidato sin validar. `None` si la invocacion fallo o no devolvio nada
    # interpretable como objeto.
    candidate: dict[str, Any] | None = None
    # Texto crudo devuelto por el modelo, para la bitacora.
    raw: str = ""
    token_usage: dict[str, int] = field(
        default_factory=lambda: {"input": 0, "output": 0, "total": 0}
    )
    elapsed: float = 0.0
    # Error de transporte o de API (no de validacion de esquema).
    transport_error: str | None = None
    # Error de interpretacion reportado por el propio proveedor.
    parsing_error: str | None = None
    # Tamano de la peticion de la capa, sin el envoltorio de reparacion: la medida de
    # la proyeccion de contexto (fase C).
    caracteres_peticion: int | None = None
    # Capa CODE (C3): operaciones cuyo cuerpo se pidio en este intento y cuantos
    # cuerpos del intento anterior se conservaron sin volver a pedirlos.
    regenerados: list[str] | None = None
    conservados: int = 0
    # M6e: de los conservados, cuantos vienen de otra ejecucion (contrato sin cambios).
    heredados: int = 0
    # Metodo de salida estructurada con que respondio el proveedor (M0).
    metodo: str | None = None


@dataclass
class LayerResult:
    """Resultado de ejecutar una capa completa, con sus reparaciones."""

    layer: LayerName
    artifact: dict[str, Any] | None = None
    errors: list[str] = field(default_factory=list)
    attempts: int = 0
    token_usage: dict[str, int] = field(
        default_factory=lambda: {"input": 0, "output": 0, "total": 0}
    )
    elapsed: float = 0.0
    # Salidas crudas de cada intento, incluidas las rechazadas.
    raw_outputs: list[str] = field(default_factory=list)
    # Un registro por intento: tokens, segundos, desenlace y retroalimentacion. Es
    # lo que permite separar el costo del primer intento del costo de reparar, y
    # clasificar los rechazos, en la evaluacion empirica (Fases 8 y 9).
    detalle_intentos: list[dict[str, Any]] = field(default_factory=list)
    # Mejor de N (M3): por intento, que dio cada candidato y cual se eligio.
    seleccion: dict[str, Any] | None = None
    # El ultimo candidato rechazado cuando se agotan los intentos (M5b): el plan de
    # aceptacion rescata de el los escenarios coherentes.
    ultimo_rechazado: dict[str, Any] | None = None

    @property
    def is_valid(self) -> bool:
        return self.artifact is not None

    @property
    def repaired(self) -> bool:
        """True si el artefacto se obtuvo tras al menos una reparacion."""
        return self.is_valid and self.attempts > 1

    def summary(self) -> dict[str, Any]:
        """Resumen compacto para la bitacora y los eventos SSE."""
        return {
            "layer": self.layer.value,
            "valido": self.is_valid,
            "intentos": self.attempts,
            "reparado": self.repaired,
            "errores": len(self.errors),
            "tokens": self.token_usage,
            "segundos": round(self.elapsed, 2),
        }


def format_validation_errors(error: ValidationError, max_errors: int = 12) -> str:
    """Convierte un error de validacion en un mensaje que el modelo pueda corregir: ruta exacta del campo y motivo."""
    detalles = error.errors()
    lineas: list[str] = []
    for detalle in detalles[:max_errors]:
        ruta = ".".join(str(parte) for parte in detalle["loc"]) or "(raiz)"
        linea = f"- Campo '{ruta}': {detalle['msg']}"

        # Se incluye el valor rechazado cuando es un escalar corto. Sin el, un
        # error de patron dice que la cadena no encaja pero no cual era, de modo
        # que el modelo tiene que deducir su propio fallo. Los valores compuestos
        # se omiten porque reproducirian el artefacto entero en el mensaje.
        recibido = detalle.get("input")
        if isinstance(recibido, (str, int, float, bool)) or recibido is None:
            representacion = repr(recibido)
            if len(representacion) <= 80:
                linea += f" (recibido: {representacion})"

        lineas.append(linea)

    restantes = len(detalles) - max_errors
    if restantes > 0:
        lineas.append(f"- (y {restantes} error(es) mas del mismo tipo)")

    return "\n".join(lineas)


def extract_token_usage(message: BaseMessage | None) -> dict[str, int]:
    """Lee los tokens consumidos de la respuesta, igual para todos los proveedores.

    Si no los informa, devuelve ceros.
    """
    vacio = {"input": 0, "output": 0, "total": 0}
    if message is None:
        return vacio

    uso = getattr(message, "usage_metadata", None)
    if uso:
        entrada = int(uso.get("input_tokens", 0))
        salida = int(uso.get("output_tokens", 0))
        detalle = uso.get("input_token_details") or {}
        return _con_cache(
            {
                "input": entrada,
                "output": salida,
                "total": int(uso.get("total_tokens", entrada + salida)),
            },
            leidos=detalle.get("cache_read", 0),
            escritos=detalle.get("cache_creation", 0),
        )

    metadata = getattr(message, "response_metadata", None) or {}
    bruto = metadata.get("token_usage") or metadata.get("usage") or {}
    if bruto:
        entrada = int(bruto.get("prompt_tokens", bruto.get("input_tokens", 0)))
        salida = int(bruto.get("completion_tokens", bruto.get("output_tokens", 0)))
        detalle = bruto.get("prompt_tokens_details") or {}
        return _con_cache(
            {
                "input": entrada,
                "output": salida,
                "total": int(bruto.get("total_tokens", entrada + salida)),
            },
            leidos=detalle.get("cached_tokens", bruto.get("cache_read_input_tokens", 0)),
            escritos=bruto.get("cache_creation_input_tokens", 0),
        )

    return vacio


def _con_cache(uso: dict[str, int], leidos: Any, escritos: Any) -> dict[str, int]:
    """Agrega los tokens leidos de cache solo si el proveedor los informa."""
    if int(leidos or 0):
        uso["cache_read"] = int(leidos)
    if int(escritos or 0):
        uso["cache_creation"] = int(escritos)
    return uso


def _acumular(destino: dict[str, int], adicion: dict[str, int]) -> None:
    for clave, valor in adicion.items():
        destino[clave] = destino.get(clave, 0) + int(valor)


def registrar_intento(
    resultado: LayerResult,
    intento: int,
    llamada: AttemptResult,
    desenlace: str,
    retroalimentacion: str | None = None,
) -> None:
    """Agrega el registro de un intento a `detalle_intentos`: valido, rechazado, sin candidato o fallo de transporte."""
    resultado.detalle_intentos.append(
        {
            "intento": intento,
            "desenlace": desenlace,
            "tokens": dict(llamada.token_usage),
            "segundos": round(llamada.elapsed, 3),
            "retroalimentacion": (retroalimentacion or llamada.transport_error or "")[:4000],
        }
    )


def desenlace_de(llamada: AttemptResult, artefacto: dict[str, Any] | None) -> str:
    if llamada.transport_error:
        return "transporte"
    if artefacto is not None:
        return "valido"
    return "sin_candidato" if llamada.candidate is None else "rechazado"


def build_repair_prompt(
    user_prompt: str,
    feedback: str,
    attempt: int,
    paquete: Paquete,
    candidato: dict[str, Any] | None = None,
    previos: list[str] | None = None,
) -> str:
    """Arma el pedido de un reintento: la peticion original, los errores y, si hay, la respuesta rechazada para que el modelo conserve lo correcto."""
    retroalimentacion = con_candidato_rechazado(con_historial(feedback, previos), candidato)
    return paquete.reparacion(
        peticion=user_prompt, retroalimentacion=retroalimentacion, intento=attempt
    )


# Cuantos rechazos anteriores viajan, y cuanto de cada uno: el mas reciente es el que
# importa, y la lista completa de un PIM puede ocupar miles de caracteres.
MAX_RECHAZOS_PREVIOS = 3
MAX_CARACTERES_POR_RECHAZO = 1500


def con_historial(feedback: str, previos: list[str] | None) -> str:
    """La retroalimentacion vigente seguida de los rechazos anteriores de la capa (M3)."""
    anteriores = [p for p in (previos or []) if p and p != feedback][-MAX_RECHAZOS_PREVIOS:]
    if not anteriores:
        return feedback
    bloques = "\n\n".join(
        f"Rechazo {numero}:\n{texto[:MAX_CARACTERES_POR_RECHAZO]}"
        for numero, texto in enumerate(anteriores, start=1)
    )
    return (
        f"{feedback}\n\n"
        "Problemas que senalaron los intentos anteriores de esta capa. Los que no se "
        "repiten arriba ya estan corregidos: al corregir los de ahora, no los vuelvas a "
        f"introducir.\n{bloques}"
    )


def con_candidato_rechazado(feedback: str, candidato: dict[str, Any] | None) -> str:
    """Agrega a la retroalimentacion la respuesta rechazada, si la hay."""
    if candidato is None:
        return feedback
    return (
        f"{feedback}\n\n"
        "Esta fue tu respuesta anterior. Corrigela en lugar de rehacerla: cambia solo "
        "lo que senalan los problemas de arriba y conserva todo lo demas tal cual "
        "(identificadores, atributos, relaciones y operaciones que no se mencionan).\n"
        "```json\n" + json.dumps(candidato, ensure_ascii=False) + "\n```"
    )


_CON_SALIDA_NATIVA = ("langchain_anthropic", "langchain_openai")

# (integracion, esquema) cuyo JSON Schema el proveedor rechazo para la salida nativa.
# La prueba de humo de M0 encontro dos casos: Anthropic no compila la gramatica del
# PIM («compiled grammar is too large») y el modo estricto de OpenAI no admite los
# diccionarios libres (`dict[str, Any]`) del plan de aceptacion y del editor.
_SIN_SALIDA_NATIVA: set[tuple[str, str]] = set()


def _integracion(llm: Any) -> str:
    return type(llm).__module__.split(".")[0]


def tiene_diccionarios_libres(schema: type[BaseModel]) -> bool:
    """True si el esquema tiene un objeto de claves libres (`dict[str, Any]`), que la salida estricta no admite."""

    def libre(nodo: Any) -> bool:
        if isinstance(nodo, dict):
            if nodo.get("type") == "object" and (
                not nodo.get("properties") or nodo.get("additionalProperties") not in (None, False)
            ):
                return True
            return any(libre(valor) for valor in nodo.values())
        if isinstance(nodo, list):
            return any(libre(valor) for valor in nodo)
        return False

    return libre(schema.model_json_schema())


def metodo_de_salida(llm: Any, schema: type[BaseModel] | None = None) -> str:
    """Elige como pedir salida estructurada segun el proveedor: salida nativa o llamada a herramienta.

    Los modelos con razonamiento obligatorio rechazan forzar la herramienta.
    """
    integracion = _integracion(llm)
    if integracion not in _CON_SALIDA_NATIVA:
        return "function_calling"
    if schema is not None and (
        (integracion, schema.__name__) in _SIN_SALIDA_NATIVA or tiene_diccionarios_libres(schema)
    ):
        return "function_calling"
    return "json_schema"


def _rechaza_el_esquema(exc: Exception) -> bool:
    """True si el proveedor rechazo el esquema (error 400). No se cobra."""
    texto = str(exc).lower()
    return "400" in texto and ("schema" in texto or "grammar" in texto)


def _formato_openai(schema: type[BaseModel], estricto: bool) -> dict[str, Any]:
    """Formato de respuesta de OpenAI como diccionario y no como clase Pydantic, para que valide el Micro-QA y no el SDK."""
    from openai.lib._pydantic import to_strict_json_schema

    return {
        "type": "json_schema",
        "json_schema": {
            "name": schema.__name__,
            "schema": to_strict_json_schema(schema) if estricto else schema.model_json_schema(),
            "strict": estricto,
        },
    }


def invocar_estructurado(
    llm: Any, schema: type[BaseModel], mensajes: Any
) -> tuple[dict[str, Any], str]:
    """Llama con salida estructurada y devuelve (respuesta, metodo usado).

    Si el proveedor rechaza el esquema, repite con otro metodo.
    """
    integracion = _integracion(llm)
    metodo = metodo_de_salida(llm, schema)
    if integracion == "langchain_openai":
        metodo = "json_schema" if metodo == "json_schema" else "json_schema_no_estricto"

    def _invocar(metodo: str) -> dict[str, Any]:
        if metodo == "function_calling":
            return llm.with_structured_output(
                schema, include_raw=True, method="function_calling"
            ).invoke(mensajes)
        if integracion == "langchain_openai":
            # Sin `with_structured_output`: la respuesta cruda basta, porque el
            # candidato se extrae de ella y lo valida el Micro-QA.
            formato = _formato_openai(schema, estricto=metodo == "json_schema")
            cruda = llm.bind(response_format=formato).invoke(mensajes)
            return {"raw": cruda, "parsed": None, "parsing_error": None}
        return llm.with_structured_output(
            schema, include_raw=True, method="json_schema"
        ).invoke(mensajes)

    try:
        return _invocar(metodo), metodo
    except Exception as exc:  # noqa: BLE001
        if metodo != "json_schema" or not _rechaza_el_esquema(exc):
            raise
        _SIN_SALIDA_NATIVA.add((integracion, schema.__name__))
        alternativo = (
            "json_schema_no_estricto" if integracion == "langchain_openai" else "function_calling"
        )
        logger.warning(
            "%s no acepta el esquema %s en su salida nativa estricta; se usa %s: %s",
            integracion,
            schema.__name__,
            alternativo,
            str(exc)[:300],
        )
        return _invocar(alternativo), alternativo


def texto_de(cruda: BaseMessage | None) -> str:
    """Texto de la respuesta, venga como cadena o como lista de bloques."""
    contenido = getattr(cruda, "content", None)
    if isinstance(contenido, str):
        return contenido
    if isinstance(contenido, list):
        return "".join(
            bloque if isinstance(bloque, str) else str(bloque.get("text") or "")
            for bloque in contenido
            if isinstance(bloque, str) or (isinstance(bloque, dict) and bloque.get("type") == "text")
        )
    return ""


def _extraer_candidato(cruda: BaseMessage | None) -> dict[str, Any] | None:
    """Saca el objeto sin validar de la respuesta: de los argumentos de la herramienta o, si no hay, del texto."""
    if cruda is None:
        return None

    llamadas = getattr(cruda, "tool_calls", None)
    if llamadas:
        argumentos = llamadas[0].get("args")
        if isinstance(argumentos, dict):
            return argumentos

    # M5b: deepseek-flash a veces cierra el objeto de la herramienta y sigue escribiendo
    # («Extra data» al interpretar): 12 veces en los registros de M5 a M5b4, y cada una
    # gastaba un intento. Si el primer objeto esta completo se usa; el Micro-QA lo valida.
    for malformada in getattr(cruda, "invalid_tool_calls", None) or []:
        argumentos = malformada.get("args")
        if isinstance(argumentos, str) and argumentos.strip():
            try:
                primero, _ = json.JSONDecoder().raw_decode(argumentos.strip())
            except json.JSONDecodeError:
                continue
            if isinstance(primero, dict):
                return primero

    contenido = texto_de(cruda).strip()
    if contenido:
        try:
            interpretado = json.loads(contenido)
        except json.JSONDecodeError:
            return None
        if isinstance(interpretado, dict):
            return interpretado

    return None


def invoke_once(
    schema: type[TEsquema],
    system_prompt: str,
    user_prompt: str,
    layer: LayerName,
    paquete: Paquete,
    run_id: str | None = None,
    attempt: int = 1,
    llm: BaseChatModel | None = None,
) -> AttemptResult:
    """Una sola llamada al modelo: genera un candidato y no lo valida.

    Es el unico punto donde se habla con el modelo, asi el consumo se mide siempre igual.
    """
    if llm is None:
        # Import local: evita que este modulo dependa de la factory al
        # importarse, lo que permite probarlo con un motor inyectado.
        from config.llm_factory import get_llm

        llm = get_llm()

    contexto = layer_context(run_id, layer.value, attempt)
    mensajes = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]

    logger.info("Invocando capa %s (intento %d)", layer.value, attempt, extra=contexto)
    inicio = time.perf_counter()

    try:
        respuesta, metodo = invocar_estructurado(llm, schema, mensajes)
    except Exception as exc:  # noqa: BLE001
        diagnostico = _diagnosticar_excepcion(exc, paquete)
        if diagnostico is not None:
            # La integracion lanza en lugar de devolver la respuesta cruda: no es un
            # fallo de transporte, es una respuesta truncada o sin el objeto pedido.
            logger.warning("Capa %s: %s", layer.value, diagnostico, extra=contexto)
            return AttemptResult(
                elapsed=time.perf_counter() - inicio, parsing_error=diagnostico
            )
        mensaje = f"Fallo al invocar el modelo: {type(exc).__name__}: {exc}"
        logger.error(mensaje, extra=contexto)
        return AttemptResult(
            elapsed=time.perf_counter() - inicio, transport_error=mensaje
        )

    # Con include_raw=True la respuesta trae la salida cruda, el objeto que el
    # proveedor logro interpretar y el error de interpretacion si lo hubo.
    cruda: BaseMessage | None = respuesta.get("raw")
    parseado = respuesta.get("parsed")
    error_parseo = respuesta.get("parsing_error")

    # El candidato se extrae de la salida cruda y no de `parsed`, porque `parsed`
    # ya paso por la validacion del proveedor: usarlo haria que el Micro-QA no
    # pudiera ver nunca un artefacto invalido, que es justamente lo que debe
    # detectar. Se recurre a `parsed` solo si la extraccion no da nada.
    candidato = _extraer_candidato(cruda)
    if candidato is None and parseado is not None:
        # Con el esquema como diccionario (OpenAI) la integracion devuelve un dict.
        candidato = parseado if isinstance(parseado, dict) else parseado.model_dump(mode="json")

    # Con tool calling `content` viene vacio, asi que la evidencia de lo que el
    # modelo produjo se reconstruye serializando el candidato.
    contenido = texto_de(cruda)
    if not contenido.strip() and candidato is not None:
        contenido = json.dumps(candidato, ensure_ascii=False)

    diagnostico = None if error_parseo is None else str(error_parseo)
    if candidato is None:
        # Sin candidato el Micro-QA solo podria decir "salida no interpretable",
        # que no le dice nada al modelo sobre como corregir. Se diagnostica aqui,
        # donde estan disponibles la razon de cierre y las llamadas malformadas.
        diagnostico = (
            _diagnosticar_salida_vacia(cruda, paquete)
            or diagnostico
            or paquete.diagnostico("sin_candidato")
        )

    return AttemptResult(
        candidate=candidato,
        raw=contenido,
        token_usage=extract_token_usage(cruda),
        elapsed=time.perf_counter() - inicio,
        parsing_error=diagnostico,
        metodo=metodo,
    )


def _diagnosticar_excepcion(exc: Exception, paquete: Paquete) -> str | None:
    """Explica errores del modelo que no son de red: salida cortada, o respuesta sin llamar a la herramienta del esquema."""
    nombre = type(exc).__name__
    if nombre == "LengthFinishReasonError":
        return paquete.diagnostico("truncada")
    if nombre == "OutputParserException":
        return paquete.diagnostico("sin_objeto", razon="la respuesta no uso la herramienta del esquema")
    return None


def _diagnosticar_salida_vacia(cruda: BaseMessage | None, paquete: Paquete) -> str | None:
    """Explica por que no hubo candidato.

    El caso clave es la salida cortada: se le avisa al modelo para que responda mas corto.
    """
    if cruda is None:
        return None

    # OpenAI (Chat Completions) y DeepSeek informan `finish_reason`; Anthropic,
    # `stop_reason`; la Responses API de OpenAI, `incomplete_details.reason`.
    metadatos = getattr(cruda, "response_metadata", None) or {}
    incompleta = (metadatos.get("incomplete_details") or {}).get("reason")
    razon = metadatos.get("finish_reason") or metadatos.get("stop_reason") or incompleta
    if razon in ("length", "max_tokens", "max_output_tokens"):
        return paquete.diagnostico("truncada")

    malformadas = getattr(cruda, "invalid_tool_calls", None) or []
    if malformadas:
        detalle = malformadas[0].get("error") or "argumentos malformados"
        return paquete.diagnostico("malformada", detalle=detalle)

    if razon:
        return paquete.diagnostico("sin_objeto", razon=razon)
    return None


# Solo se alcanza si un llamador valida un candidato ausente sin diagnostico ni
# paquete; los agentes siempre pasan el `diag_sin_candidato` de su paquete.
_SIN_CANDIDATO = "No se obtuvo ningun objeto interpretable de la respuesta."


def validate_candidate(
    schema: type[TEsquema],
    candidate: dict[str, Any] | None,
    context: dict[str, Any] | None = None,
    diagnostico: str | None = None,
    sin_candidato: str | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Micro-QA: valida un candidato y devuelve (artefacto, retroalimentacion).

    Funcion pura, sin red: la usan el nodo del grafo y `invoke_with_repair`, para validar siempre
    igual.
    """
    if candidate is None:
        # El diagnostico de `invoke_once` es mas util que el mensaje genérico
        # cuando existe: distingue un truncamiento de una respuesta malformada, y
        # solo el primero es reparable por el modelo.
        return None, diagnostico or sin_candidato or _SIN_CANDIDATO
    try:
        validado = schema.model_validate(candidate, context=context)
        return validado.model_dump(mode="json"), None
    except ValidationError as exc:
        return None, format_validation_errors(exc)


def invoke_with_repair(
    schema: type[TEsquema],
    system_prompt: str,
    user_prompt: str,
    layer: LayerName,
    paquete: Paquete,
    run_id: str | None = None,
    llm: BaseChatModel | None = None,
    max_attempts: int | None = None,
    context: dict[str, Any] | None = None,
    candidatos: int = 1,
    puntuar: Any | None = None,
) -> LayerResult:
    """Llama al modelo y repara hasta lograr un artefacto valido o agotar los intentos.

    Usa las mismas dos piezas que el grafo, pero sin grafo.
    """
    limite = max_attempts or get_settings().max_self_healing_attempts
    resultado = LayerResult(layer=layer)
    feedback: str | None = None
    # La respuesta que el Micro-QA rechazo: el siguiente intento la corrige (ADR-028).
    rechazado: dict[str, Any] | None = None
    # Los rechazos anteriores de la capa, para que la reparacion no oscile (M3, D13).
    rechazos: list[str] = []
    inicio = time.perf_counter()

    def validar(llamada: AttemptResult) -> tuple[dict[str, Any] | None, str | None]:
        return validate_candidate(
            schema,
            llamada.candidate,
            context=context,
            diagnostico=llamada.parsing_error,
            sin_candidato=paquete.diagnostico("sin_candidato"),
        )

    for intento in range(1, limite + 1):
        resultado.attempts = intento
        contexto = layer_context(run_id, layer.value, intento)
        entrada = (
            user_prompt
            if feedback is None
            else build_repair_prompt(
                user_prompt, feedback, intento, paquete, candidato=rechazado, previos=rechazos
            )
        )

        def invocar(motor: Any, _indice: int = 0) -> AttemptResult:
            return invoke_once(
                schema=schema,
                system_prompt=system_prompt,
                user_prompt=entrada,
                layer=layer,
                paquete=paquete,
                run_id=run_id,
                attempt=intento,
                llm=motor,
            )

        if candidatos > 1:
            from agents.seleccion import mejor_de_n

            if llm is None:
                from config.llm_factory import get_llm

                llm = get_llm()
            intento_actual, ronda, elegido = mejor_de_n(
                candidatos, invocar, validar, llm, get_settings().temperatura_candidatos, puntuar
            )
            resultado.seleccion = resultado.seleccion or {"rondas": []}
            resultado.seleccion["rondas"].append(
                {"intento": intento, "candidatos": [c.resumen() for c in ronda], "elegido": elegido.indice}
            )
        else:
            intento_actual = invocar(llm)

        _acumular(resultado.token_usage, intento_actual.token_usage)
        if intento_actual.raw:
            resultado.raw_outputs.append(intento_actual.raw)

        if intento_actual.transport_error:
            # Fallo de red o de API, no de validacion: se reintenta sin
            # retroalimentacion porque el modelo no produjo nada que corregir.
            resultado.errors.append(intento_actual.transport_error)
            registrar_intento(resultado, intento, intento_actual, "transporte")
            feedback = None
            rechazado = None
            continue

        artefacto, feedback = validar(intento_actual)
        registrar_intento(
            resultado, intento, intento_actual, desenlace_de(intento_actual, artefacto), feedback
        )

        if artefacto is not None:
            resultado.artifact = artefacto
            resultado.elapsed = time.perf_counter() - inicio
            logger.info(
                "Capa %s valida en el intento %d (tokens: %d)",
                layer.value,
                intento,
                resultado.token_usage["total"],
                extra=contexto,
            )
            return resultado

        rechazado = intento_actual.candidate
        if feedback:
            rechazos.append(feedback)
        resultado.errors.append(f"[intento {intento}] {feedback}")
        logger.warning(
            "Capa %s rechazada por el Micro-QA en el intento %d:\n%s",
            layer.value,
            intento,
            feedback,
            extra=contexto,
        )

    resultado.elapsed = time.perf_counter() - inicio
    resultado.ultimo_rechazado = rechazado
    logger.error(
        "Capa %s agoto los %d intentos de reparacion",
        layer.value,
        limite,
        extra=layer_context(run_id, layer.value, limite),
    )
    return resultado
