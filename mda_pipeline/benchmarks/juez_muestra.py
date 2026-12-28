"""Pagina HTML para que el autor etiquete a ciegas la muestra del juez (ADR-056).

No muestra el modelo que genero el artefacto ni lo que dijo el juez. Las etiquetas se
guardan en el navegador mientras se trabaja y se descargan como JSON para
`run_oe3.py acuerdo --etiquetas <archivo>`.
"""

from __future__ import annotations

import html
import json
from typing import Any

from benchmarks.juez import prompt_del_juez

OPCIONES = {
    "cobertura": ("cubierto", "parcial", "ausente", "abstencion"),
    "fidelidad": ("trazado", "inventado", "contradice", "abstencion"),
    "cuerpo": ("cumple", "parcial", "no_cumple", "abstencion"),
}

PREGUNTA = {
    "cobertura": "¿El candidato cubre este elemento aprobado?",
    "fidelidad": "¿Este elemento del candidato se apoya en la entrada?",
    "cuerpo": "¿El cuerpo cumple su contrato?",
}


def _buscar(valor: Any, identificador: str) -> Any:
    """El primer diccionario con ese identificador dentro de un artefacto."""
    if isinstance(valor, dict):
        if valor.get("identificador") == identificador:
            return valor
        hijos = valor.values()
    elif isinstance(valor, list):
        hijos = valor
    else:
        return None
    for hijo in hijos:
        encontrado = _buscar(hijo, identificador)
        if encontrado is not None:
            return encontrado
    return None


def _json(valor: Any) -> str:
    return html.escape(json.dumps(valor, ensure_ascii=False, indent=1))


def _fila(artefacto_id: str, tipo: str, identificador: str, contenido: Any) -> str:
    opciones = "".join(f'<option value="{o}">{o}</option>' for o in OPCIONES[tipo])
    return (
        f'<div class="fila"><div class="elem"><b>{html.escape(identificador)}</b>'
        f'<pre>{_json(contenido)}</pre></div>'
        f'<label>{PREGUNTA[tipo]}<select data-a="{artefacto_id}" data-e="{html.escape(identificador)}">'
        f'<option value="">—</option>{opciones}</select></label></div>'
    )


def _seccion(a: dict[str, Any]) -> str:
    if a["agente"] == "CODE":
        filas = "".join(_fila(a["id"], "cuerpo", i, _buscar(a["candidato"], i)) for i in a["aprobados"])
        cuerpo = f"<h4>Cuerpos</h4>{filas}"
    else:
        cobertura = "".join(_fila(a["id"], "cobertura", i, _buscar(a["entrada"], i)) for i in a["aprobados"])
        fidelidad = "".join(_fila(a["id"], "fidelidad", i, _buscar(a["candidato"], i)) for i in a["candidatos"])
        cuerpo = f"<h4>Cobertura de lo aprobado</h4>{cobertura}<h4>Fidelidad del candidato</h4>{fidelidad}"
    return (
        f'<section><h3>{a["id"]} · {a["agente"]}</h3>'
        f'<details><summary>Entrada aprobada completa</summary><pre>{_json(a["entrada"])}</pre></details>'
        f'<details><summary>Artefacto candidato completo</summary><pre>{_json(a["candidato"])}</pre></details>'
        f"{cuerpo}</section>"
    )


def _rubrica(agente: str) -> str:
    """Las definiciones de las etiquetas, tal como las recibe el juez en su prompt."""
    texto = prompt_del_juez(agente)
    inicio, fin = texto.index("1. COBERTURA"), texto.index("Criterios:")
    return (f'<details open><summary><b>Definiciones para {html.escape(agente)}</b> (las mismas que recibe el evaluador)</summary>'
            f"<pre>{html.escape(texto[inicio:fin].strip())}</pre></details>")


def pagina(nombre: str, artefactos: list[dict[str, Any]], con_rubrica: bool = False) -> str:
    secciones = "".join(_seccion(a) for a in artefactos)
    rubrica = "".join(_rubrica(agente) for agente in sorted({a["agente"] for a in artefactos})) if con_rubrica else ""
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Muestra del juez</title>
<style>
:root {{ --fondo:#fafaf9; --texto:#1c1917; --borde:#d6d3d1; --suave:#f5f5f4; --acento:#1d4ed8; }}
@media (prefers-color-scheme: dark) {{ :root {{ --fondo:#1c1917; --texto:#f5f5f4; --borde:#44403c; --suave:#292524; --acento:#93c5fd; }} }}
body {{ background:var(--fondo); color:var(--texto); font:15px/1.5 system-ui,sans-serif; margin:0 auto; max-width:1100px; padding:16px; }}
section {{ border:1px solid var(--borde); border-radius:8px; padding:12px 16px; margin:16px 0; }}
pre {{ background:var(--suave); padding:8px; border-radius:6px; white-space:pre-wrap; word-break:break-word; font-size:12px; max-height:260px; overflow:auto; }}
.fila {{ display:grid; grid-template-columns:1fr 260px; gap:12px; border-top:1px solid var(--borde); padding:8px 0; }}
@media (max-width:700px) {{ .fila {{ grid-template-columns:1fr; }} }}
label {{ display:flex; flex-direction:column; gap:4px; font-size:13px; }}
select {{ font-size:14px; padding:4px; }}
#barra {{ position:sticky; top:0; background:var(--fondo); padding:8px 0; border-bottom:1px solid var(--borde); display:flex; gap:12px; align-items:center; flex-wrap:wrap; }}
button {{ background:var(--acento); color:#fff; border:0; border-radius:6px; padding:6px 12px; font-size:14px; cursor:pointer; }}
</style></head><body>
<div id="barra"><b>Muestra {html.escape(nombre)}</b><span id="progreso"></span><button id="bajar">Descargar etiquetas</button></div>
<p>Etiqueta cada elemento sin pensar en quién generó el artefacto. Abstente solo si de verdad no se puede decidir.
Tus respuestas se guardan en este navegador; al terminar, descarga el JSON.</p>
{rubrica}
{secciones}
<script>
const CLAVE = "muestra-juez-{html.escape(nombre)}";
const selects = [...document.querySelectorAll("select")];
let guardado = {{}};
try {{ guardado = JSON.parse(localStorage.getItem(CLAVE) || "{{}}"); }} catch (e) {{}}
function progreso() {{
  const hechos = selects.filter(s => s.value).length;
  document.getElementById("progreso").textContent = hechos + " / " + selects.length + " etiquetados";
}}
selects.forEach(s => {{
  const k = s.dataset.a + "|" + s.dataset.e;
  if (guardado[k]) s.value = guardado[k];
  s.addEventListener("change", () => {{
    guardado[k] = s.value;
    try {{ localStorage.setItem(CLAVE, JSON.stringify(guardado)); }} catch (e) {{}}
    progreso();
  }});
}});
progreso();
document.getElementById("bajar").addEventListener("click", () => {{
  const etiquetas = {{}};
  selects.filter(s => s.value).forEach(s => {{ (etiquetas[s.dataset.a] ||= {{}})[s.dataset.e] = s.value; }});
  const blob = new Blob([JSON.stringify({{ muestra: "{html.escape(nombre)}", etiquetas }}, null, 1)], {{ type: "application/json" }});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "etiquetas-{html.escape(nombre)}.json";
  a.click();
}});
</script></body></html>
"""
