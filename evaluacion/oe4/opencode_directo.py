"""OE4: generación directa con OpenCode y deepseek-flash (segunda línea base, igual protocolo que Codex)."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from codex_directo import LIMITE_TURNO_S, MAX_SEGUIMIENTOS, PROMPT, SEGUIMIENTO, _sha
from comun_oe4 import OE4, RESULTADOS, ahora_utc, bajar, carpeta_caso, guardar_json, levantar

MODELO = "deepseek-flash"
CONFIG = OE4 / "opencode-deepseek.json"
# Cada corrida trabaja fuera del repositorio: OpenCode toma como proyecto la raíz de git que contiene la carpeta,
# así que una carpeta dentro del repo le dejaba leer la hoja de aceptación, el instrumento y el .env.
AISLADO = Path(os.environ.get("OE4_AISLADO", "C:/tmp/oe4_opencode"))
# Variables del sistema que OpenCode y Docker necesitan; nada del .env del pipeline salvo la clave del proveedor.
VARIABLES = ("SYSTEMROOT", "SystemRoot", "WINDIR", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "HOME",
             "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "ProgramFiles", "ProgramFiles(x86)", "COMSPEC", "PATHEXT",
             "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS", "USERNAME", "COMPUTERNAME")
# Marcas de un acceso fuera de la carpeta de la corrida en las entradas de las herramientas de OpenCode.
FUERA = ("AgenticMDA", "Documents", "aceptacion.json", "medir.py", "mda_proyectos", "mda_pipeline")
# Rutas absolutas permitidas además de la carpeta de la corrida: la temporal del usuario.
PERMITIDAS = ("C:/tmp/oe4_opencode", "AppData/Local/Temp")


def _entorno() -> dict[str, str]:
    entorno = {k: os.environ[k] for k in VARIABLES if k in os.environ}
    entorno["PATH"] = os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep)
                                      if "AgenticMDA" not in p)
    entorno["DEEPSEEK_API_KEY"] = os.environ["DEEPSEEK_API_KEY"]
    entorno["OPENCODE_CONFIG"] = str(AISLADO / "opencode.json")
    return entorno


def _auditar(destino: Path, trabajo: Path) -> dict[str, Any]:
    """Revisa las entradas de las herramientas (nunca sus salidas) en busca de rutas fuera de la corrida."""
    accesos, total = [], 0
    for archivo in sorted(destino.glob("eventos-*.jsonl")):
        for linea in archivo.read_text(encoding="utf-8").splitlines():
            try:
                parte = (json.loads(linea).get("part") or {})
            except json.JSONDecodeError:
                continue
            if parte.get("type") != "tool":
                continue
            total += 1
            entrada = json.dumps((parte.get("state") or {}).get("input") or {}, ensure_ascii=False)
            normal = entrada.replace("\\\\", "/")
            rutas = re.findall(r"(?<![A-Za-z])[A-Za-z]:/(?!/)[A-Za-z0-9_./ -]*", normal)
            if any(m in normal for m in FUERA) or any(not any(ok in r for ok in PERMITIDAS) for r in rutas):
                accesos.append({"herramienta": parte.get("tool"), "entrada": entrada[:300]})
    return {"llamadas": total, "accesos_fuera": accesos}


def _ejecutable() -> str:
    """El binario nativo de OpenCode. En Windows, npm instala un lanzador `.cmd` que pasaría el prompt por cmd.exe
    y rompería sus saltos de línea, así que se usa el `.exe` del paquete."""
    for candidato in (os.environ.get("OPENCODE_BIN"), shutil.which("opencode.exe")):
        if candidato and Path(candidato).is_file():
            return candidato
    lanzador = shutil.which("opencode")
    if lanzador:
        nativo = Path(lanzador).parent / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
        if nativo.is_file():
            return str(nativo)
        return lanzador
    raise SystemExit("No se encontró opencode en el PATH.")


OPENCODE = _ejecutable()


def _uso(eventos: list[dict[str, Any]]) -> dict[str, int]:
    """Suma los tokens de cada paso y los expresa con las claves de Codex."""
    entrada = cache = salida = razonamiento = 0
    for e in eventos:
        parte = e.get("part") or {}
        if e.get("type") == "step_finish" or parte.get("type") == "step-finish":
            t = parte.get("tokens") or {}
            entrada += int(t.get("input", 0))
            salida += int(t.get("output", 0))
            razonamiento += int(t.get("reasoning", 0))
            cache += int((t.get("cache") or {}).get("read", 0))
    return {"input_tokens": entrada + cache, "cached_input_tokens": cache,
            "output_tokens": salida + razonamiento, "reasoning_output_tokens": razonamiento}


def _sesion(eventos: list[dict[str, Any]]) -> str | None:
    for e in eventos:
        if isinstance(e.get("sessionID"), str):
            return e["sessionID"]
    return None


def _turno(mensaje: str, proyecto: Path, destino: Path, indice: int, sesion: str | None) -> dict[str, Any]:
    """Una invocación de OpenCode; guarda sus eventos JSONL y devuelve tiempo, uso y sesión."""
    comando = [OPENCODE, "run", "--standalone", "--auto", "-m", f"deepseek/{MODELO}", "--format", "json"]
    if sesion:
        comando += ["-s", sesion]
    comando.append(mensaje)
    entorno = _entorno()
    t0 = time.perf_counter()
    proceso = subprocess.run(comando, cwd=proyecto, env=entorno, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=LIMITE_TURNO_S)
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
            "uso": _uso(eventos), "hilo": _sesion(eventos) or sesion, "eventos": len(eventos)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("caso")
    ap.add_argument("corrida", help="Número de la corrida (1, 2, 3) o 'humo'.")
    ap.add_argument("--max-seguimientos", type=int, default=MAX_SEGUIMIENTOS)
    args = ap.parse_args()
    if not os.environ.get("DEEPSEEK_API_KEY"):
        raise SystemExit("Falta DEEPSEEK_API_KEY (se lee del .env del pipeline).")

    texto = (carpeta_caso(args.caso) / "texto.md").read_text(encoding="utf-8")
    plataforma = (OE4 / "plataforma.md").read_text(encoding="utf-8")
    prompt = PROMPT.format(texto=texto.strip(), plataforma=plataforma.strip())

    salida = RESULTADOS / args.caso / f"opencode-{args.corrida}"
    if salida.exists():
        raise SystemExit(f"{salida} ya existe: cada corrida empieza en una carpeta vacía.")
    proyecto = AISLADO / f"{args.caso}-{args.corrida}"
    if proyecto.exists():
        raise SystemExit(f"{proyecto} ya existe: cada corrida empieza en una carpeta vacía.")
    proyecto.mkdir(parents=True)
    if subprocess.run(["git", "-C", str(proyecto), "rev-parse"], capture_output=True).returncode == 0:
        raise SystemExit(f"{proyecto} está dentro de un repositorio git: OpenCode lo tomaría como proyecto.")
    shutil.copyfile(CONFIG, AISLADO / "opencode.json")
    salida.mkdir(parents=True)
    (salida / "prompt.txt").write_text(prompt, encoding="utf-8")

    registro: dict[str, Any] = {
        "enfoque": "directo", "herramienta": "opencode", "version_opencode": subprocess.run(
            [OPENCODE, "--version"], capture_output=True, text=True).stdout.strip(),
        "modelo": MODELO, "proveedor": "api.deepseek.com", "caso": args.caso, "corrida": args.corrida,
        "texto_sha256": _sha(texto), "prompt_sha256": _sha(prompt), "max_seguimientos": args.max_seguimientos,
        "config_sha256": _sha(CONFIG.read_text(encoding="utf-8")),
        "inicio_utc": ahora_utc().isoformat(), "turnos": [], "arranques": [],
    }
    t0 = time.perf_counter()
    turno = _turno(prompt, proyecto, salida, 0, None)
    registro["turnos"].append(turno)
    sesion = turno["hilo"]
    nombre = f"oe4-opencode-{args.caso}-{args.corrida}".lower().replace("_", "-")

    for seguimiento in range(args.max_seguimientos + 1):
        arranque = levantar(proyecto, nombre)
        bajar(proyecto, nombre)
        registro["arranques"].append({"tras_turno": len(registro["turnos"]) - 1, "arranca": arranque["arranca"],
                                      "etapa": arranque["etapa"]})
        if arranque["arranca"] or seguimiento == args.max_seguimientos or not sesion:
            break
        mensaje = SEGUIMIENTO.format(etapa=arranque["etapa"], log=(arranque["log"] or "")[-4000:])
        turno = _turno(mensaje, proyecto, salida, seguimiento + 1, sesion)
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
        carpeta_trabajo=str(proyecto), auditoria=_auditar(salida, proyecto),
    )
    # medir.py lee el proyecto desde resultados/<caso>/opencode-N/proyecto (ignorado por git).
    shutil.copytree(proyecto, salida / "proyecto", ignore=shutil.ignore_patterns(
        ".venv", "venv", "node_modules", "__pycache__", ".git", ".pytest_cache"))
    guardar_json(salida / "corrida.json", registro)
    print(json.dumps({k: registro[k] for k in ("caso", "corrida", "modelo", "arranca", "seguimientos",
                                                "segundos_totales", "uso_total")}, ensure_ascii=False))
    print("accesos fuera:", len(registro["auditoria"]["accesos_fuera"]), "de", registro["auditoria"]["llamadas"])
    return 3 if registro["auditoria"]["accesos_fuera"] else 0


if __name__ == "__main__":
    pass
    raise SystemExit(main())
