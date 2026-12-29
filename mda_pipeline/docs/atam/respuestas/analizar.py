"""Análisis de la revisión experta del ATAM.

Uso: python analizar.py  -> escribe analisis.md junto a este archivo.
Codificación: Alta=3, Media=2, Baja=1. Autor = árbol de utilidad final del Cap. 4 (importancia, dificultad).
"""
from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path
from statistics import mean

AQUI = Path(__file__).parent
NIVEL = {"Alta": 3, "Media": 2, "Baja": 1}
LETRA = {"A": 3, "M": 2, "B": 1}
# Tabla tab del árbol de utilidad (04_Diseno_Arquitectura.tex): (importancia, dificultad)
AUTOR = {
    "ESC-01": "AM", "ESC-02": "AA", "ESC-03": "AB", "ESC-04": "AM", "ESC-05": "AA",
    "ESC-06": "MA", "ESC-07": "MM", "ESC-08": "MA", "ESC-09": "MM", "ESC-10": "MM",
    "ESC-11": "MA", "ESC-12": "AM", "ESC-13": "MB",
}
# Importancia inicial de los escenarios que el autor ajustó tras la revisión experta
INICIAL = {"ESC-07": "A", "ESC-08": "A", "ESC-11": "B", "ESC-12": "M"}
ESCS = sorted(AUTOR)


def leer():
    filas = list(csv.reader(open(AQUI / "respuestas-revision-experta.csv", encoding="utf-8")))
    cab, datos = filas[0], filas[1:]
    col = {}
    for i, h in enumerate(cab):
        m = re.search(r"\[(ESC-\d\d)", h)
        if not m:
            continue
        tipo = "imp" if h.startswith("¿Qué importancia") else "dif" if h.startswith("¿Qué dificultad") else "atiende"
        col[(tipo, m.group(1))] = i
    abiertas = {h: i for i, h in enumerate(cab) if i >= 47}
    perfil = [(r[2].strip(), r[3], r[4].strip(), r[5]) for r in datos]
    return datos, col, abiertas, perfil


def kappa_ponderado(a, b, cats=(1, 2, 3)):
    """Kappa de Cohen con pesos lineales."""
    n, k = len(a), len(cats)
    w = lambda i, j: 1 - abs(i - j) / (k - 1)
    po = sum(w(x, y) for x, y in zip(a, b)) / n
    pa, pb = Counter(a), Counter(b)
    pe = sum(w(i, j) * pa[i] / n * pb[j] / n for i in cats for j in cats)
    return None if pe == 1 else (po - pe) / (1 - pe)


def fleiss(tabla, cats=(1, 2, 3)):
    """Kappa de Fleiss; tabla = lista de listas de calificaciones por ítem."""
    n = len(tabla[0])
    N = len(tabla)
    p_j = {c: sum(r.count(c) for r in tabla) / (N * n) for c in cats}
    P_i = [(sum(r.count(c) ** 2 for c in cats) - n) / (n * (n - 1)) for r in tabla]
    Pb, Pe = mean(P_i), sum(v * v for v in p_j.values())
    return None if Pe == 1 else (Pb - Pe) / (1 - Pe)


def fmt(x):
    return "n/d" if x is None else f"{x:.2f}".replace(".", ",")


def main():
    datos, col, abiertas, perfil = leer()
    R = len(datos)
    out = [f"# Revisión experta del ATAM: análisis\n\n{R} evaluadores externos, ninguno tutor. "
           "Codificación Alta=3, Media=2, Baja=1. Generado por `analizar.py`.\n"]
    out.append("## Perfil\n\n| Rev. | Formación | Experiencia | Rol | ¿Evaluó arquitecturas antes? |\n|---|---|---|---|---|")
    for i, p in enumerate(perfil, 1):
        out.append(f"| R{i} | {p[0]} | {p[1]} | {p[2]} | {p[3]} |")

    resumen = {}
    for tipo, idx, nombre in (("imp", 0, "Importancia"), ("dif", 1, "Dificultad")):
        final = tipo == "imp"  # la importancia se ajustó tras la revisión; la dificultad, no
        ref = "Final" if final else "Autor"
        out.append(f"\n## {nombre} por escenario\n\n| Esc. | {ref} | " + " | ".join(f"R{i}" for i in range(1, R + 1))
                   + f" | Mediana panel | Coinciden con {'la final' if final else 'autor'} | Difieren 2 niveles |\n|" + "---|" * (R + 5))
        coinc_mayoria = dos_niveles = 0
        por_rev = {i: [] for i in range(R)}
        autor_vec, tabla = [], []
        for e in ESCS:
            a = LETRA[AUTOR[e][idx]]
            v = [NIVEL.get(datos[r][col[(tipo, e)]].strip()) for r in range(R)]
            for r in range(R):
                por_rev[r].append(v[r])
            autor_vec.append(a)
            tabla.append(v)
            med = sorted(v)[R // 2] if R % 2 else sorted(v)[R // 2 - 1: R // 2 + 1]
            med_txt = str(med) if R % 2 else "/".join(map(str, sorted(set(med))))
            c = sum(x == a for x in v)
            d2 = sum(abs(x - a) == 2 for x in v)
            moda, frec = Counter(v).most_common(1)[0]
            if moda == a and frec > R / 2 - 0.5 and c >= R / 2:
                coinc_mayoria += 1
            if d2:
                dos_niveles += 1
            inv = {3: "A", 2: "M", 1: "B"}
            out.append(f"| {e} | {inv[a]} | " + " | ".join(inv[x] for x in v) + f" | {med_txt} | {c}/{R} | {d2} |")
        kappas = [kappa_ponderado(autor_vec, por_rev[r]) for r in range(R)]
        acuerdo_exacto = mean(sum(x == a for x, a in zip(por_rev[r], autor_vec)) / len(ESCS) for r in range(R))
        resumen[nombre] = (coinc_mayoria, dos_niveles, kappas, fleiss(tabla), acuerdo_exacto)
        if final:
            nota = ", ".join(f"{e} {v}" for e, v in INICIAL.items())
            out.append(f"\nImportancia ajustada por el autor tras la revisión; valores iniciales: {nota}.\n\n"
                       f"Escenarios donde la mayoría del panel coincide con la priorización final: **{coinc_mayoria} de {len(ESCS)}**. "
                       f"Escenarios con algún desacuerdo de dos niveles: **{dos_niveles}**.\n\n"
                       f"Kappa de Fleiss entre los {R} revisores: {fmt(resumen[nombre][3])}. "
                       "Con solo 13 ítems el kappa es inestable (Feinstein y Cicchetti, 1990).")
            continue
        out.append(f"\nEscenarios donde al menos la mitad del panel coincide con el autor: **{coinc_mayoria} de {len(ESCS)}**. "
                   f"Escenarios con algún desacuerdo de dos niveles: **{dos_niveles}**. "
                   f"Acuerdo exacto medio revisor–autor: {fmt(acuerdo_exacto)}.\n\n"
                   "Kappa ponderado (lineal) de cada revisor con el autor: "
                   + ", ".join(f"R{i + 1} {fmt(k)}" for i, k in enumerate(kappas))
                   + f". Kappa de Fleiss entre los {R} revisores: {fmt(resumen[nombre][3])}. "
                   "Con 13 ítems concentrados en «Alta» el kappa es inestable (Feinstein y Cicchetti, 1990).")

    out.append("\n## ¿La arquitectura atiende el escenario?\n\n| Esc. | " + " | ".join(f"R{i}" for i in range(1, R + 1)) + " | Tratamiento |\n|" + "---|" * (R + 2))
    for e in ESCS:
        v = [datos[r][col[("atiende", e)]].strip() for r in range(R)]
        if all(x == "Sí" for x in v):
            t = "no‑riesgo reforzado"
        elif any(x == "No" for x in v):
            t = "riesgo candidato (contrastar con el análisis)"
        elif any(x.startswith("Parcial") for x in v):
            t = "posible punto de sensibilidad"
        else:
            t = "evidencia insuficiente (aparte)"
        out.append(f"| {e} | " + " | ".join(v) + f" | {t} |")

    out.append("\n## Respuestas abiertas (literales)\n")
    for h, i in abiertas.items():
        out.append(f"### {h}\n")
        for r in range(R):
            out.append(f"- R{r + 1}: {datos[r][i].strip()}")
        out.append("")
    (AQUI / "analisis.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    for k, (c, d, ks, f, ae) in resumen.items():
        con_autor = "" if k == "Importancia" else f" kappas {[fmt(x) for x in ks]} exacto {fmt(ae)}"
        print(f"{k} coinciden {c} dos niveles {d} fleiss {fmt(f)}{con_autor}")


if __name__ == "__main__":
    main()
