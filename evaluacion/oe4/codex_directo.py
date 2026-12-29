"""OE4: generación directa con Codex CLI (línea base sin Agentic MDA)."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from comun_oe4 import OE4, RESULTADOS, ahora_utc, bajar, carpeta_caso, guardar_json, levantar

MODELO = "gpt-6-luna"
ESFUERZO = "medium"
MAX_SEGUIMIENTOS = 3
LIMITE_TURNO_S = 3600

PROMPT = """Eres un desarrollador de software. El dueño de un negocio describe lo que necesita en el texto de abajo.
Construye en esta carpeta el backend completo de esa aplicación, listo para usar. Cumple los requisitos de plataforma
al pie de la letra. Puedes escribir y ejecutar tus propias pruebas. No hagas preguntas: si algo no está claro, decide
lo más razonable para el negocio. Termina cuando el proyecto arranque con `docker compose up` y la API responda.

<descripcion_del_dueno>
{texto}
</descripcion_del_dueno>

<requisitos_de_plataforma>
{plataforma}
</requisitos_de_plataforma>
"""

SEGUIMIENTO = """El proyecto no arranca. Etapa que falló: {etapa}. Registro:

{log}

Corrígelo para que arranque con `docker compose up` y la API publique /openapi.json."""


def _sha(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _sumar_uso(eventos: list[dict[str, Any]]) -> dict[str, int]:
    """Suma los `usage` que Codex informa por turno (input, cached input, output, reasoning)."""
    total: dict[str, int] = {}

    def recorrer(valor: Any) -> None:
        if isinstance(valor, dict):
            uso = valor.get("usage")
            if isinstance(uso, dict):
                for k, v in uso.items():
                    if isinstance(v, int):
                        total[k] = total.get(k, 0) + v
            for v in valor.values():
                if isinstance(v, (dict, list)) and v is not uso:
                    recorrer(v)
        elif isinstance(valor, list):
            for v in valor:
                recorrer(v)

    recorrer(eventos)
    return total


def _hilo(eventos: list[dict[str, Any]]) -> str | None:
    for e in eventos:
        for clave in ("thread_id", "session_id", "conversation_id"):
            if isinstance(e.get(clave), str):
                return e[clave]
    return None


def _turno(comando: list[str], prompt: str, destino: Path, indice: int) -> dict[str, Any]:
    """Una invocación de Codex; guarda sus eventos JSONL y devuelve tiempo, uso e hilo."""
    t0 = time.perf_counter()
    proceso = subprocess.run(comando, input=prompt, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=LIMITE_TURNO_S)
    segundos = round(time.perf_counter() - t0, 1)
    (destino / f"eventos-{indice}.jsonl").write_text(proceso.stdout, encoding="utf-8")
    if proceso.stderr:
        (destino / f"stderr-{indice}.txt").write_text(proceso.stderr[-20000:], encoding="utf-8")
    eventos = []
    for linea in proceso.stdout.splitlines():
        try:
            eventos.append(json.loads(linea))
        except json.JSONDecodeError:
            continue
    return {"indice": indice, "segundos": segundos, "codigo_salida": proceso.returncode,
            "uso": _sumar_uso(eventos), "hilo": _hilo(eventos), "eventos": len(eventos)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("caso")
    ap.add_argument("corrida", help="Número de la corrida (1, 2, 3) o 'humo'.")
    ap.add_argument("--modelo", default=MODELO)
    ap.add_argument("--max-seguimientos", type=int, default=MAX_SEGUIMIENTOS)
    args = ap.parse_args()

    texto = (carpeta_caso(args.caso) / "texto.md").read_text(encoding="utf-8")
    plataforma = (OE4 / "plataforma.md").read_text(encoding="utf-8")
    prompt = PROMPT.format(texto=texto.strip(), plataforma=plataforma.strip())

    salida = RESULTADOS / args.caso / f"codex-{args.corrida}"
    if salida.exists():
        raise SystemExit(f"{salida} ya existe: cada corrida empieza en una carpeta vacía.")
    proyecto = salida / "proyecto"
    proyecto.mkdir(parents=True)
    (salida / "prompt.txt").write_text(prompt, encoding="utf-8")

    base = ["codex", "exec", "--json", "--skip-git-repo-check", "--ignore-rules",
            "-m", args.modelo, "-c", f'model_reasoning_effort="{ESFUERZO}"', "-s", "workspace-write"]
    registro: dict[str, Any] = {
        "enfoque": "directo", "herramienta": "codex-cli", "version_codex": subprocess.run(
            ["codex", "--version"], capture_output=True, text=True).stdout.strip(),
        "modelo": args.modelo, "esfuerzo": ESFUERZO, "caso": args.caso, "corrida": args.corrida,
        "texto_sha256": _sha(texto), "prompt_sha256": _sha(prompt), "max_seguimientos": args.max_seguimientos,
        "inicio_utc": ahora_utc().isoformat(), "turnos": [], "arranques": [],
    }
    t0 = time.perf_counter()
    turno = _turno(base + ["-C", str(proyecto), "-"], prompt, salida, 0)
    registro["turnos"].append(turno)
    hilo = turno["hilo"]
    nombre = f"oe4-codex-{args.caso}-{args.corrida}".lower().replace("_", "-")

    for seguimiento in range(args.max_seguimientos + 1):
        arranque = levantar(proyecto, nombre)
        bajar(proyecto, nombre)
        registro["arranques"].append({"tras_turno": len(registro["turnos"]) - 1, "arranca": arranque["arranca"],
                                      "etapa": arranque["etapa"]})
        if arranque["arranca"] or seguimiento == args.max_seguimientos or not hilo:
            break
        mensaje = SEGUIMIENTO.format(etapa=arranque["etapa"], log=(arranque["log"] or "")[-4000:])
        turno = _turno(base[:2] + ["resume"] + base[2:] + [hilo, "-"], mensaje, salida, seguimiento + 1)
        registro["turnos"].append(turno)

    uso: dict[str, int] = {}
    for t in registro["turnos"]:
        for k, v in t["uso"].items():
            uso[k] = uso.get(k, 0) + v
    registro.update(
        fin_utc=ahora_utc().isoformat(), segundos_totales=round(time.perf_counter() - t0, 1),
        segundos_codex=round(sum(t["segundos"] for t in registro["turnos"]), 1), uso_total=uso,
        seguimientos=len(registro["turnos"]) - 1, arranca=registro["arranques"][-1]["arranca"],
        archivos=sorted(str(p.relative_to(proyecto)) for p in proyecto.rglob("*") if p.is_file()
                        and ".venv" not in p.parts and "__pycache__" not in p.parts),
    )
    guardar_json(salida / "corrida.json", registro)
    print(json.dumps({k: registro[k] for k in ("caso", "corrida", "modelo", "arranca", "seguimientos",
                                                "segundos_totales", "uso_total")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    shutil.which("codex") or SystemExit("No se encontró codex en el PATH.")
    raise SystemExit(main())
