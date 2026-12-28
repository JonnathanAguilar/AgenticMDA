"""Agente de aceptacion (capa DOCKER): convierte los criterios del usuario en pruebas (R2-F3b).

Tiene dos mitades: `planificar` (el agente traduce cada criterio a un escenario) y `ejecutar_plan`
(los escenarios se ejecutan contra el sistema, sin IA).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote

import httpx

from agents.prompts import Paquete
from schemas.layers.aceptacion import (
    REFERENCIA_EXISTENTE,
    REFERENCIA_LINEA,
    REFERENCIA_PASO,
    CausaCriterio,
    Espera,
    EstadoCriterio,
    PlanAceptacion,
    ResultadoCriterio,
    ResultadoPaso,
    contexto_aceptacion,
)
from schemas.layers.docker import motivo_de_rechazo, MotivoRechazo
from services.m2t_filtros import envia_por_query

_PARAMETRO = re.compile(r"{(\w+)}")


# --------------------------------------------------------------------------
# Peticion al agente
# --------------------------------------------------------------------------


def proyectar_historias(cim: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "identificador": h["identificador"],
            "necesidad": h.get("necesidad"),
            "criterios": {str(i + 1): c for i, c in enumerate(h.get("criterios_aceptacion", []))},
        }
        for h in cim.get("historias_usuario", [])
    ]


def proyectar_operaciones(pim: dict[str, Any], psm: dict[str, Any]) -> list[dict[str, Any]]:
    from services.transformaciones.detalle import elemento_de

    salidas = {r["origen_pim"]: r.get("esquema_salida", []) for r in psm.get("rutas", [])}
    detalles = {r["origen_pim"]: r.get("detalles", []) for r in psm.get("rutas", [])}
    atributos = {e["identificador"]: e.get("atributos", []) for e in pim.get("entidades", [])}
    operaciones = []
    for o in pim.get("operaciones", []):
        entradas = []
        for e in o.get("entradas", []):
            entrada = {"nombre": e["nombre"], "tipo": e["tipo_logico"], "obligatorio": e.get("obligatorio", True)}
            if e.get("tipo_elemento"):
                elemento = e["tipo_elemento"]
                entrada["tipo_elemento"] = elemento
                # El contrato del elemento (C2): sus claves foraneas y atributos de
                # entrada; los opcionales los completa el sistema.
                contrato = elemento_de(o, e, pim, psm)
                if contrato is not None:
                    entrada["campos_del_elemento"] = [
                        c.nombre if c.obligatorio else f"{c.nombre} (opcional: {c.nota})"
                        for c in contrato.campos
                    ]
                elif elemento in atributos:
                    entrada["campos_del_elemento"] = [a["nombre"] for a in atributos[elemento]]
            entradas.append(entrada)
        operaciones.append({
            "identificador": o["identificador"],
            "nombre": o["nombre"],
            "historia": o.get("origen_cim"),
            "descripcion": o.get("descripcion"),
            "entidad": o.get("entidad_propietaria"),
            "entradas": entradas,
            "devuelve_varios": bool(o.get("salida_es_coleccion")),
            "campos_de_la_respuesta": salidas.get(o["identificador"], []),
            # OE4 (F10): las lineas que la respuesta trae dentro, y como nombrar una en un paso posterior.
            **({"lineas_en_la_respuesta": {
                d["campo"]: f"lista de {d['entidad']}; en un paso posterior: '$pN.{d['campo']}[0].id'"
                for d in detalles.get(o["identificador"], [])
            }} if detalles.get(o["identificador"]) else {}),
            "precondiciones": [c.get("texto") if isinstance(c, dict) else c for c in o.get("precondiciones", [])],
        })
    return operaciones


def proyectar_entidades(pim: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "identificador": e["identificador"],
            "atributos": [
                {k: v for k, v in a.items() if k in ("nombre", "tipo_logico", "valores_admitidos", "valor_inicial") and v}
                for a in e.get("atributos", [])
            ],
            "unico": e.get("identificador_natural", []),
        }
        for e in pim.get("entidades", [])
    ]


def build_user_prompt(
    cim: dict[str, Any], pim: dict[str, Any], psm: dict[str, Any], existentes: list[str], paquete: Paquete
) -> str:
    def texto(valor: Any) -> str:
        return json.dumps(valor, indent=2, ensure_ascii=False)

    return paquete.user(
        historias=texto(proyectar_historias(cim)),
        operaciones=texto(proyectar_operaciones(pim, psm)),
        entidades=texto(proyectar_entidades(pim)),
        existentes=texto(existentes),
        hoy=hoy_del_negocio(),
    )


def hoy_del_negocio() -> str:
    """La fecha de hoy (AAAA-MM-DD) en la zona horaria del negocio, la misma del sistema generado."""
    from datetime import date, datetime
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    from config.settings import get_settings

    try:
        return datetime.now(ZoneInfo(get_settings().zona_horaria)).date().isoformat()
    except ZoneInfoNotFoundError:
        # Sin base de zonas horarias (Windows sin el paquete tzdata): la fecha local del
        # equipo, que corre en la zona del negocio.
        return date.today().isoformat()


def planificar(
    cim: dict[str, Any],
    pim: dict[str, Any],
    psm: dict[str, Any],
    existentes: list[str],
    paquete: Paquete,
    run_id: str | None = None,
    llm: Any = None,
) -> Any:
    """Pide al agente el plan de aceptacion y lo valida (con reparacion)."""
    from agents.base import invoke_with_repair
    from schemas.state import LayerName

    return invoke_with_repair(
        schema=PlanAceptacion,
        system_prompt=paquete.system(),
        user_prompt=build_user_prompt(cim, pim, psm, existentes, paquete),
        layer=LayerName.DOCKER,
        paquete=paquete,
        run_id=run_id,
        llm=llm,
        context=contexto_aceptacion(cim, pim, psm, existentes, hoy=hoy_del_negocio()),
    )


# --------------------------------------------------------------------------
# Ejecucion determinista
# --------------------------------------------------------------------------


def _resolver(valor: Any, respuestas: list[Any], existentes: dict[str, dict[str, Any]]) -> Any:
    if isinstance(valor, dict):
        return {k: _resolver(v, respuestas, existentes) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_resolver(v, respuestas, existentes) for v in valor]
    if not isinstance(valor, str):
        return valor
    linea = REFERENCIA_LINEA.match(valor)
    if linea:
        respuesta = respuestas[int(linea.group(1)) - 1]
        lineas = respuesta.get(linea.group(2)) if isinstance(respuesta, dict) else None
        indice = int(linea.group(3))
        if not isinstance(lineas, list) or len(lineas) <= indice or not isinstance(lineas[indice], dict):
            raise LookupError(f"la respuesta del paso {linea.group(1)} no trae la linea {indice} de '{linea.group(2)}'")
        if linea.group(4) not in lineas[indice]:
            raise LookupError(f"la linea {indice} del paso {linea.group(1)} no trae '{linea.group(4)}'")
        return lineas[indice][linea.group(4)]
    paso = REFERENCIA_PASO.match(valor)
    if paso:
        respuesta = respuestas[int(paso.group(1)) - 1]
        if isinstance(respuesta, list):
            respuesta = respuesta[0] if respuesta else {}
        if not isinstance(respuesta, dict) or paso.group(2) not in respuesta:
            raise LookupError(f"la respuesta del paso {paso.group(1)} no trae '{paso.group(2)}'")
        return respuesta[paso.group(2)]
    existente = REFERENCIA_EXISTENTE.match(valor)
    if existente:
        fila = existentes.get(existente.group(1)) or {}
        if existente.group(2) not in fila:
            raise LookupError(f"no hay una fila existente de '{existente.group(1)}'")
        return fila[existente.group(2)]
    return valor


def iguales(esperado: Any, obtenido: Any) -> bool:
    """Compara sin exigir el mismo tipo JSON: '10.50' y 10.5, 'true' y True, fechas por prefijo."""
    if esperado is None or obtenido is None:
        return esperado is obtenido
    if isinstance(esperado, bool) or isinstance(obtenido, bool):
        return str(esperado).lower() == str(obtenido).lower()
    try:
        return Decimal(str(esperado)) == Decimal(str(obtenido))
    except (InvalidOperation, ValueError):
        pass
    a, b = str(esperado).strip(), str(obtenido).strip()
    if a == b:
        return True
    # Fechas: '2026-10-12' frente a '2026-10-12T00:00:00'.
    return bool(re.match(r"^\d{4}-\d{2}-\d{2}", a)) and (b.startswith(a) or a.startswith(b))


def _comprobar(paso: Any, respuesta: Any, esperados: dict[str, Any] | None = None) -> str | None:
    """Por que la respuesta no es la esperada, o None si lo es."""
    esperados = paso.campos_esperados if esperados is None else esperados
    elementos = respuesta if isinstance(respuesta, list) else [respuesta]
    if paso.cantidad_esperada is not None and isinstance(respuesta, list) and len(respuesta) != paso.cantidad_esperada:
        return f"se esperaban {paso.cantidad_esperada} elementos y llegaron {len(respuesta)}"
    if not esperados:
        return None
    for elemento in elementos:
        if isinstance(elemento, dict) and all(
            campo in elemento and iguales(valor, elemento[campo]) for campo, valor in esperados.items()
        ):
            return None
    muestra = elementos[0] if elementos else None
    if isinstance(muestra, dict):
        diferencias = {
            c: {"esperado": v, "obtenido": muestra.get(c)}
            for c, v in esperados.items()
            if not iguales(v, muestra.get(c))
        }
        return f"campos distintos de lo esperado: {json.dumps(diferencias, ensure_ascii=False, default=str)}"
    return f"la respuesta no trae los campos esperados: {str(respuesta)[:200]}"


def causa_de_la_diferencia(escenario: Any, paso: Any, respuesta: Any) -> Any:
    """La cuenta mal hecha del escenario cuyo resultado correcto es lo que respondio el sistema (F11)."""
    from services.aritmetica import recalculado_coincide

    elementos = respuesta if isinstance(respuesta, list) else [respuesta]
    textos = [escenario.dado, escenario.cuando, escenario.entonces]
    for campo in paso.campos_esperados:
        for elemento in elementos:
            if isinstance(elemento, dict) and campo in elemento:
                cuenta = recalculado_coincide(textos, elemento[campo])
                if cuenta is not None:
                    return cuenta
    return None


def ejecutar_plan(
    plan: PlanAceptacion,
    cim: dict[str, Any],
    pim: dict[str, Any],
    psm: dict[str, Any],
    url_base: str,
    reiniciar: Callable[[Any], dict[str, dict[str, Any]]],
    tiempo_maximo: float = 15.0,
    transporte: httpx.BaseTransport | None = None,
    cliente: httpx.Client | None = None,
    encabezados: Callable[[str], dict[str, str]] | None = None,
    descartados: dict[tuple[str, int], str] | None = None,
) -> list[ResultadoCriterio]:
    """Ejecuta cada escenario con la base limpia y devuelve un resultado por criterio."""
    textos = {
        (h["identificador"], i + 1): c
        for h in cim.get("historias_usuario", [])
        for i, c in enumerate(h.get("criterios_aceptacion", []))
    }
    rutas = {r["origen_pim"]: r for r in psm.get("rutas", [])}
    operaciones = {o["identificador"]: o for o in pim.get("operaciones", [])}
    resultados: list[ResultadoCriterio] = []

    for no_verificable in plan.no_verificables:
        resultados.append(ResultadoCriterio(
            historia=no_verificable.historia, criterio=no_verificable.criterio,
            texto=textos.get((no_verificable.historia, no_verificable.criterio), ""),
            estado=EstadoCriterio.NO_VERIFICABLE, motivo=no_verificable.motivo,
        ))

    propio = cliente is None
    if cliente is None:
        cliente = httpx.Client(base_url=url_base, timeout=tiempo_maximo, transport=transporte)
    try:
        for escenario in plan.escenarios:
            base = {
                "historia": escenario.historia, "criterio": escenario.criterio,
                "texto": textos.get((escenario.historia, escenario.criterio), ""),
                "dado": escenario.dado, "cuando": escenario.cuando, "entonces": escenario.entonces,
            }
            try:
                existentes = reiniciar(escenario)
            except Exception as exc:  # noqa: BLE001
                resultados.append(ResultadoCriterio(
                    **base, estado=EstadoCriterio.NO_EJECUTADO, motivo=f"no se pudo limpiar la base: {exc}"
                ))
                continue
            respuestas: list[Any] = []
            pasos: list[ResultadoPaso] = []
            estado, motivo = EstadoCriterio.CUMPLE, None
            causa: CausaCriterio | None = None
            for numero, paso in enumerate(escenario.pasos, start=1):
                ruta = rutas[paso.operacion]
                try:
                    entradas = _resolver(paso.entradas, respuestas, existentes)
                except LookupError as exc:
                    pasos.append(ResultadoPaso(operacion=paso.operacion, correcto=False, detalle=str(exc)))
                    estado, motivo = EstadoCriterio.NO_CUMPLE, f"paso {numero}: {exc}"
                    break
                camino = _PARAMETRO.sub(lambda m: quote(str(entradas.get(m.group(1), "")), safe=""), ruta["ruta"])
                try:
                    cabeceras = encabezados(paso.operacion) if encabezados else None
                    if envia_por_query(ruta, operaciones[paso.operacion]):
                        respuesta = cliente.request(ruta["metodo"], camino, params={
                            k: v for k, v in entradas.items() if v is not None
                        }, headers=cabeceras)
                    else:
                        respuesta = cliente.request(ruta["metodo"], camino, json=entradas or None, headers=cabeceras)
                    codigo = respuesta.status_code
                    try:
                        cuerpo = respuesta.json()
                    except ValueError:
                        cuerpo = respuesta.text
                except httpx.HTTPError as exc:
                    pasos.append(ResultadoPaso(
                        operacion=paso.operacion, metodo=ruta["metodo"], ruta=camino, correcto=False,
                        detalle=f"sin respuesta: {exc}",
                    ))
                    estado, motivo = EstadoCriterio.NO_EJECUTADO, f"paso {numero}: el servicio no respondio"
                    break
                respuestas.append(cuerpo)
                if paso.espera is Espera.RECHAZO:
                    # Para el usuario, el sistema se nego tanto si aplico una regla como si
                    # la validacion de la peticion lo impidio (faltaba un dato obligatorio).
                    correcto = motivo_de_rechazo(codigo, cuerpo) in (MotivoRechazo.REGLA_NEGOCIO, MotivoRechazo.CONTRATO)
                    detalle = None if correcto else f"se esperaba que el sistema se negara y respondio {codigo}: {str(cuerpo)[:300]}"
                elif codigo != ruta.get("codigo_exito", 200):
                    correcto, detalle = False, f"se esperaba {ruta.get('codigo_exito', 200)} y respondio {codigo}: {str(cuerpo)[:300]}"
                else:
                    try:
                        esperados = _resolver(paso.campos_esperados, respuestas[:-1], existentes)
                        detalle = _comprobar(paso, cuerpo, esperados)
                    except LookupError as exc:
                        detalle = str(exc)
                    correcto = detalle is None
                pasos.append(ResultadoPaso(
                    operacion=paso.operacion, metodo=ruta["metodo"], ruta=camino, codigo=codigo,
                    correcto=correcto, detalle=detalle[:600] if detalle else None,
                ))
                if not correcto:
                    estado, motivo = EstadoCriterio.NO_CUMPLE, f"paso {numero} ({paso.operacion}): {detalle}"
                    if causa_de_la_diferencia(escenario, paso, cuerpo) is not None:
                        causa = CausaCriterio.CRITERIO_INCONSISTENTE
                        motivo = (
                            f"{motivo}. El sistema respondio el resultado correcto de la cuenta del propio "
                            "escenario: el valor esperado estaba mal calculado (criterio inconsistente)."
                        )
                    break
            resultados.append(ResultadoCriterio(
                **base, estado=estado, causa=causa, motivo=motivo[:600] if motivo else None, pasos=pasos
            ))
    finally:
        if propio:
            cliente.close()

    cubiertos = {(r.historia, r.criterio) for r in resultados}
    for (historia, criterio), texto in textos.items():
        if (historia, criterio) not in cubiertos:
            motivo = (descartados or {}).get((historia, criterio))
            resultados.append(ResultadoCriterio(
                historia=historia, criterio=criterio, texto=texto, estado=EstadoCriterio.NO_EJECUTADO,
                motivo=(f"el escenario del plan era incoherente: {motivo}" if motivo else "el plan no lo cubre")[:600],
            ))
    return sorted(resultados, key=lambda r: (r.historia, r.criterio))
