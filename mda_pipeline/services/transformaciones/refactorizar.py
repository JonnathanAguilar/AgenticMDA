"""Refactorizaciones del PIM: cambios de nombre que se propagan solos, sin LLM (M6e).

Pedirle al LLM que reescriba el PIM entero para cambiar un identificador es caro y arriesgado: puede
tocar lo que nadie pidio. Aqui el nombre nuevo se propaga por codigo a OCL, entradas, resultado e
identificador natural.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any

from services.ocl.comprobador import (
    OPACO,
    ColeccionDe,
    Contexto,
    Objeto,
    Opaco,
    Valor,
    _Comprobador,
    contexto_de_invariante,
    contexto_de_operacion,
)
from lark import v_args

from services.ocl.sintaxis import ErrorOCL, Navegacion, Variable, _Construir, _parser

PATRON_NOMBRE = re.compile(r"^[a-z][a-z0-9_]*$")


class RefactorizacionInvalida(ValueError):
    """La refactorizacion no se puede aplicar: el motivo va al usuario tal cual."""


@dataclass
class Refactorizacion:
    """El PIM refactorizado y lo que cambio, para narrarlo."""

    pim: dict[str, Any]
    cambios: list[str] = field(default_factory=list)
    # Expresiones que no se pudieron analizar (OCL invalido): quedan igual y se avisan.
    sin_actualizar: list[str] = field(default_factory=list)
    # (entidad, viejo, nuevo) de cada atributo renombrado.
    renombres: list[tuple[str, str, str]] = field(default_factory=list)


# --------------------------------------------------------------------------
# OCL: las posiciones de los nombres, con su tipo
# --------------------------------------------------------------------------


@v_args(inline=True)
class _ConPosiciones(_Construir):
    """El constructor del arbol que ademas recuerda donde esta cada nombre en el texto."""

    def __init__(self) -> None:
        super().__init__()
        self.posiciones: dict[int, tuple[int, int]] = {}

    def navegacion(self, origen: Any, nombre: Any, pre: Any = None) -> Navegacion:
        nodo = Navegacion(origen, str(nombre), pre is not None)
        self.posiciones[id(nodo)] = (nombre.start_pos, nombre.end_pos)
        return nodo

    def variable(self, nombre: Any) -> Variable:
        nodo = Variable(str(nombre))
        self.posiciones[id(nodo)] = (nombre.start_pos, nombre.end_pos)
        return nodo


class _Rastreador(_Comprobador):
    """Recorre la expresion con los tipos y anota los usos del atributo y de la entrada."""

    def __init__(
        self,
        contexto: Contexto,
        posiciones: dict[int, tuple[int, int]],
        entidad: str,
        viejo: str,
        opaco_es_la_entidad: bool,
        atributos: set[tuple[int, int]],
        entradas: set[tuple[int, int]],
    ) -> None:
        super().__init__(contexto)
        self.posiciones = posiciones
        self.entidad = entidad
        self.viejo = viejo
        self.opaco_es_la_entidad = opaco_es_la_entidad
        self.atributos = atributos
        self.entradas = entradas
        self.compara_con_la_entrada = False

    def _hijo(self, variables: dict[str, Any]) -> _Rastreador:
        hijo = _Rastreador(
            self.contexto.con(variables), self.posiciones, self.entidad, self.viejo,
            self.opaco_es_la_entidad, self.atributos, self.entradas,
        )
        return hijo

    def _variable(self, nodo: Variable) -> Any:
        tipo = super()._variable(nodo)
        # La entrada (no un iterador que la tape): su Valor lleva el nombre como origen.
        if nodo.nombre == self.viejo and isinstance(tipo, Valor) and tipo.origen == self.viejo:
            self.entradas.add(self.posiciones[id(nodo)])
        return tipo

    def _navegacion(self, nodo: Navegacion) -> Any:
        if nodo.nombre == self.viejo:
            origen = self.tipo(nodo.origen)
            elemento = origen.elemento if isinstance(origen, ColeccionDe) else origen
            if (isinstance(elemento, Objeto) and elemento.entidad == self.entidad) or (
                isinstance(elemento, Opaco) and self.opaco_es_la_entidad
            ):
                self.atributos.add(self.posiciones[id(nodo)])
        return super()._navegacion(nodo)

    def _binaria(self, nodo: Any) -> Any:
        # `e.a = a`: la entrada se compara con el atributo, asi que es su homonima.
        lados = (nodo.izquierda, nodo.derecha)
        if any(isinstance(l, Navegacion) and l.nombre == self.viejo for l in lados) and any(
            isinstance(l, Variable) and l.nombre == self.viejo for l in lados
        ):
            self.compara_con_la_entrada = True
        return super()._binaria(nodo)

    def _coleccion(self, nodo: Any) -> Any:
        resultado = super()._coleccion(nodo)
        if nodo.iterador and nodo.argumento is not None:
            # El comprobador revisa el cuerpo con una instancia nueva: se recorre otra vez
            # con un rastreador para anotar lo que haya dentro.
            origen = self.tipo(nodo.origen)
            elemento = origen.elemento if isinstance(origen, ColeccionDe) else OPACO
            hijo = self._hijo({nodo.iterador: elemento})
            hijo.tipo(nodo.argumento)
            self.compara_con_la_entrada |= hijo.compara_con_la_entrada
        return resultado


@dataclass
class _Usos:
    texto: str
    atributos: set[tuple[int, int]]
    entradas: set[tuple[int, int]]
    compara_con_la_entrada: bool


def _usos(expresion: str, contexto: Contexto, entidad: str, viejo: str, opaco_es_la_entidad: bool) -> _Usos:
    texto = (expresion or "").strip()
    constructor = _ConPosiciones()
    arbol = constructor.transform(_parser().parse(texto))
    atributos: set[tuple[int, int]] = set()
    entradas: set[tuple[int, int]] = set()
    rastreador = _Rastreador(contexto, constructor.posiciones, entidad, viejo, opaco_es_la_entidad, atributos, entradas)
    rastreador.tipo(arbol)
    return _Usos(texto, atributos, entradas, rastreador.compara_con_la_entrada)


def _reemplazar(texto: str, posiciones: set[tuple[int, int]], nuevo: str) -> str:
    for inicio, fin in sorted(posiciones, reverse=True):
        texto = texto[:inicio] + nuevo + texto[fin:]
    return texto


# --------------------------------------------------------------------------
# Renombrar un atributo
# --------------------------------------------------------------------------


def renombrar_atributo(pim: dict[str, Any], entidad: str, viejo: str, nuevo: str) -> Refactorizacion:
    """El PIM con `entidad.viejo` renombrado a `nuevo` en todo lo que lo usa.

    Falla si la entidad o el atributo no existen o el nombre nuevo no es valido.
    """
    nuevo = (nuevo or "").strip()
    entidades = {e["identificador"]: e for e in pim.get("entidades", [])}
    if entidad not in entidades:
        raise RefactorizacionInvalida(f"No existe la entidad '{entidad}'. Entidades: {sorted(entidades)}.")
    nombres = [a["nombre"] for a in entidades[entidad].get("atributos", [])]
    if viejo not in nombres:
        raise RefactorizacionInvalida(f"'{entidad}' no tiene el atributo '{viejo}'. Atributos: {sorted(nombres)}.")
    if not PATRON_NOMBRE.match(nuevo):
        raise RefactorizacionInvalida(
            f"'{nuevo}' no es un nombre valido: en minusculas, sin tildes ni espacios (snake_case), como 'cedula'."
        )
    if nuevo == viejo:
        raise RefactorizacionInvalida(f"El atributo ya se llama '{viejo}'.")
    roles = {r.get("origen") for r in pim.get("relaciones", []) if r.get("destino") == entidad} | {
        r.get("destino") for r in pim.get("relaciones", []) if r.get("origen") == entidad
    }
    if nuevo in nombres or nuevo in roles:
        raise RefactorizacionInvalida(f"'{entidad}' ya tiene un atributo o una relacion llamada '{nuevo}'.")

    resultado = copy.deepcopy(pim)
    hecho = Refactorizacion(resultado, renombres=[(entidad, viejo, nuevo)])
    cambios_ocl: list[str] = []

    # 1. El OCL, con el PIM de antes: el comprobador necesita el nombre viejo.
    for indice, operacion in enumerate(pim.get("operaciones", [])):
        nueva = resultado["operaciones"][indice]
        propia = operacion.get("entidad_propietaria") == entidad
        entradas = {e["nombre"] for e in operacion.get("entradas", [])}
        usos_por_condicion: list[tuple[str, int, _Usos]] = []
        homonima = viejo in entradas and nuevo not in entradas and propia
        for seccion, post in (("precondiciones", False), ("postcondiciones", True)):
            contexto = contexto_de_operacion(pim, operacion, postcondicion=post)
            for i, condicion in enumerate(operacion.get(seccion, [])):
                # Una condicion solo en texto (PIM anterior a ADR-022) no tiene OCL que tocar.
                if not isinstance(condicion, dict) or not condicion.get("ocl"):
                    continue
                try:
                    usos = _usos(condicion["ocl"], contexto, entidad, viejo, propia)
                except (ErrorOCL, Exception):  # noqa: BLE001 - un OCL invalido se deja y se avisa
                    hecho.sin_actualizar.append(f"{operacion['identificador']} {seccion} {i + 1}")
                    continue
                usos_por_condicion.append((seccion, i, usos))
                if viejo in entradas and nuevo not in entradas and usos.compara_con_la_entrada:
                    homonima = True
        for seccion, i, usos in usos_por_condicion:
            posiciones = usos.atributos | (usos.entradas if homonima else set())
            if posiciones:
                nueva[seccion][i]["ocl"] = _reemplazar(usos.texto, posiciones, nuevo)
                cambios_ocl.append(f"{operacion['identificador']} {seccion[:-2]} {i + 1}")
        if homonima:
            for entrada in nueva.get("entradas", []):
                if entrada["nombre"] == viejo:
                    entrada["nombre"] = nuevo
            hecho.cambios.append(f"Entrada '{viejo}' de {operacion['identificador']} ({operacion['nombre']}) -> '{nuevo}'.")
        if propia:
            campos = {c["nombre"] for c in nueva.get("resultado") or []}
            for campo in nueva.get("resultado") or []:
                if campo["nombre"] == viejo and nuevo not in campos:
                    campo["nombre"] = nuevo
                    hecho.cambios.append(
                        f"Campo '{viejo}' del resultado de {operacion['identificador']} ({operacion['nombre']}) -> '{nuevo}'."
                    )

    for indice, otra in enumerate(pim.get("entidades", [])):
        contexto = contexto_de_invariante(pim, otra["identificador"])
        for i, invariante in enumerate(otra.get("invariantes", [])):
            if not isinstance(invariante, dict) or not invariante.get("ocl"):
                continue
            try:
                usos = _usos(invariante["ocl"], contexto, entidad, viejo, False)
            except (ErrorOCL, Exception):  # noqa: BLE001
                hecho.sin_actualizar.append(f"invariante {i + 1} de {otra['identificador']}")
                continue
            if usos.atributos:
                resultado["entidades"][indice]["invariantes"][i]["ocl"] = _reemplazar(usos.texto, usos.atributos, nuevo)
                cambios_ocl.append(f"invariante {i + 1} de {otra['identificador']}")

    # 2. El atributo y el identificador natural.
    destino = next(e for e in resultado["entidades"] if e["identificador"] == entidad)
    for atributo in destino["atributos"]:
        if atributo["nombre"] == viejo:
            atributo["nombre"] = nuevo
    hecho.cambios.insert(0, f"Atributo '{entidad}.{viejo}' -> '{entidad}.{nuevo}'.")
    natural = destino.get("identificador_natural") or []
    if viejo in natural:
        destino["identificador_natural"] = [nuevo if n == viejo else n for n in natural]
        hecho.cambios.insert(1, f"Identificador natural de '{entidad}' actualizado.")
    if cambios_ocl:
        cuantas = "1 condicion" if len(cambios_ocl) == 1 else f"{len(cambios_ocl)} condiciones"
        hecho.cambios.append(f"OCL actualizado en {cuantas}: {', '.join(cambios_ocl)}.")
    if hecho.sin_actualizar:
        hecho.cambios.append(
            f"No se pudo analizar el OCL de {', '.join(hecho.sin_actualizar)}: revisalo a mano."
        )
    return hecho


def detectar_renombres(antes: dict[str, Any], despues: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Los atributos que una edicion renombro: (entidad, viejo, nuevo).

    Es un atributo que desaparece y otro que aparece en la misma posicion, con el mismo tipo.
    """
    previas = {e["identificador"]: e for e in antes.get("entidades", [])}
    renombres: list[tuple[str, str, str]] = []
    for entidad in despues.get("entidades", []):
        previa = previas.get(entidad.get("identificador"))
        if previa is None:
            continue
        a, d = previa.get("atributos", []), entidad.get("atributos", [])
        if len(a) != len(d):
            continue
        quitados = {x["nombre"] for x in a} - {x["nombre"] for x in d}
        puestos = {x["nombre"] for x in d} - {x["nombre"] for x in a}
        for original, editado in zip(a, d):
            if (
                original["nombre"] in quitados and editado["nombre"] in puestos
                and original.get("tipo_logico") == editado.get("tipo_logico")
            ):
                renombres.append((entidad["identificador"], original["nombre"], editado["nombre"]))
    return renombres


def propagar_renombres(antes: dict[str, Any], despues: dict[str, Any]) -> Refactorizacion:
    """La edicion con cada atributo renombrado propagado a lo que lo usa: OCL, entradas, resultado e identificador natural (M6e)."""
    hecho = Refactorizacion(copy.deepcopy(despues))
    for entidad, viejo, nuevo in detectar_renombres(antes, despues):
        provisional = copy.deepcopy(hecho.pim)
        destino = next(e for e in provisional["entidades"] if e["identificador"] == entidad)
        for atributo in destino["atributos"]:
            if atributo["nombre"] == nuevo:
                atributo["nombre"] = viejo
        try:
            parcial = renombrar_atributo(provisional, entidad, viejo, nuevo)
        except RefactorizacionInvalida as exc:
            hecho.cambios.append(f"No se propago '{entidad}.{viejo}' -> '{nuevo}': {exc}")
            continue
        hecho.pim = parcial.pim
        hecho.cambios += parcial.cambios
        hecho.sin_actualizar += parcial.sin_actualizar
        hecho.renombres.append((entidad, viejo, nuevo))
    return hecho


def renombrar_en_marcas(marcas: dict[str, Any] | None, entidad: str, viejo: str, nuevo: str) -> dict[str, Any]:
    """Las marcas del PSM con la clave `entidad.viejo` pasada a `entidad.nuevo`."""
    marcas = copy.deepcopy(marcas or {})
    for grupo in ("columnas", "claves"):
        valores = marcas.get(grupo) or {}
        clave = f"{entidad}.{viejo}"
        if clave in valores:
            valores[f"{entidad}.{nuevo}"] = valores.pop(clave)
    return marcas


__all__ = [
    "Refactorizacion",
    "RefactorizacionInvalida",
    "detectar_renombres",
    "propagar_renombres",
    "renombrar_atributo",
    "renombrar_en_marcas",
]
