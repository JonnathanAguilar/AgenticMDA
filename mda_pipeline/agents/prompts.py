"""Los prompts de los agentes como datos versionados (viven en MongoDB, ADR-018).

Define que piezas tiene un paquete de prompts, que variables acepta cada una, como se valida y como
se rellena. No usa la red: guardar y leer versiones lo hace `services/prompts_repository.py`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from jinja2 import StrictUndefined, TemplateSyntaxError, meta
from jinja2.sandbox import SandboxedEnvironment

from schemas.state import LayerName

# Agentes con prompts: las capas que invocan a un modelo. El PSM no tiene desde R2-F2:
# se deriva del PIM sin LLM (ADR-029). DOCKER tiene desde R2-F3b: su agente traduce los
# criterios de aceptacion a escenarios ejecutables (ADR-031).
AGENTES: tuple[LayerName, ...] = (
    LayerName.REQUISITOS,
    LayerName.CIM,
    LayerName.PIM,
    LayerName.ARQ,
    LayerName.PATRONES,
    LayerName.CODE,
    LayerName.DOCKER,
    # El chat de refinamiento de REQUISITOS y CIM (C4): no es una capa del grafo.
    LayerName.EDITOR,
)

PIEZAS: tuple[str, ...] = (
    "system",
    "user",
    "reparacion",
    "diag_truncada",
    "diag_malformada",
    "diag_sin_objeto",
    "diag_sin_candidato",
)

# Variables de la peticion de cada agente. Todas obligatorias: una peticion que no
# incluya su entrada no puede producir nada trazable.
_VARIABLES_USER: dict[LayerName, tuple[str, ...]] = {
    LayerName.REQUISITOS: ("requisitos",),
    # El texto del negocio (con las aclaraciones) y la lista aprobada (ADR-027).
    LayerName.CIM: ("requisitos", "aprobados"),
    LayerName.PIM: ("cim",),
    LayerName.ARQ: ("catalogo", "tamano", "cim", "pim"),
    LayerName.PATRONES: ("estilo", "patrones_estilo", "reglas", "operaciones"),
    # Listas, no texto: la plantilla describe cada clase y cada operacion.
    LayerName.CODE: ("cantidad", "clases", "puntos"),
    # Las historias con sus criterios, las operaciones, las entidades y las que ya
    # tienen filas sembradas (R2-F3b).
    LayerName.DOCKER: ("historias", "operaciones", "entidades", "existentes"),
    # La capa en revision, su artefacto pendiente, la conversacion y el mensaje (C4).
    LayerName.EDITOR: ("capa", "artefacto", "historial", "mensaje"),
}


# Variables opcionales de la peticion: las que una version nueva agrega sin invalidar
# las versiones anteriores que no las usan.
_OPCIONALES_USER: dict[LayerName, tuple[str, ...]] = {
    # R2-F3b: los requisitos e historias, para citar donde el negocio dice que una regla varia.
    LayerName.PATRONES: ("requisitos",),
    # El catalogo de lo que queda fuera de alcance, desde el esquema de REQUISITOS: el
    # chat recibe el artefacto como JSON libre y no ve las descripciones del esquema.
    LayerName.EDITOR: ("alcance", "guia"),
    # M5b: la fecha de hoy en la zona horaria del negocio. Sin ella, el plan de aceptacion
    # inventaba fechas (2024) y consultaba «el resumen de hoy» de otro dia.
    LayerName.DOCKER: ("hoy",),
}


@dataclass(frozen=True)
class Variables:
    """Variables que una pieza puede usar: las obligatorias y las opcionales."""

    obligatorias: tuple[str, ...] = ()
    opcionales: tuple[str, ...] = ()

    @property
    def admitidas(self) -> tuple[str, ...]:
        return self.obligatorias + self.opcionales


def variables_de(agente: LayerName, pieza: str) -> Variables:
    """Contrato de variables de una pieza. Es lo que se valida al guardar."""
    if pieza == "user":
        return Variables(
            obligatorias=_VARIABLES_USER[agente], opcionales=_OPCIONALES_USER.get(agente, ())
        )
    if pieza == "reparacion":
        return Variables(obligatorias=("peticion", "retroalimentacion"), opcionales=("intento",))
    if pieza == "system" and agente is LayerName.CODE:
        # El rol del agente de codigo cambia con la arquitectura elegida (ADR-020):
        # por capas usa la sesion del ORM; la hexagonal, la unidad de trabajo.
        return Variables(opcionales=("estilo",))
    if pieza == "diag_malformada":
        return Variables(opcionales=("detalle",))
    if pieza == "diag_sin_objeto":
        return Variables(opcionales=("razon",))
    if pieza in PIEZAS:
        return Variables()
    raise KeyError(f"Pieza desconocida: {pieza!r}. Validas: {PIEZAS}.")


class PromptInvalido(ValueError):
    """Una o mas piezas no compilan o usan mal sus variables.

    `errores` dice el motivo de cada pieza.
    """

    def __init__(self, errores: dict[str, str]) -> None:
        detalle = "; ".join(f"{pieza}: {mensaje}" for pieza, mensaje in errores.items())
        super().__init__(f"Prompt invalido. {detalle}")
        self.errores = errores


_ENTORNO = SandboxedEnvironment(
    undefined=StrictUndefined,
    autoescape=False,
    keep_trailing_newline=False,
)


# --------------------------------------------------------------------------
# Utilidades puras
# --------------------------------------------------------------------------


def normalizar(texto: str) -> str:
    """Unifica saltos de linea y quita blancos en los extremos, para que el mismo texto tenga siempre el mismo hash."""
    return texto.replace("\r\n", "\n").replace("\r", "\n").strip()


def normalizar_piezas(piezas: dict[str, str]) -> dict[str, str]:
    return {pieza: normalizar(piezas.get(pieza, "")) for pieza in PIEZAS}


def calcular_hash(piezas: dict[str, str]) -> str:
    """SHA-256 del paquete: identifica el texto exacto con que corrio una ejecucion."""
    canonico = json.dumps(normalizar_piezas(piezas), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def validar_piezas(agente: LayerName, piezas: dict[str, str]) -> dict[str, str]:
    """Normaliza y valida un paquete: cada pieza debe compilar, no estar vacia, usar sus variables obligatorias y ninguna desconocida."""
    desconocidas = sorted(set(piezas) - set(PIEZAS))
    errores: dict[str, str] = {}
    if desconocidas:
        errores["_"] = f"piezas desconocidas: {desconocidas}"

    normalizadas = normalizar_piezas(piezas)
    for pieza, texto in normalizadas.items():
        if not texto:
            errores[pieza] = "la pieza no puede estar vacia"
            continue
        try:
            usadas = meta.find_undeclared_variables(_ENTORNO.parse(texto))
        except TemplateSyntaxError as exc:
            errores[pieza] = f"sintaxis de plantilla invalida en la linea {exc.lineno}: {exc.message}"
            continue
        contrato = variables_de(agente, pieza)
        faltan = sorted(set(contrato.obligatorias) - usadas)
        sobran = sorted(usadas - set(contrato.admitidas))
        problemas = []
        if faltan:
            problemas.append(f"faltan las variables obligatorias {faltan}")
        if sobran:
            permitidas = list(contrato.admitidas) or "ninguna"
            problemas.append(f"usa variables desconocidas {sobran} (permitidas: {permitidas})")
        if problemas:
            errores[pieza] = "; ".join(problemas)

    if errores:
        raise PromptInvalido(errores)
    return normalizadas


def renderizar(texto: str, **variables: Any) -> str:
    return _ENTORNO.from_string(texto).render(**variables)


# --------------------------------------------------------------------------
# Paquete resuelto
# --------------------------------------------------------------------------

BORRADOR = "borrador"
PUBLICADA = "publicada"
GENERICO = "generico"


@dataclass(frozen=True)
class Paquete:
    """Los prompts de un agente en una version concreta, listos para usar.

    Los agentes solo conocen este objeto, no saben de Mongo ni de versiones. Una ejecucion lo fija
    al empezar, asi publicar otra version no la cambia.
    """

    agente: LayerName
    piezas: dict[str, str] = field(repr=False)
    version: int | None = None
    estado: str = PUBLICADA
    hash: str = ""

    def __post_init__(self) -> None:
        if not self.hash:
            object.__setattr__(self, "hash", calcular_hash(self.piezas))

    # --- renderizado ------------------------------------------------------

    def system(self, **variables: Any) -> str:
        return renderizar(self.piezas["system"], **variables)

    def user(self, **variables: Any) -> str:
        return renderizar(self.piezas["user"], **variables)

    def reparacion(self, peticion: str, retroalimentacion: str, intento: int) -> str:
        return renderizar(
            self.piezas["reparacion"],
            peticion=peticion,
            retroalimentacion=retroalimentacion,
            intento=intento,
        )

    def diagnostico(self, nombre: str, **variables: Any) -> str:
        return renderizar(self.piezas[f"diag_{nombre}"], **variables)

    # --- trazabilidad -----------------------------------------------------

    def referencia(self) -> dict[str, Any]:
        """Lo que una ejecucion o un ensayo registra de su prompt."""
        referencia: dict[str, Any] = {
            "version": self.version,
            "estado": self.estado,
            "hash": self.hash,
        }
        if self.estado != PUBLICADA:
            # Un borrador puede seguir editandose y el generico no esta en Atlas: sin
            # copia, el texto exacto de la ejecucion no se podria recuperar.
            referencia["piezas"] = dict(self.piezas)
        return referencia


JuegoDePrompts = dict[LayerName, Paquete]


def referencia_del_juego(juego: JuegoDePrompts) -> dict[str, dict[str, Any]]:
    return {agente.value: paquete.referencia() for agente, paquete in juego.items()}


# --------------------------------------------------------------------------
# Paquete generico
# --------------------------------------------------------------------------


def piezas_genericas(agente: LayerName) -> dict[str, str]:
    """Piezas minimas con el formato correcto y sin instrucciones reales.

    Sirven para dibujar el grafo y para pruebas sin red.
    """
    piezas = {}
    for pieza in PIEZAS:
        contrato = variables_de(agente, pieza)
        # Las opcionales, solo si la llamada las pasa: no todas las llamadas lo hacen.
        variables = [f"{{{{ {v} }}}}" for v in contrato.obligatorias] + [
            f"{{% if {v} is defined %}}{{{{ {v} }}}}{{% endif %}}" for v in contrato.opcionales
        ]
        piezas[pieza] = f"[{agente.value}:{pieza}] {' '.join(variables)}".strip()
    return piezas


def paquete_generico(agente: LayerName) -> Paquete:
    return Paquete(agente=agente, piezas=piezas_genericas(agente), estado=GENERICO)


def juego_generico() -> JuegoDePrompts:
    return {agente: paquete_generico(agente) for agente in AGENTES}
