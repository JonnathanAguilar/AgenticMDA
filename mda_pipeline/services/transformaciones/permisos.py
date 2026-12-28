"""Matriz de permisos de la app generada, derivada del CIM y del PIM sin IA (C5, ADR-036).

Los roles son los actores humanos del CIM. Cada operacion la ejecutan los actores de las historias
de las que proviene.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

# Un actor que es el software mismo, no una persona que inicia sesion.
_SISTEMA = re.compile(r"^(system|sistema|the_system|scheduler|app)$")


def _sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def es_sistema(actor: dict[str, Any]) -> bool:
    return bool(_SISTEMA.match(actor.get("identificador", ""))) or _sin_tildes(
        str(actor.get("nombre", ""))
    ).strip().lower().startswith("sistema")


@dataclass(frozen=True)
class Rol:
    identificador: str
    nombre: str


@dataclass
class Permisos:
    """Quien puede ejecutar cada operacion."""
    roles: list[Rol]
    # operacion -> roles que la pueden ejecutar, en el orden de los actores del CIM
    por_operacion: dict[str, list[str]] = field(default_factory=dict)
    # M6g: rol -> entidad cuyas filas son sus usuarios (el dueno de la instancia, P4).
    duenos: dict[str, str] = field(default_factory=dict)

    @property
    def identificadores(self) -> list[str]:
        return [r.identificador for r in self.roles]

    def de(self, operacion: str) -> list[str]:
        """Roles de una operacion; todos si no traza a una historia de una persona."""
        return self.por_operacion.get(operacion) or self.identificadores

    @property
    def administrador(self) -> str | None:
        """El rol que administra las cuentas: el que ejecuta mas operaciones (a igualdad, el primer actor del CIM)."""
        candidatos = [r for r in self.identificadores if r not in self.duenos] or self.identificadores
        if not candidatos:
            return None
        operaciones = list(self.por_operacion)
        return max(candidatos, key=lambda r: (sum(r in self.de(o) for o in operaciones), -candidatos.index(r)))

    def restringida(self, operacion: str) -> bool:
        return set(self.de(operacion)) != set(self.identificadores)

    def no_permitido(self, operacion: str) -> str | None:
        """Un rol que NO puede ejecutar la operacion, para la sonda negativa."""
        permitidos = set(self.de(operacion))
        return next((r for r in self.identificadores if r not in permitidos), None)

    def como_dict(self) -> dict[str, Any]:
        return {
            "roles": [{"identificador": r.identificador, "nombre": r.nombre} for r in self.roles],
            "por_operacion": self.por_operacion,
            "duenos": self.duenos,
        }


def permisos_desde(acceso: dict[str, Any] | None) -> Permisos | None:
    """La matriz de un modelo de acceso ya derivado: `acceso` del PIM o `seguridad` del PSM (M1)."""
    if not acceso or not acceso.get("roles"):
        return None
    return Permisos(
        roles=[Rol(r["identificador"], r.get("nombre") or r["identificador"]) for r in acceso["roles"]],
        por_operacion={op: list(roles) for op, roles in (acceso.get("permisos") or {}).items()},
        duenos={
            rol: (dueno["entidad"] if isinstance(dueno, dict) else dueno)
            for rol, dueno in (acceso.get("duenos") or {}).items()
        },
    )


def permisos_de(cim: dict[str, Any] | None, pim: dict[str, Any] | None) -> Permisos | None:
    """La matriz de permisos; None si el CIM no declara ninguna persona (sin acceso)."""
    actores = [a for a in (cim or {}).get("actores", []) if not es_sistema(a)]
    if not actores:
        return None
    roles = [Rol(a["identificador"], a.get("nombre") or a["identificador"]) for a in actores]
    orden = {r.identificador: i for i, r in enumerate(roles)}
    historias = {h["identificador"]: h for h in (cim or {}).get("historias_usuario", [])}

    por_operacion: dict[str, list[str]] = {}
    for operacion in (pim or {}).get("operaciones", []):
        permitidos = {
            a
            for clave in [operacion.get("origen_cim", ""), *operacion.get("otras_historias", [])]
            for historia in [historias.get(clave)]
            if historia is not None
            for a in [historia.get("actor"), *historia.get("otros_actores", [])]
            if a in orden
        }
        if permitidos:
            por_operacion[operacion["identificador"]] = sorted(permitidos, key=orden.__getitem__)
    entidades = {e.get("identificador") for e in (pim or {}).get("entidades", [])}
    duenos = {
        a["identificador"]: a["registrado_como"]
        for a in actores if a.get("registrado_como") and a["registrado_como"] in entidades
    }
    return Permisos(roles=roles, por_operacion=por_operacion, duenos=duenos)
