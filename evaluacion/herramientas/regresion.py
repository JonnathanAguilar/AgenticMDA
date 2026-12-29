"""Tabla de regresion de una fase: los casos x las corridas de `regresion/<fase>/`."""

from __future__ import annotations

import json
import re
import sys
from math import comb
from pathlib import Path
from statistics import mean
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]

# Medias de la tasa real de la linea base (C1, regresion.md). Los casos que se sumaron despues
# (17-oct) no tienen linea base.
LINEA_BASE = {"simple": 1.0, "medio": 0.24, "complejo": 0.73}

# Orden de la tabla, por nivel: los escritos por IA llevan la etiqueta de su nivel y los de
# personas reales, su nombre; cualquier otra carpeta con corridas va al final.
CASOS = ("simple", "tienda_mascotas", "medio", "kardex_llantas", "complejo", "farmacia")


def _casos_de(base: Path) -> list[str]:
    """Las carpetas de `base` que tienen corridas (c1, c2, ...), en el orden de `CASOS`."""
    con_corridas = {d.name for d in base.iterdir() if d.is_dir() and any(d.glob("c*"))} if base.is_dir() else set()
    return [c for c in CASOS if c in con_corridas] + sorted(con_corridas - set(CASOS) - {"artefactos"})


def _leer(ruta: Path) -> Any:
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else None


def _pct(valor: float | None) -> str:
    return "–" if valor is None else f"{valor:.2f}".replace(".", ",")


def _fila(nivel: str, corrida: str, carpeta: Path) -> dict[str, Any]:
    resumen = _leer(carpeta / "resumen.json") or {}
    informe = _leer(carpeta / "docker_report.json")
    code = _leer(carpeta / "code.json") or {}
    pim = _leer(carpeta / "pim.json") or {}
    cuerpos = code.get("cuerpos", [])
    origen = {c["operacion"]: c["origen"] for c in cuerpos}
    # Operaciones de alta con una lista de entidad: la cabecera–detalle.
    detalle = [
        o for o in pim.get("operaciones", [])
        if o.get("naturaleza") == "creacion"
        and any(str(e.get("tipo_logico")) == "lista" and e.get("tipo_elemento") for e in o.get("entradas", []))
    ]
    sondas = {s["origen_pim"]: s["clasificacion"] for s in (informe or {}).get("sondas", [])}
    # C5: roles modelados en el PIM (entradas de rol, operaciones repetidas por actor).
    nombres = {o.get("nombre") for o in pim.get("operaciones", [])}
    roles_pim = sum(
        1 for o in pim.get("operaciones", []) for e in o.get("entradas", [])
        if re.search(r"(^|_)(roles?|rol)$", e.get("nombre", ""))
    ) + sum(
        1 for o in pim.get("operaciones", [])
        if (m := re.match(r"^(.+?)_(by|as|for|from)_[a-z0-9_]+$", o.get("nombre", ""))) and m.group(1) in nombres
    )
    permisos = (informe or {}).get("permisos") or []
    m = (informe or {}).get("metricas") or {}
    acept = (informe or {}).get("aceptacion") or {}
    congelados = acept.get("congelados")
    criterios = acept.get("criterios") or []
    if congelados:
        aceptacion = f"{acept.get('cumplidos', 0)}/{len(criterios)} CA"
    elif acept:
        aceptacion = f"{acept.get('cumplidos', 0)}/{acept.get('cumplidos', 0) + acept.get('no_cumplidos', 0)}"
    else:
        aceptacion = "–"
    semantica = m.get("tasa_semantica")
    if m and semantica is None and m.get("rutas_totales"):
        semantica = (m.get("conformes", 0) - m.get("conformes_que_incumplen", 0)) / m["rutas_totales"]
    return {
        "nivel": nivel,
        "corrida": corrida,
        "estado": str(resumen.get("status", "?")).replace("RunStatus.", "").lower(),
        "intentos_code": (resumen.get("attempts") or {}).get("CODE"),
        "intentos_docker": (resumen.get("attempts") or {}).get("DOCKER"),
        "cuerpos": "/".join(str(sum(1 for c in cuerpos if c["origen"] == o)) for o in ("plantilla", "ocl", "llm")),
        "nivel_docker": (informe or {}).get("nivel_alcanzado"),
        "rutas": m.get("rutas_totales"),
        "conformes": m.get("conformes"),
        "tasa_real": m.get("tasa_real", m.get("tasa_conformidad")) if m else None,
        "tasa_semantica": semantica,
        "congelados": (congelados or {}).get("sha256"),
        "por_criterio": {c["historia"]: c["estado"] == "cumple" for c in criterios} if congelados else {},
        "reglas": m.get("rechazos_regla"),
        "defectos_4xx": m.get("defectos_4xx"),
        "e5xx": m.get("errores_5xx"),
        "e5xx_origen": f"{m.get('errores_5xx_del_modelo', 0)}/{m.get('errores_5xx_derivados', 0)}/{m.get('errores_5xx_de_plantilla', 0)}",
        "sin_dep": m.get("sin_dependencia"),
        "aceptacion": aceptacion,
        "detalle": [
            f"{o['nombre']}: {origen.get(o['identificador'], '?')}, {sondas.get(o['identificador'], 'sin sonda')}"
            for o in detalle
        ],
        "costo": (resumen.get("costo_usd") or {}).get("total"),
        "roles_pim": roles_pim,
        "permisos": f"{sum(p['conforme'] for p in permisos)}/{len(permisos)}" if permisos else "–",
    }


def pass_k(exitos: int, corridas: int, k: int) -> float | None:
    """Estimador de pass^k: probabilidad de k exitos seguidos con `exitos` de `corridas`."""
    return comb(exitos, k) / comb(corridas, k) if corridas >= k else None


def _pass_k_por_caso(filas: list[dict[str, Any]], casos: list[str]) -> None:
    print("\n### Consistencia entre corridas (pass^k)\n")
    print(
        "Sobre los criterios congelados del caso (mismo SHA-256 en todas las corridas) y sobre la corrida "
        "entera (tasa semántica 1). Una corrida sin informe cuenta como fallo.\n"
    )
    print(
        "| Caso | Corridas | Criterios | pass^1 | pass^2 | pass^3 "
        "| Corridas con tasa semántica 1 | pass^1 | pass^2 | pass^3 |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|")
    for nivel in casos:
        corridas = [f for f in filas if f["nivel"] == nivel]
        n = len(corridas)
        if not n:
            continue
        huellas = {f["congelados"] for f in corridas if f["congelados"]}
        # Medidas con instrumentos distintos (u otro sin congelar) no se comparan.
        criterios = sorted({c for f in corridas for c in f["por_criterio"]}) if len(huellas) == 1 else []

        def media(k: int) -> str:
            if not criterios or n < k:
                return "–"
            valores = [pass_k(sum(f["por_criterio"].get(c, False) for f in corridas), n, k) for c in criterios]
            return _pct(mean(valores))

        limpias = sum(1 for f in corridas if f["tasa_semantica"] == 1)
        enteras = [_pct(pass_k(limpias, n, k)) if n >= k else "–" for k in (1, 2, 3)]
        print(
            f"| {nivel} | {n} | {len(criterios) or '–'} | {media(1)} | {media(2)} | {media(3)} | {limpias}/{n} | "
            + " | ".join(enteras) + " |"
        )


def main() -> None:
    fase = sys.argv[1]
    # Un lote archivado (p. ej. C2-pim5) guarda sus corridas en `artefactos/`.
    base = RAIZ / "regresion" / fase
    if (base / "artefactos").is_dir():
        base = base / "artefactos"
    casos = _casos_de(base)
    filas = [
        _fila(nivel, corrida, base / nivel / corrida)
        for nivel in casos
        # Las corridas que haya (c1, c2, ...): M4 necesito seis.
        for corrida in sorted(d.name for d in (base / nivel).glob("c*") if d.is_dir())
    ]
    print(f"## {fase}\n")
    print(
        "| Caso | Corrida | Estado | Intentos CODE/DOCKER | Cuerpos p/o/L | Nivel Docker | Conformes | **Tasa real** "
        "| **Tasa semántica** | Reglas verif. | Defectos 4xx | 5xx (modelo/deriv./plantilla) | Sin dep. | Aceptación "
        "| Permisos 403 | Roles en PIM | USD |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for f in filas:
        print(
            f"| {f['nivel']} | {f['corrida']} | {f['estado']} | {f['intentos_code']}/{f['intentos_docker']} | {f['cuerpos']} "
            f"| {f['nivel_docker'] if f['nivel_docker'] is not None else '–'} | {f['conformes'] if f['conformes'] is not None else '–'}/{f['rutas'] or '–'} "
            f"| **{_pct(f['tasa_real'])}** | **{_pct(f['tasa_semantica'])}** | {f['reglas'] if f['reglas'] is not None else '–'} | {f['defectos_4xx'] if f['defectos_4xx'] is not None else '–'} "
            f"| {f['e5xx'] if f['e5xx'] is not None else '–'} ({f['e5xx_origen']}) | {f['sin_dep'] if f['sin_dep'] is not None else '–'} "
            f"| {f['aceptacion']} | {f['permisos']} | {f['roles_pim']} | {f['costo'] if f['costo'] is not None else '–'} |"
        )
    print("\n### Medias por caso frente a la línea base\n")
    print("| Caso | Corridas con Docker | Tasa real media | Línea base | Cambio |")
    print("|---|---|---|---|---|")
    for nivel in casos:
        tasas = [f["tasa_real"] for f in filas if f["nivel"] == nivel and f["tasa_real"] is not None]
        media = mean(tasas) if tasas else None
        anterior = LINEA_BASE.get(nivel)
        cambio = "–" if media is None or anterior is None else f"{media - anterior:+.2f}".replace(".", ",")
        print(f"| {nivel} | {len(tasas)} | **{_pct(media)}** | {_pct(anterior)} | {cambio} |")
    _pass_k_por_caso(filas, casos)
    print("\n### Cabecera–detalle (origen del cuerpo, clasificación de la sonda)\n")
    for f in filas:
        if f["detalle"]:
            print(f"- {f['nivel']} {f['corrida']}: " + "; ".join(f["detalle"]))


if __name__ == "__main__":
    main()
