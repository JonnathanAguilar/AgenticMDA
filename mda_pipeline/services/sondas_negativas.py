"""Sondas negativas de las reglas del negocio (Macro-QA, primera corrida del OE4).

Las sondas de la Macro-QA comprueban que cada ruta haga lo que debe con datos validos; la
corrida del 9-nov mostro que eso no basta: la venta aceptaba un precio rebajado, un producto
dado de baja, un precio negativo y devoluciones por encima de lo vendido, y ninguna sonda lo
intento. Aqui cada peticion que una sonda logro hacer aceptar se repite alterada de una forma
que el negocio prohibe, y se espera el rechazo.

Las familias se deducen del metamodelo, sin LLM y sin conocer el dominio:

- valor_negativo: un numero que el usuario ingresa (precio, cantidad) no puede ser negativo.
- referencia_dada_de_baja: un alta no puede usar una fila que su baja logica dejo inactiva.
- fecha_vencida: si una precondicion compara una fecha de la fila referenciada con `ahora`,
  una fila con esa fecha en el pasado no se puede usar.
- tope_acumulado: si una precondicion acota la entrada con un valor de la fila referenciada
  (lo devuelto frente a lo vendido), repetir el alta debe rechazarse antes de exceder el tope.
- campo_derivado: un valor que el sistema asigna o copia (el consecutivo, el precio vigente)
  no se toma de la peticion aunque el cliente lo envie.

Se cuentan aparte, como los permisos (C5): la tasa real sigue midiendo las mismas rutas.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

# (metodo, ruta, cuerpo) -> (codigo, contenido)
Enviar = Callable[[str, str, dict[str, Any] | None, str], tuple[int | None, Any]]

FAMILIAS = ("valor_negativo", "referencia_dada_de_baja", "fecha_vencida", "tope_acumulado", "campo_derivado")
REPETICIONES_MAXIMAS = 12
_VALOR_AJENO_NUMERO = "0.01"
_CONSECUTIVO_AJENO = 987654


@dataclass
class Aceptada:
    """Una peticion de alta que una sonda logro hacer aceptar."""

    origen_pim: str
    entidad: str
    metodo: str
    ruta: str
    cuerpo: dict[str, Any]
    respuesta: Any = None


@dataclass
class ResultadoNegativo:
    familia: str
    origen_pim: str
    metodo: str
    ruta: str
    mutacion: str
    codigo_obtenido: int | None
    conforme: bool
    detalle: str = ""

    def como_dict(self) -> dict[str, Any]:
        return {
            "familia": self.familia, "origen_pim": self.origen_pim, "metodo": self.metodo,
            "ruta": self.ruta, "mutacion": self.mutacion, "codigo_obtenido": self.codigo_obtenido,
            "conforme": self.conforme, "detalle": self.detalle[:500],
        }


@dataclass
class Contexto:
    pim: dict[str, Any]
    psm: dict[str, Any]
    aceptadas: list[Aceptada]
    # entidad -> id de la fila que la sonda de baja dejo inactiva (o borro).
    bajas: dict[str, Any] = field(default_factory=dict)
    hoy: Any = None

    @property
    def operaciones(self) -> dict[str, dict[str, Any]]:
        return {o["identificador"]: o for o in self.pim.get("operaciones", [])}

    @property
    def entidades(self) -> dict[str, dict[str, Any]]:
        return {e["identificador"]: e for e in self.pim.get("entidades", [])}


def ejecutar(contexto: Contexto, enviar: Enviar) -> list[ResultadoNegativo]:
    """Todas las familias, en orden; cada una solo donde el modelo la sustenta."""
    resultados: list[ResultadoNegativo] = []
    resultados += _valores_negativos(contexto, enviar)
    resultados += _referencias_dadas_de_baja(contexto, enviar)
    resultados += _fechas_vencidas(contexto, enviar)
    resultados += _campos_derivados(contexto, enviar)
    # Al final: repite altas y cambia existencias.
    resultados += _topes_acumulados(contexto, enviar)
    return resultados


# --------------------------------------------------------------------------
# Lo que el modelo dice de cada entrada
# --------------------------------------------------------------------------


def _numericas(operacion: dict[str, Any], entidades: dict[str, dict[str, Any]]) -> list[tuple[str | None, str]]:
    """(lista o None, campo) de los numeros que el usuario ingresa en un alta."""
    numericas: list[tuple[str | None, str]] = []
    for entrada in operacion.get("entradas", []):
        tipo = str(entrada.get("tipo_logico"))
        if tipo in ("decimal", "entero") and not entrada["nombre"].endswith("_id"):
            numericas.append((None, entrada["nombre"]))
        elif tipo == "lista" and entrada.get("tipo_elemento") in entidades:
            for atributo in entidades[entrada["tipo_elemento"]].get("atributos", []):
                if str(atributo.get("tipo_logico")) in ("decimal", "entero"):
                    numericas.append((entrada["nombre"], atributo["nombre"]))
    return numericas


def _baja_logica(pim: dict[str, Any], entidad: str) -> bool:
    """La baja de la entidad cambia su estado y la fila sigue existiendo."""
    for operacion in pim.get("operaciones", []):
        if operacion.get("entidad_propietaria") != entidad or operacion.get("naturaleza") != "eliminacion":
            continue
        textos = " ".join(_ocl(c) for c in operacion.get("postcondiciones", []))
        if re.search(r"self\.\w+\s*=\s*('|true\b|false\b)", textos) and "excludes(self)" not in textos:
            return True
    return False


def _ocl(condicion: Any) -> str:
    return condicion if isinstance(condicion, str) else (condicion.get("ocl") or "")


def _referencias(cuerpo: dict[str, Any], entidad: str) -> list[tuple[str | None, int | None, str]]:
    """Donde el cuerpo nombra una fila de `entidad`: (lista, indice, campo)."""
    clave = f"{entidad}_id"
    lugares: list[tuple[str | None, int | None, str]] = []
    for nombre, valor in cuerpo.items():
        if nombre == clave:
            lugares.append((None, None, nombre))
        elif isinstance(valor, list):
            for indice, elemento in enumerate(valor):
                if isinstance(elemento, dict) and clave in elemento:
                    lugares.append((nombre, indice, clave))
    return lugares


_REENVIOS = iter(range(1, 10**6))


def _variar(valor: Any) -> Any:
    """Los textos sinteticos con otro sufijo: un rechazo por fila repetida no es la regla que se prueba."""
    if isinstance(valor, str) and valor.startswith(("sonda-", "borra-")):
        return f"{valor}-n{next(_REENVIOS)}"[:60]
    if isinstance(valor, list):
        return [_variar(v) for v in valor]
    if isinstance(valor, dict):
        return {k: _variar(v) for k, v in valor.items()}
    return valor


def _poner(cuerpo: dict[str, Any], lista: str | None, indice: int | None, campo: str, valor: Any) -> dict[str, Any]:
    nuevo = _variar(copy.deepcopy(cuerpo))
    if lista is None:
        nuevo[campo] = valor
    else:
        elementos = nuevo.get(lista) or [{}]
        elementos[indice or 0][campo] = valor
        nuevo[lista] = elementos
    return nuevo


def _rechazo(codigo: int | None) -> bool:
    return codigo is not None and 400 <= codigo < 500 and codigo not in (401, 403, 404, 405)


def _resultado(
    familia: str, aceptada: Aceptada, mutacion: str, codigo: int | None, contenido: Any,
    conforme: bool | None = None, detalle: str | None = None,
) -> ResultadoNegativo:
    ok = _rechazo(codigo) if conforme is None else conforme
    if detalle is None:
        detalle = (
            "el sistema se nego, como manda la regla" if ok
            else f"el sistema acepto lo que el negocio prohibe (respondio {codigo}): {str(contenido)[:240]}"
        )
    return ResultadoNegativo(familia, aceptada.origen_pim, aceptada.metodo, aceptada.ruta, mutacion, codigo, ok, detalle)


# --------------------------------------------------------------------------
# Familias
# --------------------------------------------------------------------------


def _valores_negativos(contexto: Contexto, enviar: Enviar) -> list[ResultadoNegativo]:
    resultados = []
    for aceptada in contexto.aceptadas:
        operacion = contexto.operaciones.get(aceptada.origen_pim) or {}
        for lista, campo in _numericas(operacion, contexto.entidades):
            presente = campo in aceptada.cuerpo if lista is None else any(
                isinstance(e, dict) and campo in e for e in aceptada.cuerpo.get(lista) or []
            )
            if not presente:
                continue
            cuerpo = _poner(aceptada.cuerpo, lista, 0, campo, "-1")
            codigo, contenido = enviar(aceptada.metodo, aceptada.ruta, cuerpo, aceptada.origen_pim)
            donde = f"{lista}[0].{campo}" if lista else campo
            resultados.append(_resultado("valor_negativo", aceptada, f"{donde} = -1", codigo, contenido))
    return resultados


def _referencias_dadas_de_baja(contexto: Contexto, enviar: Enviar) -> list[ResultadoNegativo]:
    resultados = []
    for entidad, identificador in contexto.bajas.items():
        if not _baja_logica(contexto.pim, entidad):
            continue
        for aceptada in contexto.aceptadas:
            if aceptada.entidad == entidad:
                continue
            for lista, indice, campo in _referencias(aceptada.cuerpo, entidad):
                cuerpo = _poner(aceptada.cuerpo, lista, indice, campo, identificador)
                codigo, contenido = enviar(aceptada.metodo, aceptada.ruta, cuerpo, aceptada.origen_pim)
                donde = f"{lista}[{indice}].{campo}" if lista else campo
                resultados.append(_resultado(
                    "referencia_dada_de_baja", aceptada, f"{donde} = {identificador} ({entidad} dado de baja)",
                    codigo, contenido,
                ))
    return resultados


def _fechas_comparadas_con_ahora(pim: dict[str, Any]) -> dict[str, dict[str, set[str]]]:
    """entidad -> atributo de fecha -> operaciones cuya precondicion lo compara con `ahora`.

    Solo esas operaciones prohiben la fila vencida: dar de baja un producto vencido es
    justamente lo que el negocio quiere hacer.
    """
    entidades = {e["identificador"]: e for e in pim.get("entidades", [])}
    fechas: dict[str, dict[str, set[str]]] = {}
    for operacion in pim.get("operaciones", []):
        for condicion in operacion.get("precondiciones", []):
            ocl = _ocl(condicion)
            if "ahora" not in ocl:
                continue
            for entidad, datos in entidades.items():
                if entidad == operacion.get("entidad_propietaria") or f"{entidad}.allInstances()" not in ocl:
                    continue
                for atributo in datos.get("atributos", []):
                    if str(atributo.get("tipo_logico")) in ("fecha", "fecha_hora") and re.search(
                        rf"\.{re.escape(atributo['nombre'])}\b", ocl
                    ):
                        fechas.setdefault(entidad, {}).setdefault(atributo["nombre"], set()).add(
                            operacion["identificador"]
                        )
    return fechas


def _fechas_vencidas(contexto: Contexto, enviar: Enviar) -> list[ResultadoNegativo]:
    resultados = []
    if contexto.hoy is None:
        return resultados
    ayer = (contexto.hoy - timedelta(days=1)).date().isoformat()
    for entidad, atributos in _fechas_comparadas_con_ahora(contexto.pim).items():
        alta = next((a for a in contexto.aceptadas if a.entidad == entidad), None)
        if alta is None:
            continue
        natural = contexto.entidades.get(entidad, {}).get("identificador_natural") or []
        for atributo, operaciones in sorted(atributos.items()):
            if atributo not in alta.cuerpo:
                continue
            cuerpo = _variar(copy.deepcopy(alta.cuerpo))
            cuerpo[atributo] = ayer
            for nombre in natural:
                if isinstance(cuerpo.get(nombre), str):
                    cuerpo[nombre] = f"{cuerpo[nombre]}-vencido"[:60]
            codigo, contenido = enviar(alta.metodo, alta.ruta, cuerpo, alta.origen_pim)
            if codigo is None or not 200 <= codigo < 300 or not isinstance(contenido, dict) or "id" not in contenido:
                continue  # el alta misma rechaza la fecha pasada: no hay fila vencida que usar
            vencida = contenido["id"]
            for aceptada in contexto.aceptadas:
                if aceptada.entidad == entidad or aceptada.origen_pim not in operaciones:
                    continue
                for lista, indice, campo in _referencias(aceptada.cuerpo, entidad):
                    mutado = _poner(aceptada.cuerpo, lista, indice, campo, vencida)
                    codigo2, contenido2 = enviar(aceptada.metodo, aceptada.ruta, mutado, aceptada.origen_pim)
                    donde = f"{lista}[{indice}].{campo}" if lista else campo
                    resultados.append(_resultado(
                        "fecha_vencida", aceptada, f"{donde} = {vencida} ({entidad} con {atributo} = {ayer})",
                        codigo2, contenido2,
                    ))
    return resultados


def _derivados(contexto: Contexto, operacion: dict[str, Any]) -> list[tuple[str | None, str, Any]]:
    """(lista o None, campo, valor ajeno) de lo que el sistema asigna y el cliente no envia."""
    from services.transformaciones.detalle import elemento_de

    derivados: list[tuple[str | None, str, Any]] = []
    propia = contexto.entidades.get(operacion.get("entidad_propietaria") or "", {})
    entradas = {e["nombre"] for e in operacion.get("entradas", [])}
    for atributo in propia.get("atributos", []):
        if atributo.get("valor_inicial") == "consecutivo" and atributo["nombre"] not in entradas:
            derivados.append((None, atributo["nombre"], _CONSECUTIVO_AJENO))
    for entrada in operacion.get("entradas", []):
        contrato = elemento_de(operacion, entrada, contexto.pim, contexto.psm) if contexto.psm else None
        if contrato is None:
            continue
        for calculado in contrato.calculados:
            if calculado.regla == "copia":
                derivados.append((entrada["nombre"], calculado.nombre, _VALOR_AJENO_NUMERO))
    return derivados


def _aparece(contenido: Any, campo: str, valor: Any) -> bool:
    """El valor ajeno llego a la respuesta (en la fila o en sus lineas)."""
    from decimal import Decimal, InvalidOperation

    def igual(a: Any) -> bool:
        try:
            return Decimal(str(a)) == Decimal(str(valor))
        except (InvalidOperation, ValueError):
            return str(a) == str(valor)

    if isinstance(contenido, dict):
        if campo in contenido and igual(contenido[campo]):
            return True
        return any(_aparece(v, campo, valor) for v in contenido.values() if isinstance(v, (list, dict)))
    if isinstance(contenido, list):
        return any(_aparece(v, campo, valor) for v in contenido)
    return False


def _campos_derivados(contexto: Contexto, enviar: Enviar) -> list[ResultadoNegativo]:
    resultados = []
    for aceptada in contexto.aceptadas:
        operacion = contexto.operaciones.get(aceptada.origen_pim) or {}
        for lista, campo, ajeno in _derivados(contexto, operacion):
            if lista is not None and not aceptada.cuerpo.get(lista):
                continue
            cuerpo = _poner(aceptada.cuerpo, lista, 0, campo, ajeno)
            codigo, contenido = enviar(aceptada.metodo, aceptada.ruta, cuerpo, aceptada.origen_pim)
            donde = f"{lista}[0].{campo}" if lista else campo
            if _rechazo(codigo):
                conforme, detalle = True, "el sistema rechazo el valor enviado"
            elif codigo is not None and 200 <= codigo < 300:
                conforme = not _aparece(contenido, campo, ajeno)
                detalle = (
                    "el sistema ignoro el valor enviado y puso el suyo" if conforme
                    else f"el sistema guardo el valor que envio el cliente ({ajeno})"
                )
            else:
                conforme, detalle = False, f"respondio {codigo}: {str(contenido)[:240]}"
            resultados.append(_resultado(
                "campo_derivado", aceptada, f"{donde} = {ajeno} (lo asigna el sistema)", codigo, contenido,
                conforme=conforme, detalle=detalle,
            ))
    return resultados


_COMPARACION = re.compile(r"(<=|>=|<|>)")


def _acotadas(pim: dict[str, Any]) -> dict[str, str]:
    """operacion -> precondicion que acota una entrada numerica con la fila que referencia."""
    acotadas = {}
    for operacion in pim.get("operaciones", []):
        if operacion.get("naturaleza") != "creacion":
            continue
        numericas = {e["nombre"] for e in operacion.get("entradas", []) if str(e.get("tipo_logico")) in ("decimal", "entero")}
        referencias = {e["nombre"] for e in operacion.get("entradas", []) if str(e.get("tipo_logico")) == "referencia"}
        modificados = set(
            re.findall(r"\.(\w+)@pre", " ".join(_ocl(c) for c in operacion.get("postcondiciones", [])))
        )
        for condicion in operacion.get("precondiciones", []):
            ocl = _ocl(condicion)
            if not _COMPARACION.search(ocl) or "allInstances()->any(" not in ocl:
                continue
            # Un tope que la propia operacion descuenta (la existencia en una baja) no es
            # acumulado: repetir la baja consume la existencia, no supera un registro.
            if set(re.findall(r"\)\.(\w+)", ocl)) & modificados:
                continue
            if any(re.search(rf"\b{re.escape(n)}\b", ocl) for n in numericas) and any(
                re.search(rf"=\s*{re.escape(r)}\b", ocl) for r in referencias
            ):
                acotadas[operacion["identificador"]] = ocl
                break
    return acotadas


def _topes_acumulados(contexto: Contexto, enviar: Enviar) -> list[ResultadoNegativo]:
    resultados = []
    acotadas = _acotadas(contexto.pim)
    for aceptada in contexto.aceptadas:
        if aceptada.origen_pim not in acotadas:
            continue
        rechazo, ultimo = None, (None, None)
        for repeticion in range(1, REPETICIONES_MAXIMAS + 1):
            codigo, contenido = enviar(aceptada.metodo, aceptada.ruta, _variar(copy.deepcopy(aceptada.cuerpo)), aceptada.origen_pim)
            ultimo = (codigo, contenido)
            if _rechazo(codigo):
                rechazo = repeticion
                break
        conforme = rechazo is not None
        detalle = (
            f"tras {rechazo - 1} repeticiones aceptadas, la siguiente excedia el tope y se rechazo"
            if conforme
            else f"se aceptaron {REPETICIONES_MAXIMAS} repeticiones de la misma alta: el tope no cuenta lo ya registrado"
        )
        resultados.append(_resultado(
            "tope_acumulado", aceptada, f"repetir el alta aceptada hasta {REPETICIONES_MAXIMAS} veces",
            ultimo[0], ultimo[1], conforme=conforme, detalle=detalle,
        ))
    return resultados
