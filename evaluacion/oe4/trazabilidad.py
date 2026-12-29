"""OE4: consistencia estructural y trazabilidad modelo-codigo de las seis corridas oficiales del sistema.

Analisis posterior sobre artefactos guardados: sin modelos de lenguaje, sin Atlas y sin volver a ejecutar nada.
Separa dos preguntas:

  1. EXISTENCIA (automatica, este script). Unidades y criterio:
     - entidad:   existe una tabla del PSM con ese origen_pim y una clase del ORM con ese __tablename__.
     - relacion:  la clave foranea del PSM y la del ORM van del lado "muchos" al lado "uno" que declara el PIM.
     - operacion: su historia de origen existe en el CIM, y tiene ruta en el PSM, ruta publicada en el OpenAPI
                  de la aplicacion en ejecucion, cuerpo en el codigo y sonda en la Macro-QA.
     - historia:  alguna operacion del PIM la declara como origen.
     - regla:     alguna invariante del PIM la declara en origen_cim; aparte, si llega a una restriccion del PSM.
  2. CORRECCION (la decide el autor en revision.html). Todas las reglas sin vinculo y una muestra al azar, con
     semilla fija, de 5 vinculos por corrida: 3 regla-invariante y 2 historia-operacion.

Codex y OpenCode no producen modelos intermedios, asi que no tienen vinculos que contar.

Uso, desde la raiz del repo:  python evaluacion/oe4/trazabilidad.py
Escribe en evaluacion/oe4/resultados/trazabilidad/: existencia.json, existencia.md y revision.html.
"""

from __future__ import annotations

import html
import json
import random
import re
from collections import Counter
from pathlib import Path

RESULTADOS = Path(__file__).resolve().parent / "resultados"
DESTINO = RESULTADOS / "trazabilidad"
OFICIALES = {"tienda_rural": ("b61824", "01f702", "d93496"), "ferreteria": ("07c384", "353320", "f7b065")}
SEMILLA = 20261226


def leer(ruta: Path) -> dict:
    return json.loads(ruta.read_text(encoding="utf-8"))


def cargar(caso: str, corrida: str) -> dict:
    base = RESULTADOS / caso / f"pipeline-{corrida}" / f"medir-{corrida}"
    d = {n: leer(base / f"{n}.json") for n in ("CIM", "PIM", "PSM", "CODE", "DOCKER")}
    d["openapi"] = leer(RESULTADOS / caso / f"pipeline-medir-{corrida}" / "openapi.json")
    return d


def historias_de(op: dict) -> list[str]:
    return [h for h in (op["origen_cim"], *op.get("otras_historias", [])) if h]


def hijo_padre(rel: dict) -> tuple[str, str]:
    """(lado con la clave foranea, lado referenciado)."""
    if rel["cardinalidad"] == "uno_a_muchos":
        return rel["destino"], rel["origen"]
    if rel["cardinalidad"] == "muchos_a_uno":
        return rel["origen"], rel["destino"]
    raise SystemExit(f"Cardinalidad sin criterio definido: {rel['cardinalidad']}")


def existencia(d: dict) -> dict:
    cim, pim, psm, code = d["CIM"], d["PIM"], d["PSM"], d["CODE"]
    tabla_de = {t["nombre"]: t["origen_pim"] for t in psm["tablas"]}
    orm: Counter = Counter()
    clases = set()
    for a in code["archivos"]:
        if not a["ruta"].endswith(".py"):
            continue
        for bloque in re.split(r"(?=__tablename__)", a["contenido"])[1:]:
            t = re.match(r"__tablename__\s*=\s*[\"'](\w+)", bloque).group(1)
            clases.add(t)
            for destino in re.findall(r"ForeignKey\(\s*[\"'](\w+)\.", bloque):
                orm[(tabla_de.get(t), tabla_de.get(destino))] += 1
    fk = Counter((t["origen_pim"], tabla_de.get(k["tabla_referenciada"])) for t in psm["tablas"] for k in t["claves_foraneas"])
    rel = Counter(hijo_padre(r) for r in pim["relaciones"])
    plano = lambda s: re.sub(r"\{[^}]*\}", "{}", s)  # noqa: E731
    publicadas = {(plano(p), m.upper()) for p, ms in d["openapi"]["paths"].items() for m in ms}
    hus = {h["identificador"] for h in cim["historias_usuario"]}
    rutas: dict[str, list] = {}
    for r in psm["rutas"]:
        rutas.setdefault(r["origen_pim"], []).append((plano(r["ruta"]), r["metodo"]))
    cuerpos = {c["operacion"] for c in code["cuerpos"]}
    sondas = {s["origen_pim"] for s in d["DOCKER"]["sondas"]}
    completas = [o for o in pim["operaciones"] if (i := o["identificador"]) and historias_de(o) and set(historias_de(o)) <= hus
                 and rutas.get(i) and all(r in publicadas for r in rutas[i]) and i in cuerpos and i in sondas]
    usadas = {h for o in pim["operaciones"] for h in historias_de(o)}
    en_pim = {i["origen_cim"] for e in pim["entidades"] for i in e.get("invariantes", [])}
    en_psm = {r["origen_cim"] for t in psm["tablas"] for r in t["restricciones"] if r.get("origen_cim")}
    reglas = [r["identificador"] for r in cim["reglas_negocio"]]
    return {
        "entidades": [sum(1 for t in psm["tablas"] if t["nombre"] in clases and t["origen_pim"] in {e["identificador"] for e in pim["entidades"]}), len(pim["entidades"])],
        "relaciones": [sum((rel & fk & orm).values()), sum(rel.values())],
        "claves_foraneas_sin_relacion": sum(((fk | orm) - rel).values()),
        "operaciones": [len(completas), len(pim["operaciones"])],
        "historias": [len(hus & usadas), len(hus)],
        "reglas_en_pim": [sum(r in en_pim for r in reglas), len(reglas)],
        "reglas_en_psm": [sum(r in en_psm for r in reglas), len(reglas)],
        "origenes_inexistentes": sorted((en_pim | en_psm) - set(reglas)),
        "reglas_sin_vinculo": [r for r in reglas if r not in en_pim],
    }


def codigo_de(d: dict, nombre: str) -> str:
    for a in d["CODE"]["archivos"]:
        if a["ruta"].endswith(f"/{nombre}.py"):
            return a["contenido"]
    return ""


def condiciones(o: dict) -> list[str]:
    salida = []
    for clave, titulo in (("precondiciones", "Exige"), ("postcondiciones", "Deja"), ("resultado", "Devuelve")):
        for c in o.get(clave) or []:
            texto = c.get("texto") or c.get("descripcion") or c.get("nombre") or ""
            salida.append(f"<li><b>{titulo}:</b> {html.escape(texto)}<br><code>{html.escape(str(c.get('ocl') or c.get('expresion') or ''))}</code></li>")
    return salida


def candidatas(d: dict, regla: dict) -> list[dict]:
    """Operaciones donde la regla podria cumplirse: las que mas terminos suyos mencionan (sin juzgar)."""
    terminos = set(regla["terminos_glosario"])
    puntos = lambda o: sum(bool(re.search(rf"\b{re.escape(t)}\b", json.dumps(o, ensure_ascii=False))) for t in terminos)  # noqa: E731
    ops = sorted(d["PIM"]["operaciones"], key=lambda o: (-puntos(o), -len(condiciones(o)), o["identificador"]))
    return [o for o in ops if puntos(o)][:4]


def fichas(datos: dict) -> list[dict]:
    azar, salida = random.Random(SEMILLA), []
    for (caso, corrida), d in datos.items():
        reglas = {r["identificador"]: r for r in d["CIM"]["reglas_negocio"]}
        sin = existencia(d)["reglas_sin_vinculo"]
        for r in sin:
            regla, bloques = reglas[r], []
            for o in candidatas(d, regla):
                bloques.append(f"<details><summary>{o['identificador']} {o['nombre']}: {html.escape(o['descripcion'])}</summary><ul>{''.join(condiciones(o))}</ul>"
                               f"<details><summary>Código generado</summary><pre>{html.escape(codigo_de(d, o['nombre']))}</pre></details></details>")
            salida.append({"id": f"{corrida}-{r}", "tipo": "sin_vinculo", "caso": caso, "pregunta": "¿El diseño y el código cumplen esta regla?",
                           "izq": f"<b>{r}</b> ({regla['tipo']}). {html.escape(regla['enunciado'])}", "der": "<p>Operaciones relacionadas, para buscar la respuesta:</p>" + "".join(bloques)})
        invs = [(e["identificador"], i) for e in d["PIM"]["entidades"] for i in e.get("invariantes", []) if i["origen_cim"] in reglas]
        for n, (ent, i) in enumerate(azar.sample(invs, 3)):
            r = reglas[i["origen_cim"]]
            salida.append({"id": f"{corrida}-inv{n + 1}", "tipo": "regla_invariante", "caso": caso, "pregunta": "¿La restricción corresponde a esta regla y dice lo mismo?",
                           "izq": f"<b>{r['identificador']}</b>. {html.escape(r['enunciado'])}",
                           "der": f"<p>Restricción en <b>{ent}</b>: {html.escape(i['texto'])}</p><code>{html.escape(i['ocl'] or '')}</code>"})
        hus = {h["identificador"]: h for h in d["CIM"]["historias_usuario"]}
        for n, o in enumerate(azar.sample(d["PIM"]["operaciones"], 2)):
            h = hus[o["origen_cim"]]
            salida.append({"id": f"{corrida}-op{n + 1}", "tipo": "historia_operacion", "caso": caso, "pregunta": "¿Esta operación hace falta para cumplir esta historia?",
                           "izq": f"<b>{h['identificador']}</b>. {html.escape(h['necesidad'])}", "der": f"<p><b>{o['identificador']} {o['nombre']}</b>: {html.escape(o['descripcion'])}</p><ul>{''.join(condiciones(o))}</ul>"})
    return salida


PAGINA = """<!doctype html><html lang="es"><meta charset="utf-8"><title>Revisión de vínculos</title><style>
body{font:16px/1.5 system-ui;max-width:900px;margin:0 auto;padding:16px;color:#1b2430;background:#fff}
header{position:sticky;top:0;background:#fff;border-bottom:1px solid #ccd;padding:8px 0;z-index:1}
article{border:1px solid #ccd;border-radius:6px;padding:16px;margin:16px 0}article.ok{border-color:#2a7d4f}
.r{background:#eef3fa;padding:8px 12px;border-radius:4px}code,pre{font:13px/1.45 Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere}
pre{background:#f5f6f8;padding:8px;max-height:420px;overflow:auto}details{margin:6px 0}summary{cursor:pointer}
label{margin-right:16px;display:inline-block}input[type=text]{width:100%;padding:6px;margin-top:8px;box-sizing:border-box}button{padding:8px 14px}</style>
<header><b id="n"></b> <button id="b">Descargar respuestas</button></header>
<h1>Revisión de vínculos entre reglas, modelos y código</h1>
<p>Responde según lo que se ve en cada ficha. <b>En parte</b> significa que cubre solo un trozo. Si dudas, elige <b>No se puede saber</b> y anota por qué. Las respuestas se guardan en este navegador; al terminar, descárgalas.</p>
<main></main><script>const F=__FICHAS__,K='trazabilidad-oe4',R=JSON.parse(localStorage.getItem(K)||'{}'),O=['Sí','En parte','No','No se puede saber'],T={sin_vinculo:'Regla sin vínculo',regla_invariante:'Regla y restricción',historia_operacion:'Historia y operación'};
const m=document.querySelector('main');function g(){localStorage.setItem(K,JSON.stringify(R));const h=F.filter(f=>R[f.id]?.r).length;n.textContent=h+' de '+F.length+' respondidas'}
F.forEach((f,i)=>{const a=document.createElement('article');a.innerHTML=`<small>${i+1}. ${T[f.tipo]} · ${f.caso.replace('_',' ')} · ${f.id}</small><p class="r">${f.izq}</p>${f.der}<p><b>${f.pregunta}</b></p>`+O.map(o=>`<label><input type="radio" name="${f.id}" value="${o}"> ${o}</label>`).join('')+`<input type="text" aria-label="Comentario" placeholder="Comentario (opcional)">`;
const x=R[f.id]||={};a.querySelectorAll('[type=radio]').forEach(e=>{e.checked=e.value===x.r;e.onchange=()=>{x.r=e.value;a.className='ok';g()}});const c=a.querySelector('[type=text]');c.value=x.c||'';c.oninput=()=>{x.c=c.value;g()};if(x.r)a.className='ok';m.append(a)});g();
b.onclick=()=>{const l=document.createElement('a');l.href=URL.createObjectURL(new Blob([JSON.stringify(R,null,1)],{type:'application/json'}));l.download='respuestas.json';l.click()}</script></html>"""


def main() -> int:
    datos = {(c, x): cargar(c, x) for c, xs in OFICIALES.items() for x in xs}
    filas = {f"{c}/{x}": existencia(d) for (c, x), d in datos.items()}
    claves = ("entidades", "relaciones", "operaciones", "historias", "reglas_en_pim", "reglas_en_psm")
    total = {k: [sum(f[k][0] for f in filas.values()), sum(f[k][1] for f in filas.values())] for k in claves}
    DESTINO.mkdir(parents=True, exist_ok=True)
    (DESTINO / "existencia.json").write_text(json.dumps({"corridas": filas, "total": total}, ensure_ascii=False, indent=1), encoding="utf-8")
    md = ["# Existencia de vinculos por corrida (sistema, OE4)", "", "| Corrida | " + " | ".join(claves) + " |", "|---|" + "---|" * len(claves)]
    for n, f in [*filas.items(), ("**Total**", total)]:
        md.append(f"| {n} | " + " | ".join(f"{f[k][0]}/{f[k][1]}" for k in claves) + " |")
    md += ["", f"Claves foraneas sin relacion en el PIM: {sum(f['claves_foraneas_sin_relacion'] for f in filas.values())}. "
           f"Origenes que no existen en el CIM: {sum(len(f['origenes_inexistentes']) for f in filas.values())}."]
    (DESTINO / "existencia.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    fs = fichas(datos)
    (DESTINO / "revision.html").write_text(PAGINA.replace("__FICHAS__", json.dumps(fs, ensure_ascii=False).replace("</", "<\\/")), encoding="utf-8")
    print("\n".join(md)); print(Counter(f["tipo"] for f in fs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
