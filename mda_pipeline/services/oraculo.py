"""Oraculo OCL: comprueba en la base que cada operacion cumplio sus postcondiciones (R2-F3b).

Antes la Macro-QA miraba solo el codigo HTTP, y un 200 con el estado equivocado contaba como
conforme. El oraculo evalua las postcondiciones del PIM sobre lo que quedo en la base.
"""

from __future__ import annotations

import json
import queue
import subprocess
import threading
from dataclasses import dataclass, field
from typing import Any, Protocol

from services.disposicion import disposicion_de
from services.ocl.sintaxis import ErrorOCL
from services.transformaciones.ocl_a_python import (
    Acceso,
    Col,
    Enlaces,
    Fila,
    Modelo,
    NoTraducible,
    Obj,
    Traductor,
    Val,
)
from services.transformaciones.pim_a_psm import _clave_de_instancia, naturaleza_de

RESULTADO = "__resultado__"


@dataclass
class Postcondicion:
    indice: int
    texto: str
    ocl: str | None
    codigo: str | None = None
    motivo: str | None = None  # por que no se traduce


@dataclass
class Contrato:
    """Lo que el oraculo comprueba de una operacion."""

    identificador: str
    cargas_previas: list[tuple[str, str]] = field(default_factory=list)
    previos: dict[str, str] = field(default_factory=dict)
    cargas: list[tuple[str, str]] = field(default_factory=list)
    postcondiciones: list[Postcondicion] = field(default_factory=list)
    tipos_entrada: dict[str, str] = field(default_factory=dict)
    # Campos de los elementos de una entrada de tipo lista (las lineas de un documento), por
    # su entidad: sin ellos, un precio de la peticion llega como texto y "10.00" != Decimal("10.00").
    tipos_elementos: dict[str, str] = field(default_factory=dict)
    tipos_resultado: dict[str, str] = field(default_factory=dict)


def _modelo_orm(pim: dict[str, Any], psm: dict[str, Any]) -> tuple[Modelo, Any]:
    """El modelo con las clases del ORM: el oraculo lee la base, en los dos estilos."""
    disposicion = disposicion_de(psm.get("estilo_arquitectonico"))
    modelo = Modelo.de(pim, psm)
    modelo.clases = {e: disposicion.clase_orm(c) for e, c in modelo.clases.items()}
    return modelo, disposicion


def contratos(psm: dict[str, Any], pim: dict[str, Any]) -> list[Contrato]:
    """Traduce las postcondiciones de cada operacion; las que no, con su motivo."""
    modelo, _ = _modelo_orm(pim, psm)
    entidades = {e["identificador"]: e for e in pim.get("entidades", [])}
    rutas = {r["origen_pim"]: r for r in psm.get("rutas", [])}
    resultado: list[Contrato] = []
    for operacion in pim.get("operaciones", []):
        contrato = Contrato(operacion["identificador"])
        dueno = operacion["entidad_propietaria"]
        salida = (rutas.get(operacion["identificador"]) or {}).get("esquema_salida", [])
        contrato.tipos_entrada = {e["nombre"]: str(e["tipo_logico"]) for e in operacion.get("entradas", [])}
        tipos_resultado = {c: modelo.tipo_columna(dueno, c) or "texto" for c in salida}
        tipos_resultado.update({c["nombre"]: str(c["tipo_logico"]) for c in operacion.get("resultado", []) or []})
        tipos_resultado[f"{dueno}_id"] = "referencia"
        contrato.tipos_resultado = {c: t for c, t in tipos_resultado.items() if c in salida or c == "id"}
        modelo.atributos[RESULTADO] = tipos_resultado

        variables: dict[str, tuple[str, Any]] = {}
        for entrada in operacion.get("entradas", []):
            nombre, tipo = entrada["nombre"], str(entrada["tipo_logico"])
            codigo = f'e.get("{nombre}")'
            if tipo == "lista":
                elemento = entrada.get("tipo_elemento") or ""
                variables[nombre] = (codigo, Col(Fila(elemento) if elemento in modelo.atributos else Val(elemento)))
                if elemento in modelo.atributos:
                    for columna in modelo.columnas.get(elemento, []):
                        contrato.tipos_elementos.setdefault(columna, "referencia")  # clave primaria o foranea
                    contrato.tipos_elementos.update(modelo.atributos[elemento])
            else:
                variables[nombre] = (codigo, Val(tipo))
        coleccion = bool(operacion.get("salida_es_coleccion"))
        variables["result"] = ("result", Col(Fila(RESULTADO)) if coleccion else Fila(RESULTADO))

        enlaces = Enlaces({"session", "e", "result", "previos", "resultados", "select", "Decimal"})
        objetivo = None
        naturaleza, _ = naturaleza_de(operacion)
        if dueno in modelo.tablas:
            if naturaleza.value == "creacion":
                if "id" in salida:
                    objetivo = enlaces.obtener(dueno, 'result.get("id")', exigida=True)
            elif dueno in entidades:
                clave = _clave_de_instancia(operacion, entidades[dueno])
                if clave and contrato.tipos_entrada.get(clave) in ("referencia", "entero"):
                    objetivo = enlaces.obtener(dueno, f'e.get("{clave}")', exigida=True)
        if objetivo is not None:
            variables["self"] = (objetivo.variable, Obj(dueno))

        traductor = Traductor(
            modelo, Acceso(False, modelo), enlaces, variables,
            objetivo=objetivo if naturaleza.value != "creacion" else None, postcondicion=True, oraculo=True,
        )
        for indice, condicion in enumerate(operacion.get("postcondiciones", [])):
            texto = condicion if isinstance(condicion, str) else condicion.get("texto", "")
            ocl = None if isinstance(condicion, str) else condicion.get("ocl")
            post = Postcondicion(indice, texto, ocl)
            if not ocl:
                post.motivo = "sin OCL"
            else:
                try:
                    expresion = traductor.traducir(traductor.arbol(ocl))
                    if expresion.tipo != Val("booleano"):
                        raise NoTraducible("no es una condicion booleana")
                    post.codigo = expresion.codigo
                except (NoTraducible, ErrorOCL, KeyError) as exc:
                    post.motivo = f"no traducible: {exc}"
            contrato.postcondiciones.append(post)

        contrato.cargas = [(e.variable, traductor.acceso.obtener(e.entidad, e.clave)) for e in enlaces.lista]
        contrato.cargas_previas = [(v, c) for v, c in contrato.cargas if "result" not in c]
        contrato.previos = dict(traductor.previos)
        resultado.append(contrato)
    return resultado


# --------------------------------------------------------------------------
# Programa que corre junto al sistema generado
# --------------------------------------------------------------------------

_CABECERA = '''"""Oraculo OCL del pipeline Agentic MDA. No forma parte del sistema generado."""
import json
import os
import sys
from datetime import date, datetime
from decimal import Decimal

sys.path.insert(0, os.getcwd())

from sqlalchemy import select  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
{importes}

TIPOS = {tipos}


def _valor(tipo, v):
    if v is None or isinstance(v, (list, dict)):
        return v
    try:
        if tipo == "fecha":
            return date.fromisoformat(str(v)[:10])
        if tipo == "fecha_hora":
            return datetime.fromisoformat(str(v).replace("Z", "+00:00")).replace(tzinfo=None)
        if tipo == "mes":
            # AAAA-MM: el primer dia del mes, como lo trata el codigo generado (M2).
            return date.fromisoformat(str(v)[:7] + "-01")
        if tipo == "decimal":
            return Decimal(str(v))
        if tipo in ("entero", "referencia"):
            return int(v)
        if tipo == "booleano" and isinstance(v, str):
            return v.lower() == "true"
    except (TypeError, ValueError, ArithmeticError):
        return v
    return v


class CampoNoEnviado(Exception):
    """Una postcondicion pide un campo que la linea enviada no trae (lo asigna el sistema)."""


class _LineaEnviada(dict):
    """Una linea tal como la envio la peticion. El oraculo solo ve la peticion, no la fila guardada:
    si una postcondicion pide un campo que la linea no trae (el importe o el precio vigente que copia
    el sistema), la condicion no se puede evaluar desde aqui y no debe contarse como incumplida."""

    def get(self, clave, defecto=None):
        if clave not in self:
            raise CampoNoEnviado(clave)
        return dict.get(self, clave)


def _tipar(valores, tipos):
    if isinstance(valores, list):
        return [_LineaEnviada(t) if isinstance(t, dict) else t for t in (_tipar(v, tipos) for v in valores)]
    if not isinstance(valores, dict):
        return valores
    # Las listas dentro de la entrada (las lineas de un documento) se tipan elemento a elemento.
    return {{k: _tipar(v, tipos) if isinstance(v, list) else _valor(tipos.get(k, ""), v) for k, v in valores.items()}}


def _evaluar(indice, condicion):
    try:
        return [indice, bool(condicion()), None]
    except CampoNoEnviado as exc:
        return [indice, None, f"no evaluable desde la peticion: las lineas no envian '{{exc.args[0]}}' (lo asigna el sistema)"]
    except Exception as exc:  # noqa: BLE001
        return [indice, None, f"{{type(exc).__name__}}: {{exc}}"[:300]]

'''

_BUCLE = '''

PREVIOS = {}


def main():
    for linea in sys.stdin:
        if not linea.strip():
            continue
        peticion = json.loads(linea)
        op = peticion["op"]
        tipos = TIPOS.get(op, {"e": {}, "r": {}})
        e = _tipar(peticion.get("e") or {}, tipos["e"])
        session = SessionLocal()
        try:
            if peticion["fase"] == "previo":
                funcion = FUNCIONES.get(op, (None, None))[0]
                PREVIOS[peticion.get("ficha")] = funcion(session, e) if funcion else {}
                respuesta = {"ok": True}
            else:
                funcion = FUNCIONES.get(op, (None, None))[1]
                result = _tipar(peticion.get("result"), tipos["r"])
                previos = PREVIOS.pop(peticion.get("ficha"), {})
                respuesta = {"ok": True, "resultados": funcion(session, e, result, previos) if funcion else []}
        except Exception as exc:  # noqa: BLE001
            respuesta = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:500]}
        finally:
            session.close()
        print(json.dumps(respuesta), flush=True)


if __name__ == "__main__":
    main()
'''


def _nombre_funcion(identificador: str) -> str:
    return identificador.replace("-", "_").lower()


def _cargas(cargas: list[tuple[str, str]]) -> list[str]:
    lineas = []
    for variable, codigo in cargas:
        lineas += [
            f"    {variable} = None",
            "    try:",
            f"        {variable} = {codigo}",
            "    except Exception:  # noqa: BLE001",
            "        pass",
        ]
    return lineas


def programa_oraculo(psm: dict[str, Any], pim: dict[str, Any]) -> str:
    """El programa del oraculo para este PSM y este PIM."""
    modelo, disposicion = _modelo_orm(pim, psm)
    lista = contratos(psm, pim)
    importes = "\n".join(
        f"from {disposicion.paquete_orm}.{modelo.modulos[e]} import {modelo.clases[e]}  # noqa: E402"
        for e in sorted(modelo.tablas)
    )
    # Los campos de las lineas se tipan con los mismos tipos que la entrada (_tipar recorre las
    # listas con el mismo mapa); un parametro de primer nivel manda si los nombres coinciden.
    tipos = {c.identificador: {"e": {**c.tipos_elementos, **c.tipos_entrada}, "r": c.tipos_resultado} for c in lista}
    partes = [_CABECERA.format(importes=importes, tipos=json.dumps(tipos, ensure_ascii=False, indent=1))]
    funciones = []
    for contrato in lista:
        nombre = _nombre_funcion(contrato.identificador)
        partes.append(f"\ndef previo_{nombre}(session, e):")
        partes += _cargas(contrato.cargas_previas)
        partes.append("    valores = {}")
        for variable, codigo in contrato.previos.items():
            partes += [
                "    try:",
                f"        valores[{variable!r}] = {codigo}",
                "    except Exception:  # noqa: BLE001",
                f"        valores[{variable!r}] = None",
            ]
        partes.append("    return valores\n")
        partes.append(f"\ndef post_{nombre}(session, e, result, previos):")
        partes += _cargas(contrato.cargas)
        for variable in contrato.previos:
            partes.append(f"    {variable} = previos.get({variable!r})")
        partes.append("    resultados = []")
        for post in contrato.postcondiciones:
            if post.codigo:
                partes.append(f"    resultados.append(_evaluar({post.indice}, lambda: {post.codigo}))")
        partes.append("    return resultados\n")
        funciones.append(f"    {contrato.identificador!r}: (previo_{nombre}, post_{nombre}),")
    partes.append("\nFUNCIONES = {\n" + "\n".join(funciones) + "\n}")
    partes.append(_BUCLE)
    return "\n".join(partes)


# --------------------------------------------------------------------------
# Cliente: habla con el programa por su entrada y su salida estandar
# --------------------------------------------------------------------------


class Oraculo(Protocol):
    def previo(self, op: str, e: dict[str, Any], ficha: int) -> None: ...

    def verificar(self, op: str, e: dict[str, Any], result: Any, ficha: int) -> list[list[Any]] | None: ...

    def cerrar(self) -> None: ...


class OraculoProceso:
    """El programa del oraculo en un proceso; cada peticion espera su respuesta con limite."""

    def __init__(self, comando: list[str], cwd: str | None = None, env: dict[str, str] | None = None,
                 tiempo_maximo: float = 20.0) -> None:
        self._tiempo = tiempo_maximo
        self._proceso = subprocess.Popen(
            comando, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1,
        )
        self._lineas: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._leer, daemon=True).start()
        self.error: str | None = None

    def _leer(self) -> None:
        assert self._proceso.stdout is not None
        for linea in self._proceso.stdout:
            self._lineas.put(linea)

    def _pedir(self, peticion: dict[str, Any]) -> dict[str, Any] | None:
        if self.error or self._proceso.poll() is not None:
            self.error = self.error or self._stderr()
            return None
        try:
            assert self._proceso.stdin is not None
            self._proceso.stdin.write(json.dumps(peticion, default=str) + "\n")
            self._proceso.stdin.flush()
            return json.loads(self._lineas.get(timeout=self._tiempo))
        except (queue.Empty, OSError, ValueError) as exc:
            self.error = f"{type(exc).__name__}: {exc} {self._stderr()}".strip()
            return None

    def _stderr(self) -> str:
        if self._proceso.poll() is None or self._proceso.stderr is None:
            return ""
        return self._proceso.stderr.read()[-1500:]

    def previo(self, op: str, e: dict[str, Any], ficha: int) -> None:
        self._pedir({"fase": "previo", "op": op, "e": e, "ficha": ficha})

    def verificar(self, op: str, e: dict[str, Any], result: Any, ficha: int) -> list[list[Any]] | None:
        respuesta = self._pedir({"fase": "post", "op": op, "e": e, "result": result, "ficha": ficha})
        if not respuesta or not respuesta.get("ok"):
            if respuesta:
                self.error = respuesta.get("error")
            return None
        return respuesta.get("resultados", [])

    def cerrar(self) -> None:
        try:
            if self._proceso.stdin:
                self._proceso.stdin.close()
            self._proceso.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            self._proceso.kill()
