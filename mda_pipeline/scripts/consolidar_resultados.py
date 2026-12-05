"""Consolida los resultados de la tesis para la pagina «Resultados» de la plataforma."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
REPO = RAIZ.parent
sys.path.insert(0, str(RAIZ))
REGRESION = REPO / "evaluacion" / "regresion"
RESULTADOS = RAIZ / "benchmarks" / "resultados"
SALIDA = RESULTADOS / "resultados.json"


def _modulo_regresion() -> Any:
    """`evaluacion/herramientas/regresion.py`: la misma fila por corrida que la tabla de `regresion.md`."""
    especificacion = importlib.util.spec_from_file_location("regresion", REPO / "evaluacion" / "herramientas" / "regresion.py")
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)
    return modulo


# Etapas del instrumento: entre una y otra cambian los casos o lo que se mide, y la pagina
# no compara a traves del corte.
ETAPAS = {
    "v1": "Casos v1 (simple, medio, complejo) · tasa real de C1",
    "v2": "Seis casos v2 con criterios del dueño congelados · tasa semántica y aceptación (M5)",
    "v2b": "Oráculo y traductor OCL corregidos (M5b): misma medida, instrumento más fiel",
}

# Las fases de la regresion, en orden, con su titulo (evaluacion/herramientas/regresion.md). Las
# variantes de un lote (C2-pim5, M0-haiku...) no son fases: quedan fuera.
FASES: list[tuple[str, str, str]] = [
    ("C2", "Cabecera–detalle", "v1"),
    ("C3", "Bucle del CODE con memoria", "v1"),
    ("C2b", "Arreglos de C2", "v1"),
    ("C4", "Chat y ejecución desde un CIM aprobado", "v1"),
    ("C5", "Roles por plantilla", "v1"),
    ("C6", "Frontend genérico por patrones", "v1"),
    ("C7", "Informes y endurecimiento", "v1"),
    ("M0", "Motor multiproveedor", "v1"),
    ("M1", "MDA estricto: código solo desde el PSM", "v1"),
    ("M2", "Semántica del PIM", "v1"),
    ("M3", "PIM mejor de N", "v1"),
    ("M4", "Reparación en ejecución", "v1"),
    ("M5", "Medición honesta: línea base de seis casos", "v2"),
    ("M5b", "Oráculo y traductor OCL · vuelta 1", "v2b"),
    ("M5b2", "Oráculo y traductor OCL · vuelta 2", "v2b"),
    ("M5b3", "Oráculo y traductor OCL · vuelta 3", "v2b"),
    ("M5b4", "Oráculo y traductor OCL · vuelta 4", "v2b"),
    ("M5b5", "Oráculo y traductor OCL · cierre", "v2b"),
    # Lote de verificacion del 22-oct (evaluacion/herramientas/lote_verificacion.sh), antes del congelamiento.
    ("M6", "Verificación antes del congelamiento", "v2b"),
    ("M6hex", "Verificación en hexagonal, con el mismo PIM que M6", "v2b"),
    # Repeticion tras ADR-053 (responsable implicito y atribucion en la persistencia).
    ("M6v2", "Verificación tras el responsable implícito y las cuentas de la plataforma (ADR-053, ADR-054)", "v2b"),
    ("M6v2hex", "Hexagonal tras ADR-053 y ADR-054, con el mismo PIM que M6v2", "v2b"),
    # Tras ADR-055: el caso simple medido de nuevo (oraculo) y la farmacia repetida (regla).
    ("M6v2or", "Simple con el oráculo corregido, desde el PIM de M6v2 (ADR-055)", "v2b"),
    ("M6v2f", "Farmacia tras las referencias coherentes (ADR-055)", "v2b"),
    ("M6v2fhex", "Farmacia en hexagonal, con el mismo PIM que M6v2f", "v2b"),
    # M6v2f agoto los tres intentos del PIM; se repite con la precondicion exacta en el mensaje.
    ("M6v2g", "Farmacia con la precondición exacta en el rechazo (ADR-055)", "v2b"),
    ("M6v2ghex", "Farmacia en hexagonal, con el mismo PIM que M6v2g", "v2b"),
    # M6v2g tambien agoto la cota (el agente oscila al reparar); se repite con la misma cota.
    ("M6v2h", "Farmacia, tercera repetición con la cota de 3 intentos", "v2b"),
    ("M6v2hhex", "Farmacia en hexagonal, con el mismo PIM que M6v2h", "v2b"),
    # Tras mover el identificador natural a las reglas del PIM y decir donde va la historia de ingresar.
    ("M6v2i", "Farmacia con todos los problemas del PIM en el primer rechazo (ADR-055)", "v2b"),
    ("M6v2ihex", "Farmacia en hexagonal, con el mismo PIM que M6v2i", "v2b"),
    # Ultima repeticion acordada: con la regla de acumulados con @pre.
    ("M6v2j", "Farmacia con los acumulados con @pre (ADR-055)", "v2b"),
    ("M6v2jhex", "Farmacia en hexagonal, con el mismo PIM que M6v2j", "v2b"),
]

# Lo que aun no esta en FASES pero ya corrio (p. ej. la regresion de verificacion del 22-oct)
# entra al final con la etapa vigente. Las repeticiones sueltas de un caso no son fases.
ETAPA_VIGENTE = "v2b"
REPETICIONES = {"M5b3r"}

CASOS = {
    "simple": "Tienda de barrio",
    "tienda_mascotas": "Tienda de mascotas",
    "medio": "Facturación de tienda",
    "kardex_llantas": "Kárdex de llantas",
    "complejo": "Inventario con proveedores",
    "farmacia": "Farmacia",
}


def _leer(ruta: Path) -> Any:
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else None


def _media(valores: list[float | None]) -> float | None:
    presentes = [v for v in valores if v is not None]
    return round(fmean(presentes), 4) if presentes else None


def _aceptacion(informe: dict[str, Any] | None) -> tuple[int, int] | None:
    """(cumplidos, total). Con criterios congelados el total son TODOS los del caso."""
    acept = (informe or {}).get("aceptacion") or {}
    if not acept:
        return None
    criterios = acept.get("criterios") or []
    cumplidos = sum(1 for c in criterios if c.get("estado") == "cumple") if criterios else acept.get("cumplidos", 0)
    total = len(criterios) if acept.get("congelados") else cumplidos + (acept.get("no_cumplidos") or 0)
    return (cumplidos, total) if total else None


def trazabilidad(carpeta: Path) -> dict[str, Any] | None:
    """La cadena de cada requisito funcional en una corrida, hasta su ruta conforme."""
    cim = _leer(carpeta / "cim.json")
    pim = _leer(carpeta / "pim.json")
    if not cim or not pim:
        return None
    code = _leer(carpeta / "code.json") or {}
    informe = _leer(carpeta / "docker_report.json")
    historias = {h["identificador"] for h in cim.get("historias_usuario", [])}
    operaciones: dict[str, list[str]] = {}
    for operacion in pim.get("operaciones", []):
        for historia in [operacion.get("origen_cim"), *(operacion.get("otras_historias") or [])]:
            if historia:
                operaciones.setdefault(historia, []).append(operacion["identificador"])
    sondas: dict[str, list[str]] = {}
    for sonda in (informe or {}).get("sondas", []):
        if sonda.get("origen_pim"):
            sondas.setdefault(sonda["origen_pim"], []).append(sonda.get("clasificacion"))

    conteo = {"requisitos": 0, "con_historia": 0, "con_operacion": 0, "con_ruta": 0, "conformes": 0}
    for requisito in cim.get("requisitos_funcionales", []):
        conteo["requisitos"] += 1
        suyas = [h for h in requisito.get("historias") or [] if h in historias]
        if not suyas:
            continue
        conteo["con_historia"] += 1
        if not all(operaciones.get(h) for h in suyas):
            continue
        conteo["con_operacion"] += 1
        ops = {o for h in suyas for o in operaciones[h]}
        if informe is None or not all(sondas.get(o) for o in ops):
            continue
        conteo["con_ruta"] += 1
        if all(c == "conforme" for o in ops for c in sondas[o]):
            conteo["conformes"] += 1

    cuerpos = {"plantilla": 0, "ocl": 0, "llm": 0}
    for cuerpo in code.get("cuerpos", []):
        if cuerpo.get("origen") in cuerpos:
            cuerpos[cuerpo["origen"]] += 1
    aceptacion = _aceptacion(informe)
    return {
        **conteo,
        "con_docker": informe is not None,
        "cuerpos": cuerpos,
        "criterios": {"cumplidos": aceptacion[0], "total": aceptacion[1]} if aceptacion else None,
    }


def _estado(nombre: str) -> str:
    """El valor de `RunStatus` («completado»): la regresion guarda su nombre («completed»)."""
    from schemas.state import RunStatus

    try:
        return RunStatus[nombre.upper()].value
    except KeyError:
        return nombre


def _corrida(regresion: Any, caso: str, nombre: str, carpeta: Path) -> dict[str, Any]:
    fila = regresion._fila(caso, nombre, carpeta)
    resumen = _leer(carpeta / "resumen.json") or {}
    aceptacion = _aceptacion(_leer(carpeta / "docker_report.json"))
    return {
        "corrida": nombre,
        "estado": _estado(fila["estado"]),
        "nivel_docker": fila["nivel_docker"],
        "rutas": fila["rutas"],
        "conformes": fila["conformes"],
        "tasa_real": fila["tasa_real"],
        "tasa_semantica": fila["tasa_semantica"],
        "aceptacion": round(aceptacion[0] / aceptacion[1], 4) if aceptacion else None,
        "criterios": f"{aceptacion[0]}/{aceptacion[1]}" if aceptacion else None,
        # Antes de M5 el plan de aceptacion escribia sus criterios en cada corrida: esa
        # aceptacion no se compara con la de los criterios congelados del dueno.
        "criterios_congelados": bool(((_leer(carpeta / "docker_report.json") or {}).get("aceptacion") or {}).get("congelados")),
        "costo_usd": fila["costo"],
        # Desde el lote del 22-oct: con que estilo corrio y, si arranco en el PSM, de que corrida.
        "estilo": resumen.get("estilo") or "por_capas",
        "semilla": resumen.get("semilla"),
        "segundos": resumen.get("segundos"),
        "inicio": resumen.get("inicio_utc"),
        "trazabilidad": trazabilidad(carpeta),
    }


def _fase(regresion: Any, fase: str, titulo: str, etapa: str) -> dict[str, Any] | None:
    base = REGRESION / fase
    if (base / "artefactos").is_dir():
        base = base / "artefactos"
    if not base.is_dir():
        return None
    casos = []
    for caso in regresion._casos_de(base):
        corridas = [
            _corrida(regresion, caso, d.name, d)
            for d in sorted(base.joinpath(caso).glob("c*"))
            if d.is_dir() and (d / "resumen.json").is_file()
        ]
        if not corridas:
            continue
        casos.append({
            "caso": caso,
            "nombre": CASOS.get(caso, caso),
            "corridas": corridas,
            "completas": sum(1 for c in corridas if c["estado"] == "completado"),
            "tasa_real": _media([c["tasa_real"] for c in corridas]),
            "tasa_semantica": _media([c["tasa_semantica"] for c in corridas]),
            "aceptacion": _media([c["aceptacion"] for c in corridas]),
            "nivel_docker": _media([c["nivel_docker"] for c in corridas]),
            "costo_usd": _media([c["costo_usd"] for c in corridas]),
        })
    if not casos:
        return None
    # Lo que el agente ARQ recomendaria para el PIM de cada caso (diagnostico/arq/prueba_arq.py).
    arq = _leer(REGRESION / f"{fase}.arq.json")
    if arq:
        recomendado = {r["caso"]: r.get("recomendado") for r in arq.get("recomendaciones", []) if r.get("variante") == "base"}
        for caso in casos:
            caso["recomendacion_arq"] = recomendado.get(caso["caso"])
    inicios = [c["inicio"] for caso in casos for c in caso["corridas"] if c["inicio"]]
    return {"fase": fase, "titulo": titulo, "etapa": etapa, "fecha": max(inicios) if inicios else None, "casos": casos}


def regresion_por_fase() -> dict[str, Any]:
    regresion = _modulo_regresion()
    conocidas = {f for f, _, _ in FASES}
    # Fases nuevas (la verificacion del 22-oct): las carpetas sin guion que no estan arriba.
    nuevas = sorted(
        d.name for d in REGRESION.iterdir()
        if d.is_dir() and d.name not in conocidas | REPETICIONES and "-" not in d.name
        and any(d.glob("*/c*/resumen.json"))
    ) if REGRESION.is_dir() else []
    fases = [
        fila
        for fase, titulo, etapa in [*FASES, *((f, f, ETAPA_VIGENTE) for f in nuevas)]
        if (fila := _fase(regresion, fase, titulo, etapa))
    ]
    return {
        "etapas": ETAPAS,
        "linea_base": {
            "fase": "C1",
            "titulo": "Línea base del diagnóstico (10-oct)",
            "etapa": "v1",
            "tasa_real": regresion.LINEA_BASE,
        },
        "fases": fases,
    }


def oe3() -> dict[str, Any]:
    umbrales = _leer(RAIZ / "benchmarks" / "umbrales_v2.json") or {}
    piloto = _leer(RESULTADOS / "oe3-v2-piloto.json")
    return {
        "umbrales": {
            "version": umbrales.get("version"),
            "estado": umbrales.get("estado"),
            "fecha_propuesta": umbrales.get("fecha_propuesta"),
            "fecha_registro": umbrales.get("fecha_registro"),
            "modelos": umbrales.get("modelos", []),
            "regla": (umbrales.get("diseno") or {}).get("regla"),
            "casos": (umbrales.get("diseno") or {}).get("casos", []),
            "repeticiones": (umbrales.get("diseno") or {}).get("repeticiones_por_caso"),
            "repeticiones_reducidas": (umbrales.get("diseno") or {}).get("repeticiones_reducidas"),
            "agentes": umbrales.get("agentes", {}),
            "justificacion": umbrales.get("justificacion", {}),
        },
        "piloto": piloto and {
            "caso": piloto.get("caso"),
            "proposito": piloto.get("proposito"),
            "costo_medio_ensayo_usd": piloto.get("costo_medio_ensayo_usd"),
        },
        # Llegan con el OE3 (desde el 25-oct): el escalado elige un modelo por agente.
        "escalado": _leer(RESULTADOS / "oe3-v2.json"),
        "celdas": (_leer(RESULTADOS / "oe3-v2-celdas.json") or {}).get("celdas"),
    }


def consolidar() -> dict[str, Any]:
    return {
        "generado": datetime.now(UTC).isoformat(timespec="seconds"),
        "regresion": regresion_por_fase(),
        "oe3": oe3(),
    }


def main() -> int:
    documento = consolidar()
    RESULTADOS.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(documento, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    fases = documento["regresion"]["fases"]
    corridas = sum(len(c["corridas"]) for f in fases for c in f["casos"])
    print(f"{len(fases)} fases, {corridas} corridas -> {SALIDA.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
