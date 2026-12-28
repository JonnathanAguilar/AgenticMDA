"""Pruebas de aceptacion: los criterios del usuario, ejecutados contra el sistema (R2-F3b).

Antes la Macro-QA solo comprobaba que la ruta respondiera y que hiciera lo que dice el PIM. Aqui se
define el plan de escenarios y el resumen de cumplimiento.
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, ValidationError, ValidationInfo, computed_field, model_validator

from schemas.layers.psm import PATRON_OPERACION

# La historia del CIM (HU-01) o, con criterios congelados del caso (M5), el criterio
# (CA-01): cada criterio congelado es una pseudo-historia con un unico criterio.
PATRON_CRITERIO = r"^(HU|CA)-\d{2}$"

REFERENCIA_PASO = re.compile(r"^\$p(\d+)\.(\w+)$")
# OE4 (corrida 2): la devolucion necesita la linea que creo la venta, que llega dentro de su
# respuesta (`sale_lines`, F10): '$p2.sale_lines[0].id'.
REFERENCIA_LINEA = re.compile(r"^\$p(\d+)\.(\w+)\[(\d+)\]\.(\w+)$")
REFERENCIA_EXISTENTE = re.compile(r"^\$existente\.(\w+)\.(\w+)$")


class Espera(str, Enum):
    EXITO = "exito"  # el codigo de exito de la ruta (200 o 201)
    RECHAZO = "rechazo"  # 422 por una regla de negocio


class Paso(BaseModel):
    """Una llamada a una operacion del sistema y lo que se espera de ella."""

    operacion: str = Field(pattern=PATRON_OPERACION, description="Operacion del PIM (OP-03).")
    entradas: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Valores de las entradas de la operacion, con sus nombres exactos. Literales, o "
            "referencias: '$p1.id' (campo de la respuesta del paso 1), "
            "'$p2.sale_lines[0].id' (campo de la primera linea que devolvio el paso 2) o "
            "'$existente.<entidad>.id' (una fila que ya existe)."
        ),
    )
    espera: Espera = Field(description="'exito' o 'rechazo' (el sistema debe negarse).")
    campos_esperados: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Campos de la respuesta y su valor esperado (solo con 'exito'). Si la operacion "
            "devuelve varios elementos, alguno debe tener todos esos valores."
        ),
    )
    cantidad_esperada: int | None = Field(
        default=None,
        ge=0,
        description=(
            "Solo si devuelve varios elementos: el total que trae la respuesta completa, contando "
            "los que crean los pasos previos (no cuantos tienen los campos esperados). Omitela si "
            "no estas seguro."
        ),
    )


class Escenario(BaseModel):
    """Un criterio de aceptacion convertido en una prueba ejecutable."""

    historia: str = Field(pattern=PATRON_CRITERIO)
    criterio: int = Field(ge=1, description="Numero del criterio dentro de la historia (1, 2...).")
    dado: str = Field(min_length=5, description="Situacion inicial, en el lenguaje del usuario.")
    cuando: str = Field(min_length=5, description="Lo que hace el usuario.")
    entonces: str = Field(min_length=5, description="Lo que debe pasar.")
    pasos: list[Paso] = Field(min_length=1)


class CriterioNoVerificable(BaseModel):
    historia: str = Field(pattern=PATRON_CRITERIO)
    criterio: int = Field(ge=1)
    motivo: str = Field(min_length=15, description="Por que no se puede comprobar desde la API.")


class PlanAceptacion(BaseModel):
    """Un escenario por criterio de aceptacion, o el motivo por el que no lo hay."""

    escenarios: list[Escenario] = Field(default_factory=list)
    no_verificables: list[CriterioNoVerificable] = Field(default_factory=list)

    @model_validator(mode="after")
    def _coherente(self, info: ValidationInfo) -> PlanAceptacion:
        contexto = info.context or {}
        cim, pim, psm = contexto.get("cim"), contexto.get("pim"), contexto.get("psm")
        if not cim or not pim or not psm:
            return self
        problemas: list[str] = []

        criterios = {
            (h["identificador"], i + 1)
            for h in cim.get("historias_usuario", [])
            for i, _ in enumerate(h.get("criterios_aceptacion", []))
        }
        declarados = [(e.historia, e.criterio) for e in self.escenarios] + [
            (n.historia, n.criterio) for n in self.no_verificables
        ]
        repetidos = sorted({d for d in declarados if declarados.count(d) > 1})
        if repetidos:
            problemas.append(f"criterios con mas de un escenario o motivo: {repetidos}")
        inexistentes = sorted(set(declarados) - criterios)
        if inexistentes:
            problemas.append(f"criterios que no existen en el CIM: {inexistentes}")
        olvidados = sorted(criterios - set(declarados))
        if olvidados:
            problemas.append(
                f"criterios sin escenario ni motivo: {olvidados}; cada criterio va en "
                "'escenarios' o en 'no_verificables'"
            )

        for escenario in self.escenarios:
            problemas.extend(problemas_del_escenario(escenario, contexto))
        if problemas:
            raise ValueError("Plan de aceptacion incoherente: " + "; ".join(problemas) + ".")
        return self


def problemas_del_escenario(escenario: Escenario, contexto: dict[str, Any]) -> list[str]:
    """Lo que hace incoherente un escenario con las operaciones y las rutas del sistema."""
    from services.aritmetica import inconsistentes

    pim, psm = contexto.get("pim") or {}, contexto.get("psm") or {}
    problemas_cuentas = [
        f"{escenario.historia} criterio {escenario.criterio}: la cuenta {c.describir()}, no lo que dice el "
        "texto; corrige el valor en el texto y en 'campos_esperados'"
        for c in inconsistentes(escenario.dado, escenario.cuando, escenario.entonces)
    ]
    operaciones = {o["identificador"]: o for o in pim.get("operaciones", [])}
    salidas = {r["origen_pim"]: set(r.get("esquema_salida", [])) for r in psm.get("rutas", [])}
    entidades = {e["identificador"] for e in pim.get("entidades", [])}
    existentes = set(contexto.get("existentes") or [])
    # F11 (OE4): el oraculo escribio «5.60 (0.40 + 0.70 + 5.00)»; un valor esperado mal
    # calculado mide al plan, no al sistema.
    problemas: list[str] = list(problemas_cuentas)
    etiqueta = f"{escenario.historia} criterio {escenario.criterio}"
    for numero, paso in enumerate(escenario.pasos, start=1):
        operacion = operaciones.get(paso.operacion)
        if operacion is None:
            problemas.append(f"{etiqueta}, paso {numero}: la operacion {paso.operacion} no existe")
            continue
        nombres = {e["nombre"] for e in operacion.get("entradas", [])}
        sobran = sorted(set(paso.entradas) - nombres)
        if sobran:
            problemas.append(
                f"{etiqueta}, paso {numero}: {paso.operacion} no tiene las entradas {sobran} "
                f"(tiene {sorted(nombres)})"
            )
        faltan = sorted(
            e["nombre"] for e in operacion.get("entradas", [])
            if e.get("obligatorio", True) and e["nombre"] not in paso.entradas
        )
        if faltan:
            problemas.append(f"{etiqueta}, paso {numero}: faltan las entradas obligatorias {faltan}")
        for referencia in _referencias([paso.entradas, paso.campos_esperados]):
            linea_ref = REFERENCIA_LINEA.match(referencia)
            if linea_ref:
                anterior = int(linea_ref.group(1))
                if not 1 <= anterior < numero:
                    problemas.append(f"{etiqueta}, paso {numero}: '{referencia}' no es un paso anterior")
                    continue
                origen = escenario.pasos[anterior - 1].operacion
                lineas = {
                    d["campo"] for r in psm.get("rutas", []) if r["origen_pim"] == origen for d in r.get("detalles", [])
                }
                if linea_ref.group(2) not in lineas:
                    problemas.append(
                        f"{etiqueta}, paso {numero}: la respuesta de {origen} no trae lineas "
                        f"'{linea_ref.group(2)}' (trae {sorted(lineas) or 'ninguna'})"
                    )
                continue
            paso_ref = REFERENCIA_PASO.match(referencia)
            existente = REFERENCIA_EXISTENTE.match(referencia)
            if paso_ref:
                anterior = int(paso_ref.group(1))
                if not 1 <= anterior < numero:
                    problemas.append(f"{etiqueta}, paso {numero}: '{referencia}' no es un paso anterior")
                else:
                    origen = escenario.pasos[anterior - 1].operacion
                    if paso_ref.group(2) not in salidas.get(origen, set()) | {"id"}:
                        problemas.append(
                            f"{etiqueta}, paso {numero}: la respuesta de {origen} no tiene "
                            f"'{paso_ref.group(2)}' (tiene {sorted(salidas.get(origen, set()))})"
                        )
            elif existente:
                if existente.group(1) not in entidades or existente.group(1) not in existentes:
                    problemas.append(
                        f"{etiqueta}, paso {numero}: '{referencia}' no es una entidad con filas "
                        f"existentes (solo {sorted(existentes)})"
                    )
            else:
                problemas.append(f"{etiqueta}, paso {numero}: referencia '{referencia}' mal formada")
        if paso.espera is Espera.RECHAZO and paso.campos_esperados:
            problemas.append(f"{etiqueta}, paso {numero}: un rechazo no tiene campos esperados")
        fuera_de_hoy = _consulta_fuera_de_hoy(escenario, numero, operaciones, contexto.get("hoy"))
        if fuera_de_hoy:
            problemas.append(f"{etiqueta}, paso {numero}: {fuera_de_hoy}")
        ajenos = sorted(set(paso.campos_esperados) - salidas.get(paso.operacion, set()))
        if ajenos:
            problemas.append(
                f"{etiqueta}, paso {numero}: la respuesta de {paso.operacion} no tiene {ajenos} "
                f"(tiene {sorted(salidas.get(paso.operacion, set()))})"
            )
    return problemas


_FECHA = re.compile(r"^(\d{4})-(\d{2})(?:-(\d{2}))?")
_TIPOS_FECHA = {"fecha", "fecha_hora", "mes"}


def _consulta_fuera_de_hoy(
    escenario: Escenario, numero: int, operaciones: dict[str, Any], hoy: str | None
) -> str | None:
    """Un reporte que espera contar lo que el escenario creo hoy no consulta otra fecha (M6a)."""
    if not hoy:
        return None
    paso = escenario.pasos[numero - 1]
    operacion = operaciones.get(paso.operacion) or {}
    if paso.espera is not Espera.EXITO or operacion.get("naturaleza") not in ("consulta", "listado"):
        return None
    tipos = {e["nombre"]: e.get("tipo_logico") for e in operacion.get("entradas", [])}
    fechas = {
        nombre: str(valor) for nombre, valor in paso.entradas.items()
        if tipos.get(nombre) in _TIPOS_FECHA and isinstance(valor, str) and _FECHA.match(valor)
    }
    if not fechas:
        return None
    anteriores = escenario.pasos[: numero - 1]
    altas = [p for p in anteriores if (operaciones.get(p.operacion) or {}).get("naturaleza") == "creacion"]
    if not altas:
        return None
    for alta in altas:
        entradas_alta = {e["nombre"]: e.get("tipo_logico") for e in operaciones[alta.operacion].get("entradas", [])}
        if any(entradas_alta.get(n) in _TIPOS_FECHA for n in alta.entradas):
            return None
    valores = [v for v in paso.campos_esperados.values() if not isinstance(v, bool)]
    if all(v in (0, 0.0, "0", None, []) for v in valores) and not paso.cantidad_esperada:
        return None

    def dia(valor: str, tipo: str | None) -> tuple[str, str]:
        # (desde, hasta) del valor: un mes cubre todo el mes.
        coincide = _FECHA.match(valor)
        assert coincide is not None
        anio, mes, d = coincide.groups()
        if tipo == "mes" or d is None:
            return f"{anio}-{mes}-01", f"{anio}-{mes}-31"
        return f"{anio}-{mes}-{d}", f"{anio}-{mes}-{d}"

    tramos = [dia(v, tipos.get(n)) for n, v in fechas.items()]
    desde, hasta = min(t[0] for t in tramos), max(t[1] for t in tramos)
    if desde <= hoy <= hasta:
        return None
    return (
        f"consulta {sorted(fechas.items())}, pero lo que crean los pasos anteriores queda con la fecha "
        f"de hoy ({hoy}) y la API no deja fijarla: el reporte no lo contaria. Consulta un periodo que "
        f"incluya {hoy}, o, si el criterio habla de otra fecha, declaralo en 'no_verificables'"
    )


def rescatar_plan(
    candidato: dict[str, Any] | None, contexto: dict[str, Any]
) -> tuple[PlanAceptacion, dict[tuple[str, int], str]] | None:
    """El plan sin los escenarios incoherentes, si solo ellos impedian aceptarlo (M5b)."""
    if not candidato:
        return None
    try:
        plan = PlanAceptacion.model_validate(candidato)  # sin contexto: solo la estructura
        PlanAceptacion.model_validate(candidato, context=contexto)
        return plan, {}
    except ValidationError as exc:
        if "Plan de aceptacion incoherente" not in str(exc):
            return None
    except Exception:  # noqa: BLE001
        return None
    descartados = {
        (e.historia, e.criterio): "; ".join(problemas)
        for e in plan.escenarios
        if (problemas := problemas_del_escenario(e, contexto))
    }
    if not descartados:
        return None
    resto = plan.model_copy(update={
        "escenarios": [e for e in plan.escenarios if (e.historia, e.criterio) not in descartados]
    })
    # Sin los descartados, el plan tiene que ser coherente salvo por la cobertura de esos mismos criterios.
    try:
        PlanAceptacion.model_validate(
            {**resto.model_dump(mode="json"), "no_verificables": [
                *[n.model_dump(mode="json") for n in resto.no_verificables],
                *[{"historia": h, "criterio": c, "motivo": "descartado por incoherente"} for h, c in descartados],
            ]},
            context=contexto,
        )
    except ValidationError:
        return None
    return resto, descartados


def _referencias(valor: Any) -> list[str]:
    """Las cadenas que empiezan con '$' dentro de un valor (incluidas listas y objetos)."""
    if isinstance(valor, str):
        return [valor] if valor.startswith("$") else []
    if isinstance(valor, dict):
        return [r for v in valor.values() for r in _referencias(v)]
    if isinstance(valor, list):
        return [r for v in valor for r in _referencias(v)]
    return []


def contexto_aceptacion(
    cim: dict[str, Any],
    pim: dict[str, Any],
    psm: dict[str, Any],
    existentes: list[str] | None = None,
    hoy: str | None = None,
) -> dict[str, Any]:
    return {"cim": cim, "pim": pim, "psm": psm, "existentes": existentes or [], "hoy": hoy}


# --------------------------------------------------------------------------
# Resultado de la ejecucion (va en el informe de la Macro-QA)
# --------------------------------------------------------------------------


class EstadoCriterio(str, Enum):
    CUMPLE = "cumple"
    NO_CUMPLE = "no_cumple"
    NO_VERIFICABLE = "no_verificable"  # el agente explico por que
    NO_EJECUTADO = "no_ejecutado"  # el entorno no permitio ejecutarlo


class ResultadoPaso(BaseModel):
    operacion: str
    metodo: str = ""
    ruta: str = ""
    codigo: int | None = None
    correcto: bool
    detalle: str | None = Field(default=None, max_length=600)


class CausaCriterio(str, Enum):
    """Por que un criterio no se cumplio, cuando la Macro-QA lo puede decir sin LLM."""

    # El sistema respondio el resultado correcto de la cuenta que el propio escenario escribe;
    # el valor esperado estaba mal calculado (F11 de la primera corrida del OE4).
    CRITERIO_INCONSISTENTE = "criterio_inconsistente"


class ResultadoCriterio(BaseModel):
    historia: str
    criterio: int
    texto: str = Field(description="El criterio de aceptacion tal como lo aprobo el usuario.")
    estado: EstadoCriterio
    causa: CausaCriterio | None = None
    dado: str | None = None
    cuando: str | None = None
    entonces: str | None = None
    motivo: str | None = Field(default=None, max_length=600)
    pasos: list[ResultadoPaso] = Field(default_factory=list)


class ResumenAceptacion(BaseModel):
    criterios: list[ResultadoCriterio] = Field(default_factory=list)
    cumplidos: int = Field(default=0, ge=0)
    no_cumplidos: int = Field(default=0, ge=0)
    no_verificables: int = Field(default=0, ge=0)
    no_ejecutados: int = Field(default=0, ge=0)
    # Cumplidos sobre los que se pudieron comprobar (cumplidos + no cumplidos).
    tasa_cumplimiento: float = Field(default=0.0, ge=0, le=1)
    # Si el agente no produjo un plan valido: por que.
    error: str | None = Field(default=None, max_length=1500)
    tokens: dict[str, int] = Field(default_factory=dict)
    # Llamadas al agente para obtener el plan, con sus reparaciones (C1, F13). Cuentan
    # en los intentos de la capa DOCKER; 0 si no se pidio plan o la llamada fallo.
    intentos: int = Field(default=0, ge=0)
    # M5: el instrumento con que se midio, si fueron criterios congelados del caso
    # (caso, version y SHA-256). Sin el, los criterios salieron del CIM de la corrida.
    congelados: dict[str, Any] | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def tasa_aceptacion(self) -> float:
        """Cumplidos sobre todos los criterios (M5)."""
        return round(self.cumplidos / len(self.criterios), 4) if self.criterios else 0.0


def resumir(
    criterios: list[ResultadoCriterio],
    error: str | None = None,
    tokens: dict[str, int] | None = None,
    intentos: int = 0,
    congelados: dict[str, Any] | None = None,
) -> ResumenAceptacion:
    def contar(estado: EstadoCriterio) -> int:
        return sum(1 for c in criterios if c.estado is estado)

    cumplidos, no_cumplidos = contar(EstadoCriterio.CUMPLE), contar(EstadoCriterio.NO_CUMPLE)
    comprobados = cumplidos + no_cumplidos
    return ResumenAceptacion(
        criterios=criterios,
        cumplidos=cumplidos,
        no_cumplidos=no_cumplidos,
        no_verificables=contar(EstadoCriterio.NO_VERIFICABLE),
        no_ejecutados=contar(EstadoCriterio.NO_EJECUTADO),
        tasa_cumplimiento=round(cumplidos / comprobados, 4) if comprobados else 0.0,
        error=error,
        tokens=tokens or {},
        intentos=intentos,
        congelados=congelados,
    )
