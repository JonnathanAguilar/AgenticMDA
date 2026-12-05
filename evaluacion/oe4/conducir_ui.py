"""Conduce una corrida oficial del pipeline por la misma API que usa la interfaz (protocolo-ui.md)."""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "http://localhost:8000"
CASOS = Path(__file__).resolve().parent / "caso"
TERMINALES = {"completado", "fallido", "agotado", "cancelado", "defecto_configuracion", "defecto_origen"}


def _pedir(metodo: str, ruta: str, cuerpo: dict | None = None) -> dict:
    datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
    peticion = urllib.request.Request(
        API + ruta, data=datos, method=metodo, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(peticion, timeout=600) as respuesta:
            return json.loads(respuesta.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"{metodo} {ruta} -> {exc.code}: {exc.read().decode('utf-8')[:800]}") from exc


def lanzar(caso: str) -> None:
    # Los bytes del archivo congelado, con LF, tal como se pegarian en la interfaz.
    texto = (CASOS / caso / "texto.md").read_bytes().decode("utf-8").replace("\r\n", "\n")
    lanzada = _pedir("POST", "/runs", {"requisitos": texto, "revision_humana": True})
    print(lanzada["run_id"])


def _estado(run_id: str) -> dict:
    return _pedir("GET", f"/runs/{run_id}")


def avanzar(run_id: str) -> None:
    while True:
        resumen = _estado(run_id)
        estado = str(resumen.get("estado") or resumen.get("status"))
        pendiente = resumen.get("revision_pendiente")
        if estado in TERMINALES:
            print(f"FIN {estado}")
            return
        if not pendiente:
            time.sleep(5)
            continue
        capa = pendiente["capa"]
        if capa == "REQUISITOS":
            lista = _pedir("GET", f"/runs/{run_id}/artifacts/REQUISITOS")
            lista = lista.get("artefacto", lista)
            print("REQUISITOS en revision. Dudas:")
            for p in lista.get("preguntas", []):
                print(json.dumps({k: p.get(k) for k in ("identificador", "pregunta", "opciones_sugeridas")},
                                 ensure_ascii=False))
            print("Fuera de alcance:", json.dumps(lista.get("fuera_de_alcance", []), ensure_ascii=False)[:600])
            return
        # CIM, PIM, PSM, PATRONES y CODE tal cual; en ARQ, aprobar sin cambios es «Aceptar la recomendacion».
        _pedir("POST", f"/runs/{run_id}/revision", {"decision": "aprobar"})
        print(f"aprobada {capa}", flush=True)
        time.sleep(3)


def responder(run_id: str, archivo: str) -> None:
    respuestas = json.loads(Path(archivo).read_text(encoding="utf-8"))
    mensaje = "\n".join(f"{pid}: {texto}" for pid, texto in respuestas.items())
    hilo = _pedir("POST", f"/runs/{run_id}/chat/REQUISITOS", {"mensaje": mensaje})
    ultimo = hilo["mensajes"][-1]
    print("Agente:", str(ultimo.get("texto"))[:600])
    vigente = hilo.get("vigente")
    preguntas = (vigente or {}).get("preguntas", [])
    sin_respuesta = [p["identificador"] for p in preguntas if not (p.get("respuesta") or "").strip()]
    if not vigente or sin_respuesta:
        raise SystemExit(f"La propuesta no integra todas las respuestas (sin respuesta: {sin_respuesta}); revisar.")
    # El protocolo acepta continuar sin lo que queda fuera de alcance.
    _pedir("POST", f"/runs/{run_id}/revision",
           {"decision": "editar", "artefacto": vigente, "acepta_fuera_de_alcance": True})
    print("REQUISITOS aprobada con las respuestas")


def exportar(run_id: str, caso: str) -> None:
    """Los artefactos de la corrida en resultados/<caso>/pipeline-<id>/medir-<id>/, como las oficiales."""
    corto = run_id.rsplit("-", 1)[-1]
    destino = Path(__file__).resolve().parent / "resultados" / caso / f"pipeline-{corto}" / f"medir-{corto}"
    destino.mkdir(parents=True, exist_ok=True)
    for capa in ("REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "PSM", "CODE", "DOCKER"):
        (destino / f"{capa}.json").write_text(
            json.dumps(_pedir("GET", f"/runs/{run_id}/artifacts/{capa}"), ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
    (destino / "run.json").write_text(json.dumps(_estado(run_id), ensure_ascii=False, indent=1), encoding="utf-8")
    print(destino)


if __name__ == "__main__":
    accion, *resto = sys.argv[1:]
    {"lanzar": lanzar, "avanzar": avanzar, "responder": responder, "exportar": exportar}[accion](*resto)
