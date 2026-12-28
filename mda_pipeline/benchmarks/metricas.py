"""Calidad de un artefacto frente a su referencia: P, R y F1 por tipo de elemento.

Un artefacto valido no es necesariamente bueno: el Micro-QA garantiza la forma y la
coherencia, no que el modelo haya entendido el negocio. Esta medida compara cada
artefacto generado con la referencia congelada de su caso (Fase 8b) y cuenta:

* **precision**: de lo que el modelo produjo, cuanto esta en la referencia (castiga
  lo inventado);
* **recall**: de lo que la referencia contiene, cuanto produjo el modelo (castiga lo
  omitido);
* **F1**: su media armonica.

Emparejamiento por nombre canonico, sin similitud semantica
-----------------------------------------------------------
Dos elementos son el mismo si su **clave** coincide. La clave se construye con
nombres canonicos —minusculas, sin tildes, `snake_case`— resueltos contra:

1. los sinonimos que declara el glosario del CIM de referencia (termino, sinonimos);
2. una tabla de sinonimos explicita y versionada (`sinonimos.json`).

No hay *embeddings*, ni distancia de edicion, ni umbrales: la misma entrada da
siempre la misma clave, y cada emparejamiento se puede auditar. La unica tolerancia
morfologica es el plural regular (`-s`, `-es`) al buscar un termino en un texto, y
esta declarada aqui.

Claves por capa
---------------
* CIM: terminos del glosario; actores; historias `(actor, termino objeto de la
  necesidad)`; reglas `(tipo, conjunto de terminos que cita)`.
* PIM: clases; atributos `(entidad, atributo)`; asociaciones `(extremo, extremo,
  cardinalidad)` en forma canonica —una relacion y su inversa son la misma—.
* PSM: modelos ORM por entidad materializada; rutas `(metodo, ruta normalizada)`;
  campos de los esquemas `(metodo, ruta, direccion, campo)`.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from collections.abc import Hashable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SINONIMOS = Path(__file__).resolve().parent / "sinonimos.json"


# --------------------------------------------------------------------------
# Canonicalizacion
# --------------------------------------------------------------------------


def canon(texto: str) -> str:
    """Forma canonica de un nombre: sin tildes, minusculas, `snake_case`."""
    sin_tildes = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", sin_tildes.lower()).strip("_")


class Resolutor:
    """Resuelve un nombre a su canonico con sinonimos explicitos, y nada mas."""

    def __init__(self, alias: dict[str, str] | None = None) -> None:
        self.alias = {canon(k): canon(v) for k, v in (alias or {}).items()}

    def __call__(self, nombre: str) -> str:
        c = canon(nombre)
        return self.alias.get(c, c)

    def primero_conocido(self, candidatos: Iterable[str], conocidos: set[str]) -> str:
        """El primer candidato que resuelve a una clave conocida; si ninguno, el primero."""
        lista = [c for c in candidatos if c]
        for candidato in lista:
            if self(candidato) in conocidos:
                return self(candidato)
        return self(lista[0]) if lista else ""


def cargar_sinonimos(caso: str, ruta: Path = SINONIMOS) -> dict[str, str]:
    """Tabla explicita: los alias globales mas los del caso."""
    if not ruta.exists():
        return {}
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    return {**datos.get("global", {}), **datos.get("casos", {}).get(caso, {})}


def resolutor_de(cim_referencia: dict[str, Any], sinonimos: dict[str, str] | None = None) -> Resolutor:
    """Alias del glosario de referencia (termino y sinonimos -> identificador) mas la tabla."""
    alias: dict[str, str] = {}
    for termino in cim_referencia.get("glosario", []):
        destino = termino["identificador"]
        for forma in (termino.get("termino", ""), *termino.get("sinonimos", [])):
            if forma:
                alias[forma] = destino
    for actor in cim_referencia.get("actores", []):
        if actor.get("nombre"):
            alias[actor["nombre"]] = actor["identificador"]
    alias.update(sinonimos or {})
    return Resolutor(alias)


# --------------------------------------------------------------------------
# P, R y F1
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Puntaje:
    generados: int
    referencia: int
    aciertos: int

    @property
    def precision(self) -> float:
        if self.generados == 0:
            return 1.0 if self.referencia == 0 else 0.0
        return self.aciertos / self.generados

    @property
    def recall(self) -> float:
        if self.referencia == 0:
            return 1.0 if self.generados == 0 else 0.0
        return self.aciertos / self.referencia

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 0.0 if p + r == 0 else 2 * p * r / (p + r)

    def __add__(self, otro: Puntaje) -> Puntaje:
        return Puntaje(
            self.generados + otro.generados,
            self.referencia + otro.referencia,
            self.aciertos + otro.aciertos,
        )

    def a_dict(self) -> dict[str, Any]:
        return {
            "generados": self.generados,
            "referencia": self.referencia,
            "aciertos": self.aciertos,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
        }


def puntuar(generadas: Iterable[Hashable], referencia: Iterable[Hashable]) -> Puntaje:
    """Emparejamiento por multiconjunto: una clave repetida solo acierta tantas veces
    como aparezca en la referencia."""
    g, r = Counter(generadas), Counter(referencia)
    return Puntaje(sum(g.values()), sum(r.values()), sum((g & r).values()))


# --------------------------------------------------------------------------
# Terminos en un texto (historias)
# --------------------------------------------------------------------------


def _formas(termino: dict[str, Any]) -> list[str]:
    formas = [termino.get("termino", ""), termino["identificador"].replace("_", " "), *termino.get("sinonimos", [])]
    return [canon(f).replace("_", " ") for f in formas if f]


def termino_objeto(texto: str, glosario_referencia: list[dict[str, Any]], resolver: Resolutor) -> str:
    """El termino del glosario de referencia que aparece primero en el texto.

    Busqueda lexica por palabra completa, con la unica tolerancia del plural regular.
    Devuelve '' si ningun termino aparece: esa historia no tiene objeto reconocible
    y solo puede acertar si la de referencia tampoco lo tiene.
    """
    normalizado = f" {canon(texto).replace('_', ' ')} "
    mejor: tuple[int, str] | None = None
    for termino in glosario_referencia:
        for forma in _formas(termino):
            for variante in (forma, f"{forma}s", f"{forma}es"):
                posicion = normalizado.find(f" {variante} ")
                if posicion >= 0 and (mejor is None or posicion < mejor[0]):
                    mejor = (posicion, resolver(termino["identificador"]))
    return mejor[1] if mejor else ""


# --------------------------------------------------------------------------
# Claves por capa
# --------------------------------------------------------------------------


def claves_cim(cim: dict[str, Any], ref: dict[str, Any], resolver: Resolutor) -> dict[str, list]:
    terminos_ref = {resolver(t["identificador"]) for t in ref.get("glosario", [])}
    actores_ref = {resolver(a["identificador"]) for a in ref.get("actores", [])}

    def clave_termino(t: dict[str, Any]) -> str:
        return resolver.primero_conocido(
            [t.get("identificador", ""), t.get("termino", ""), *t.get("sinonimos", [])], terminos_ref
        )

    def clave_actor(identificador: str, actores: list[dict[str, Any]]) -> str:
        actor = next((a for a in actores if a.get("identificador") == identificador), {})
        return resolver.primero_conocido([identificador, actor.get("nombre", "")], actores_ref)

    actores = cim.get("actores", [])
    glosario_ref = ref.get("glosario", [])
    return {
        "glosario": [clave_termino(t) for t in cim.get("glosario", [])],
        "actores": [clave_actor(a["identificador"], actores) for a in actores],
        "historias": [
            (
                clave_actor(h["actor"], actores),
                h.get("_clave_objeto") or termino_objeto(h.get("necesidad", ""), glosario_ref, resolver),
            )
            for h in cim.get("historias_usuario", [])
        ],
        "reglas": [
            (r.get("tipo"), frozenset(resolver(t) for t in r.get("terminos_glosario", [])))
            for r in cim.get("reglas_negocio", [])
        ],
    }


_INVERSA = {
    "uno_a_uno": "uno_a_uno",
    "muchos_a_muchos": "muchos_a_muchos",
    "uno_a_muchos": "muchos_a_uno",
    "muchos_a_uno": "uno_a_muchos",
}


def asociacion_canonica(origen: str, destino: str, cardinalidad: str) -> tuple[str, str, str]:
    """Una relacion y su inversa son la misma: se ordenan los extremos."""
    if origen <= destino:
        return origen, destino, cardinalidad
    return destino, origen, _INVERSA.get(cardinalidad, cardinalidad)


def claves_pim(pim: dict[str, Any], resolver: Resolutor) -> dict[str, list]:
    return {
        "clases": [resolver(e["identificador"]) for e in pim.get("entidades", [])],
        "atributos": [
            (resolver(e["identificador"]), resolver(a["nombre"]))
            for e in pim.get("entidades", [])
            for a in e.get("atributos", [])
        ],
        "asociaciones": [
            asociacion_canonica(resolver(r["origen"]), resolver(r["destino"]), r["cardinalidad"])
            for r in pim.get("relaciones", [])
        ],
    }


def ruta_normalizada(ruta: str) -> str:
    """Minusculas, sin barra final y con todo parametro como `{param}`."""
    ruta = re.sub(r"\{[^{}]*\}", "{param}", ruta.lower().strip())
    return ruta.rstrip("/") or "/"


def claves_psm(psm: dict[str, Any], resolver: Resolutor) -> dict[str, list]:
    rutas = [(r["metodo"], ruta_normalizada(r["ruta"])) for r in psm.get("rutas", [])]
    return {
        "modelos_orm": [resolver(t["origen_pim"]) for t in psm.get("tablas", [])],
        "rutas": rutas,
        "esquemas": [
            (r["metodo"], ruta_normalizada(r["ruta"]), direccion, resolver(campo))
            for r in psm.get("rutas", [])
            for direccion, campos in (
                ("entrada", r.get("esquema_entrada", [])),
                ("salida", r.get("esquema_salida", [])),
            )
            for campo in campos
        ],
    }


def acierto_de_multiplicidad(pim: dict[str, Any], ref: dict[str, Any], resolver: Resolutor) -> float | None:
    """Entre los pares de entidades relacionados en ambos, fraccion con la misma
    cardinalidad. Diagnostico: separa «relaciono lo correcto» de «con la
    multiplicidad correcta»."""

    def por_par(p: dict[str, Any]) -> dict[tuple[str, str], str]:
        pares = {}
        for r in p.get("relaciones", []):
            a, b, c = asociacion_canonica(resolver(r["origen"]), resolver(r["destino"]), r["cardinalidad"])
            pares[(a, b)] = c
        return pares

    generados, referencia = por_par(pim), por_par(ref)
    comunes = set(generados) & set(referencia)
    if not comunes:
        return None
    return sum(generados[p] == referencia[p] for p in comunes) / len(comunes)


# --------------------------------------------------------------------------
# Evaluacion de un artefacto
# --------------------------------------------------------------------------


def evaluar_artefacto(
    agente: str,
    artefacto: dict[str, Any],
    referencias: dict[str, dict[str, Any]],
    sinonimos: dict[str, str] | None = None,
) -> dict[str, Any]:
    """P, R y F1 por tipo de elemento, y el total de la capa (micro).

    Args:
        agente: CIM, PIM o PSM. El CODE se mide con la Macro-QA, no aqui.
        artefacto: el artefacto generado y aprobado por el Micro-QA.
        referencias: artefactos de referencia del caso (`cim`, `pim`, `psm`).
        sinonimos: tabla explicita del caso (`cargar_sinonimos`).
    """
    resolver = resolutor_de(referencias["cim"], sinonimos)
    if agente == "CIM":
        gen, ref = claves_cim(artefacto, referencias["cim"], resolver), claves_cim(
            referencias["cim"], referencias["cim"], resolver
        )
    elif agente == "PIM":
        gen, ref = claves_pim(artefacto, resolver), claves_pim(referencias["pim"], resolver)
    elif agente == "PSM":
        gen, ref = claves_psm(artefacto, resolver), claves_psm(referencias["psm"], resolver)
    else:
        raise ValueError(f"La calidad del agente {agente} no se mide con P/R/F1.")

    por_tipo = {tipo: puntuar(gen[tipo], ref[tipo]) for tipo in ref}
    total = sum(por_tipo.values(), Puntaje(0, 0, 0))
    resultado: dict[str, Any] = {
        "por_tipo": {tipo: p.a_dict() for tipo, p in por_tipo.items()},
        "total": total.a_dict(),
        # Media de las F1 por tipo: cada tipo pesa lo mismo, aunque tenga pocos elementos.
        "f1_macro": round(sum(p.f1 for p in por_tipo.values()) / len(por_tipo), 4),
    }
    if agente == "PIM":
        resultado["acierto_multiplicidad"] = acierto_de_multiplicidad(
            artefacto, referencias["pim"], resolver
        )
    return resultado
