"""Capa PATRONES: la decision de patrones de diseno, entre el PIM y el PSM.

Es una marca sobre el PIM (ADR-039): la transformacion PIM -> PSM la convierte en `politicas`, que
luego pasan al codigo.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, ValidationInfo, model_validator

from schemas.layers.psm import EstiloArquitectonico

# Patrones que trae cada estilo, tal como se le informan al usuario.
PATRONES_DEL_ESTILO: dict[EstiloArquitectonico, list[str]] = {
    EstiloArquitectonico.POR_CAPAS: ["Capa de servicios (Service Layer)"],
    EstiloArquitectonico.HEXAGONAL: [
        "Puertos y adaptadores",
        "Repository",
        "Unit of Work",
    ],
}


class AplicacionEstrategia(BaseModel):
    """Una regla de calculo encapsulada como politica intercambiable (Strategy)."""

    regla: str = Field(pattern=r"^RN-\d{2}$", description="Regla de calculo del CIM (RN-01).")
    operaciones: list[str] = Field(
        min_length=1,
        description="Operaciones del PIM (OP-1) que aplican la regla y usaran la politica.",
    )
    justificacion: str = Field(
        min_length=40,
        description="Por que conviene que esta regla sea intercambiable, para el dueno del negocio.",
    )
    variantes: list[str] = Field(
        default_factory=list,
        description=(
            "Al menos dos formas de la regla que el negocio usa o prevé usar (p. ej. 'IVA "
            "general del 15 %', 'IVA 0 % para productos exentos'). Valores de una tabla por "
            "tipo no son variantes: son datos."
        ),
    )
    evidencia: str | None = Field(
        default=None,
        description=(
            "Cita LITERAL del CIM, fuera del enunciado de la regla (un requisito, una "
            "historia, un criterio u otra regla), donde el negocio dice que la regla cambia "
            "o tiene variantes."
        ),
    )
    aplicar: bool = Field(
        default=True,
        description="Decision del usuario. El agente la deja en true: recomienda aplicarla.",
    )
    enunciado: str | None = Field(
        default=None,
        description="Texto de la regla en el CIM. Lo completa el sistema: no lo escribas.",
    )


class ReglaDescartada(BaseModel):
    """Una regla de calculo en la que el agente no recomienda Strategy."""

    regla: str = Field(pattern=r"^RN-\d{2}$", description="Regla de calculo del CIM.")
    motivo: str = Field(min_length=20, description="Por que no conviene hacerla intercambiable.")


class DecisionPatrones(BaseModel):
    """Recomendacion de patrones de diseno y eleccion del usuario."""

    resumen: str = Field(
        min_length=60,
        description="Explicacion breve para el dueno del negocio de los patrones recomendados.",
    )
    estrategias: list[AplicacionEstrategia] = Field(
        default_factory=list, description="Reglas de calculo en las que se aplica Strategy."
    )
    descartadas: list[ReglaDescartada] = Field(
        default_factory=list, description="Reglas de calculo en las que no se aplica."
    )
    patrones_del_estilo: list[str] = Field(
        default_factory=list,
        description="Patrones que trae el estilo elegido. Los completa el sistema: no los escribas.",
    )

    @model_validator(mode="after")
    def _cada_regla_una_vez(self) -> DecisionPatrones:
        reglas = [e.regla for e in self.estrategias] + [d.regla for d in self.descartadas]
        repetidas = sorted({r for r in reglas if reglas.count(r) > 1})
        if repetidas:
            raise ValueError(
                f"Estas reglas aparecen mas de una vez entre estrategias y descartadas: "
                f"{repetidas}. Cada regla de calculo se decide una sola vez."
            )
        return self

    @model_validator(mode="after")
    def _trazabilidad(self, info: ValidationInfo) -> DecisionPatrones:
        contexto = (info.context or {}) if info.context else {}
        cim, pim = contexto.get("cim"), contexto.get("pim")
        if not cim or not pim:
            return self

        tipos = {r["identificador"]: r.get("tipo") for r in cim.get("reglas_negocio", [])}
        de_calculo = {rn for rn, tipo in tipos.items() if tipo == "calculo"}
        operaciones = {o["identificador"] for o in pim.get("operaciones", [])}
        problemas: list[str] = []

        for estrategia in self.estrategias:
            if estrategia.regla not in tipos:
                problemas.append(f"{estrategia.regla} no existe en el CIM")
            elif estrategia.regla not in de_calculo:
                problemas.append(
                    f"{estrategia.regla} es de tipo '{tipos[estrategia.regla]}': Strategy solo "
                    "se aplica a reglas de calculo"
                )
            inexistentes = [o for o in estrategia.operaciones if o not in operaciones]
            if inexistentes:
                problemas.append(f"{estrategia.regla} cita operaciones inexistentes: {inexistentes}")
            elif estrategia.regla in de_calculo:
                problemas.extend(_variabilidad(estrategia, cim))
                problemas.extend(_operaciones_de_la_regla(estrategia, cim, pim))
        for descartada in self.descartadas:
            if descartada.regla not in de_calculo:
                problemas.append(f"{descartada.regla} no es una regla de calculo del CIM")

        consideradas = {e.regla for e in self.estrategias} | {d.regla for d in self.descartadas}
        olvidadas = sorted(de_calculo - consideradas)
        if olvidadas:
            problemas.append(
                f"estas reglas de calculo no se consideraron: {olvidadas}; cada una debe ir "
                "en 'estrategias' o en 'descartadas' con su motivo"
            )
        if problemas:
            raise ValueError("Decision de patrones incoherente con el CIM y el PIM: " + "; ".join(problemas) + ".")
        return self


def ensamblar_patrones(
    decision: dict[str, Any], cim: dict[str, Any], estilo: EstiloArquitectonico | str | None
) -> dict[str, Any]:
    """La decision aprobada, completada con lo que no escribe el modelo, como el enunciado de cada regla copiado del CIM."""
    enunciados = {r["identificador"]: r.get("enunciado") for r in cim.get("reglas_negocio", [])}
    completa = {
        **decision,
        "estrategias": [
            {**e, "enunciado": enunciados.get(e.get("regla"), e.get("enunciado"))}
            for e in decision.get("estrategias", [])
        ],
    }
    if estilo:
        completa["patrones_del_estilo"] = list(PATRONES_DEL_ESTILO[EstiloArquitectonico(estilo)])
    return completa


def _normalizar(texto: str) -> str:
    """Minusculas, sin tildes ni signos y con espacios simples: para comparar citas."""
    import re
    import unicodedata

    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", str(texto).lower()) if unicodedata.category(c) != "Mn"
    )
    return " ".join(re.sub(r"[^\w%]+", " ", sin_tildes).split())


def _textos_del_cim(cim: dict[str, Any], excepto: str) -> list[str]:
    """Todo el texto del CIM salvo el enunciado de la regla `excepto`."""
    textos: list[str] = []

    def recorrer(valor: Any) -> None:
        if isinstance(valor, str):
            textos.append(valor)
        elif isinstance(valor, dict):
            if valor.get("identificador") == excepto:
                return
            for v in valor.values():
                recorrer(v)
        elif isinstance(valor, list):
            for v in valor:
                recorrer(v)

    recorrer(cim)
    return textos


def _variabilidad(estrategia: AplicacionEstrategia, cim: dict[str, Any]) -> list[str]:
    """Strategy solo si el negocio dice, fuera de la regla, que la regla varia (R2-F3b)."""
    problemas = []
    if len({_normalizar(v) for v in estrategia.variantes if v.strip()}) < 2:
        problemas.append(
            f"{estrategia.regla}: Strategy necesita al menos dos 'variantes' de la regla; si la "
            "regla es una formula fija o una tabla de valores por tipo, va en 'descartadas'"
        )
    cita = _normalizar(estrategia.evidencia or "")
    if len(cita) < 10 or not any(cita in _normalizar(t) for t in _textos_del_cim(cim, estrategia.regla)):
        problemas.append(
            f"{estrategia.regla}: 'evidencia' debe ser una cita literal del CIM, fuera del "
            "enunciado de la regla, donde el negocio dice que la regla cambia o tiene variantes; "
            "si no la hay, la regla va en 'descartadas'"
        )
    return problemas


def _nombres_de_la_operacion(operacion: dict[str, Any]) -> set[str]:
    """Identificadores que la operacion nombra: entidad, entradas, resultado y su OCL."""
    import re

    nombrados = {operacion.get("entidad_propietaria") or ""}
    for entrada in operacion.get("entradas", []):
        nombrados |= {entrada.get("tipo_elemento") or "", str(entrada.get("nombre", ""))}
    for condicion in operacion.get("precondiciones", []) + operacion.get("postcondiciones", []):
        ocl = condicion.get("ocl") if isinstance(condicion, dict) else None
        nombrados |= set(re.findall(r"[A-Za-z_]\w*", ocl or ""))
    nombrados |= {c["nombre"] for c in operacion.get("resultado", []) or []}
    return {n for n in nombrados if n}


def _toca(termino: str, nombres: set[str]) -> bool:
    """`vat` toca `vat_amount`; `sale_total` toca `sale_total` y `sale_total_amount`."""
    partes = termino.lower().split("_")
    for nombre in nombres:
        piezas = nombre.lower().split("_")
        if any(piezas[i:i + len(partes)] == partes for i in range(len(piezas))):
            return True
    return False


def _operaciones_de_la_regla(
    estrategia: AplicacionEstrategia, cim: dict[str, Any], pim: dict[str, Any]
) -> list[str]:
    """Solo las operaciones que tocan algun termino de la regla (R2-F3b)."""
    regla = next(r for r in cim.get("reglas_negocio", []) if r["identificador"] == estrategia.regla)
    terminos = set(regla.get("terminos_glosario", []))
    nombres = {o["identificador"]: _nombres_de_la_operacion(o) for o in pim.get("operaciones", [])}
    if not terminos or not any(_toca(t, n) for t in terminos for n in nombres.values()):
        return []
    ajenas = [
        o for o in estrategia.operaciones
        if o in nombres and not any(_toca(t, nombres[o]) for t in terminos)
    ]
    if ajenas:
        return [
            f"{estrategia.regla}: las operaciones {ajenas} no tocan ninguno de los terminos de la "
            f"regla ({sorted(terminos)}) en su entidad, entradas, resultado ni OCL: no la calculan, "
            "quitalas de 'operaciones'"
        ]
    return []


def estrategias_aplicadas(patrones: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Las estrategias que el usuario dejo activas: las que se materializan en codigo."""
    return [e for e in (patrones or {}).get("estrategias", []) if e.get("aplicar", True)]


def nombre_politica(regla: str) -> str:
    """`RN-01` -> `rn_01`: el modulo y el prefijo de la politica."""
    return regla.lower().replace("-", "_")


def contexto_patrones(
    cim: dict[str, Any], pim: dict[str, Any], estilo: str | None = None
) -> dict[str, Any]:
    """Contexto de validacion del Micro-QA de la capa PATRONES."""
    return {"cim": cim, "pim": pim, "estilo": estilo}
