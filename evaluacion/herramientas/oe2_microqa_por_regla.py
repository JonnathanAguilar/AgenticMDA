"""OE2: violaciones del Micro-QA por regla, desde el lote de verificacion (Cap. 5)."""

from __future__ import annotations

import ast
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
REGRESION = RAIZ / "evaluacion" / "regresion"
ESQUEMAS = RAIZ / "mda_pipeline" / "schemas" / "layers"
DESTINO = RAIZ / "evaluacion" / "oe2" / "microqa_por_regla.json"
CABECERA = re.compile(r"^\[(?P<capa>[A-Z]+) intento (?P<intento>\d+)\]")
PYDANTIC = re.compile(r"Campo '(?P<campo>[^']+)': (?P<tipo>Field required|String should match pattern|Input should be)")
MINIMO = 30  # caracteres del mensaje que deben coincidir con el codigo del validador


def _normalizar(texto: str) -> str:
    return re.sub(r"\s+", " ", texto).strip()


def _validadores() -> dict[str, list[str]]:
    """capa.validador -> textos literales de sus mensajes (partes fijas de los f-strings)."""
    salida: dict[str, list[str]] = {}
    for archivo in sorted(ESQUEMAS.glob("*.py")):
        arbol = ast.parse(archivo.read_text(encoding="utf-8"))
        for nodo in ast.walk(arbol):
            if not isinstance(nodo, ast.FunctionDef):
                continue
            textos = [
                _normalizar(c.value) for c in ast.walk(nodo)
                if isinstance(c, ast.Constant) and isinstance(c.value, str) and len(c.value.strip()) >= 12
            ]
            if textos:
                salida[f"{archivo.stem}.{nodo.name}"] = textos
    return salida


def _reglas_de(error: str, validadores: dict[str, list[str]]) -> list[str]:
    """Las reglas que viola un rechazo: cada linea que no es viñeta se busca en los validadores."""
    capa = CABECERA.match(error).group("capa").lower()
    reglas: list[str] = []
    for linea in error.splitlines():
        texto = _normalizar(linea.split("Value error, ", 1)[-1])
        if not texto or texto.startswith("- ") and "Value error" not in linea:
            continue
        pydantic = PYDANTIC.search(linea)
        if pydantic:
            reglas.append(f"{capa}.esquema ({pydantic.group('tipo')})")
            continue
        clave = texto[:MINIMO]
        candidatos = [
            nombre for nombre, textos in validadores.items()
            if nombre.startswith(f"{capa}.") and any(t.startswith(clave) for t in textos)
        ]
        if candidatos and candidatos[0] not in reglas:
            reglas.append(candidatos[0])
    return reglas or [f"{capa}.sin_identificar"]


def _corridas(seleccion: str) -> list[tuple[str, str, dict]]:
    vuelta, _, casos = seleccion.partition(":")
    elegidos = set(casos.split(",")) if casos else None
    salida = []
    for estado in sorted((REGRESION / vuelta).glob("*/c*/estado_final.json")):
        caso = estado.parent.parent.name
        if elegidos is None or caso in elegidos:
            salida.append((vuelta, caso, json.loads(estado.read_text(encoding="utf-8"))))
    return salida


def _dispersion(valores: dict[str, int]) -> dict:
    serie = list(valores.values())
    return {"por_caso": valores, "min": min(serie), "max": max(serie),
            "mediana": statistics.median(serie), "media": round(statistics.mean(serie), 3),
            "peor_caso": sorted(caso for caso, n in valores.items() if n == max(serie))}


def main(selecciones: list[str]) -> int:
    validadores = _validadores()
    por_regla: Counter = Counter()
    por_regla_caso: dict[str, Counter] = defaultdict(Counter)
    rechazos_por_caso: dict[str, int] = {}
    rechazos_por_capa: Counter = Counter()
    detalle = []
    for seleccion in selecciones:
        for vuelta, caso, estado in _corridas(seleccion):
            errores = estado.get("validation_errors") or []
            rechazos_por_caso[caso] = len(errores)
            for error in errores:
                cabecera = CABECERA.match(error)
                reglas = _reglas_de(error, validadores)
                rechazos_por_capa[cabecera.group("capa")] += 1
                for regla in reglas:
                    por_regla[regla] += 1
                    por_regla_caso[regla][caso] += 1
                detalle.append({"vuelta": vuelta, "caso": caso, "run_id": estado.get("run_id"),
                                "capa": cabecera.group("capa"), "intento": int(cabecera.group("intento")),
                                "reglas": reglas})
    documento = {
        "experimento": "oe2-microqa-por-regla",
        "fuente": f"validation_errors de estado_final.json, lote {', '.join(selecciones)} (evaluacion/regresion)",
        "nota": "Un rechazo puede violar varias reglas; las violaciones suman mas que los rechazos. "
                "La regla es el validador de schemas/layers cuyo mensaje coincide con el error.",
        "generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rechazos": sum(rechazos_por_caso.values()),
        "rechazos_por_capa": dict(rechazos_por_capa),
        "rechazos_por_caso": _dispersion(rechazos_por_caso),
        "violaciones": sum(por_regla.values()),
        "por_regla": [
            {"regla": regla, "violaciones": n, "casos": len(por_regla_caso[regla]),
             "por_caso": dict(sorted(por_regla_caso[regla].items()))}
            for regla, n in por_regla.most_common()
        ],
        "rechazos_detalle": detalle,
    }
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_text(json.dumps(documento, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{documento['rechazos']} rechazos, {documento['violaciones']} violaciones -> {DESTINO.relative_to(RAIZ)}")
    for fila in documento["por_regla"]:
        print(f"  {fila['violaciones']:>3}  {fila['casos']} casos  {fila['regla']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["R3b:simple,tienda_mascotas,kardex_llantas", "R3c"]))
