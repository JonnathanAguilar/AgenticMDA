"""Congela las entradas del OE3 desde una vuelta de regresion aprobada (M6c).

Cada agente del OE3 recibe la MISMA entrada para todos los modelos, tomada de una corrida
real del pipeline (no de referencias escritas a mano, descartadas el 16-oct):

    CIM  <- el texto del negocio con sus aclaraciones y la lista de requisitos aprobada
    PIM  <- el CIM de la corrida
    CODE <- el PSM derivado del PIM de la corrida con la transformacion VIGENTE (sin LLM),
            que es lo que el pipeline congelado le daria al agente de codigo

Uso:
    python benchmarks/congelar_entradas.py --vuelta M5b5 --version v3

Escribe `benchmarks/referencias/<caso>/<version>/` con requisitos.txt,
requisitos_aprobados.json, cim.json, pim.json, psm.json y origen.json (la corrida de la que
salen y el SHA-256 de cada archivo). Una version ya congelada no se sobrescribe.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

REFERENCIAS = RAIZ / "benchmarks" / "referencias"
REGRESION = RAIZ.parent / "diagnostico" / "regresion"
CASOS_OE3 = (
    "simple_tienda_barrio",
    "tienda_mascotas",
    "facturacion_tienda",
    "kardex_llantas",
    "inventario_proveedores",
    "farmacia",
)
# Nombre del caso en el corpus -> carpeta de la regresion.
CARPETA = {
    "simple_tienda_barrio": "simple",
    "tienda_mascotas": "tienda_mascotas",
    "facturacion_tienda": "medio",
    "kardex_llantas": "kardex_llantas",
    "inventario_proveedores": "complejo",
    "farmacia": "farmacia",
}


def _sha(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _json(valor: object) -> str:
    return json.dumps(valor, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def congelar_caso(caso: str, vuelta: str, version: str, corrida: str = "c1") -> Path:
    from services.transformaciones.pim_a_psm import pim_a_psm

    origen = REGRESION / vuelta / CARPETA[caso] / corrida / "estado_final.json"
    estado = json.loads(origen.read_text(encoding="utf-8"))
    for clave in ("nl_requirements", "requisitos", "cim", "pim"):
        if not estado.get(clave):
            raise SystemExit(f"{origen} no tiene '{clave}': la corrida no llego a aprobar esa capa.")
    # Desde M6d, con los RNF del CIM: el PSM lleva sus tacticas (indices, bitacora).
    psm, _ = pim_a_psm(estado["pim"], no_funcionales=estado["cim"].get("requisitos_no_funcionales"))

    destino = REFERENCIAS / caso / version
    if destino.exists():
        raise SystemExit(f"{destino} ya existe: una version congelada no se sobrescribe.")
    destino.mkdir(parents=True)
    archivos = {
        "requisitos.txt": estado["nl_requirements"],
        "requisitos_aprobados.json": _json(estado["requisitos"]),
        "cim.json": _json(estado["cim"]),
        "pim.json": _json(estado["pim"]),
        "psm.json": _json(psm),
    }
    for nombre, contenido in archivos.items():
        (destino / nombre).write_text(contenido, encoding="utf-8")
    (destino / "origen.json").write_text(_json({
        "caso": caso,
        "version": version,
        "vuelta": vuelta,
        "corrida": corrida,
        "run_id": estado.get("run_id"),
        "psm": "derivado del pim.json y los RNF del cim.json con services.transformaciones.pim_a_psm vigente al congelar",
        "sha256": {nombre: _sha(contenido) for nombre, contenido in archivos.items()},
    }), encoding="utf-8")
    return destino


def verificar(caso: str, version: str) -> None:
    """Las entradas no cambiaron desde que se congelaron."""
    destino = REFERENCIAS / caso / version
    origen = json.loads((destino / "origen.json").read_text(encoding="utf-8"))
    for nombre, esperado in origen["sha256"].items():
        actual = _sha((destino / nombre).read_text(encoding="utf-8"))
        if actual != esperado:
            raise ValueError(f"{destino / nombre} cambio despues de congelarse ({actual[:12]} != {esperado[:12]}).")


def main() -> int:
    parser = argparse.ArgumentParser(description="Congela las entradas del OE3 desde una vuelta de regresion.")
    parser.add_argument("--vuelta", required=True, help="Carpeta de diagnostico/regresion (p. ej. M5b5).")
    parser.add_argument("--version", required=True, help="Version de las entradas (p. ej. v3).")
    parser.add_argument("--casos", nargs="+", default=list(CASOS_OE3), choices=CASOS_OE3)
    args = parser.parse_args()
    for caso in args.casos:
        destino = congelar_caso(caso, args.vuelta, args.version)
        print(f"{caso}: {destino.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
