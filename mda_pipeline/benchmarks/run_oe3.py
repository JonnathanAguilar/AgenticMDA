"""OE3: seleccion del modelo por agente, del mas barato al mas caro (ADR-023, umbrales v2).

    # 1. Piloto: 1 caso x 1 repeticion por agente y modelo, para medir el costo por ensayo
    #    y ordenar la escalera de cada agente (los modelos que razonan no se ordenan por lista).
    python benchmarks/run_oe3.py piloto --si

    # 2. Escalado: por agente, 6 casos x 3 repeticiones del modelo mas barato; si no cumple
    #    TODOS los umbrales registrados, el siguiente. Se detiene en el primero que cumple.
    python benchmarks/run_oe3.py escalar --si [--agentes CIM PIM CODE] [--reducir-caros]

    # 3. Informe sin llamadas (lo que ya esta en Atlas).
    python benchmarks/run_oe3.py informe

Version 3 (ADR-056, umbrales_v3.json): los 4 candidatos se corren completos, el juez LLM
mide la correccion y la regla se aplica despues, sin llamadas.

    python benchmarks/run_oe3.py calibrar --si                    # sensibilidad y estabilidad del juez
    python benchmarks/run_oe3.py generar --si                     # 4 modelos x 3 agentes x 6 casos x 3
    python benchmarks/run_oe3.py juzgar --si                      # anclas y ensayos validos (Opus)
    python benchmarks/run_oe3.py muestra --experimentos oe3-v3    # HTML para etiquetar a ciegas
    python benchmarks/run_oe3.py juzgar --si --juez secundario --solo-muestra   # Sonnet sobre la muestra
    python benchmarks/run_oe3.py acuerdo --etiquetas etiquetas.json
    python benchmarks/run_oe3.py seleccionar                      # celdas + regla registrada

Sin `--si` no se invoca a ningun modelo: se muestran el plan, los ensayos que faltan y el
costo estimado con el piloto. Los ensayos ya registrados se omiten (la corrida se reanuda).

Instrumento fijo: el agente de aceptacion de la Macro-QA corre siempre con
`deepseek-flash` (umbrales_v2.json, agentes_fuera.ACEPTACION), y las entradas son las
congeladas v5 (benchmarks/congelar_entradas.py; simple, mascotas y kardex desde R3b; medio,
complejo y farmacia desde R3c, despues de los arreglos de la reunion 03), verificadas por
SHA-256. El piloto (oe3-v2-piloto) corrio con las v3 y la calibracion del juez con las v4.

    # Humo antes de la corrida formal: 1 caso x 1 repeticion por agente y modelo (12 ensayos)
    python benchmarks/run_oe3.py generar --si --experimento oe3-v3-humo --casos facturacion_tienda --repeticiones 1
    python benchmarks/run_oe3.py juzgar --si --experimento oe3-v3-humo
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from benchmarks import oe3  # noqa: E402
from benchmarks.arnes import cargar_referencias, ejecutar_matriz, matriz, prompts_del_experimento  # noqa: E402
from benchmarks.congelar_entradas import CASOS_OE3  # noqa: E402
from benchmarks.modelos import catalogo, costo_o_nada, precio, tabla_de_precios, version_modelos  # noqa: E402

RESULTADOS = RAIZ / "benchmarks" / "resultados"
VERSION = "v5"
CASO_PILOTO = "facturacion_tienda"
MODELO_ACEPTACION = "deepseek-flash"


def _documento_umbrales() -> dict[str, Any]:
    return json.loads(oe3.UMBRALES_V2.read_text(encoding="utf-8"))


def _documento_v3() -> dict[str, Any]:
    return json.loads(oe3.UMBRALES_V3.read_text(encoding="utf-8"))


def _registro() -> Any:
    from services import ensayos_repository

    class RegistroAtlas:
        def existe(self, clave: dict) -> bool:
            return ensayos_repository.existe(clave)

        def guardar(self, documento: dict) -> bool:
            return ensayos_repository.guardar(documento)

    ensayos_repository.ensure_indexes()
    return RegistroAtlas()


def _instrumento(prompts: Any) -> dict[str, Any]:
    from schemas.state import LayerName

    return {"paquete": prompts[LayerName.DOCKER], "llm": catalogo()[MODELO_ACEPTACION].construir()}


def _correr(
    configuraciones: list, prompts: Any, registro: Any, aceptacion: dict[str, Any] | None, fase: str = "escalado"
) -> None:
    """Ejecuta los ensayos pendientes de uno en uno: si uno falla, se anota y se sigue.

    El agente ya convierte sus fallos en el estado 'error' del ensayo; esto cubre lo que
    queda fuera (Docker caido, Atlas sin conexion), para que un lote nocturno no se pare. El
    ensayo que falla asi no se registra: queda pendiente y la proxima corrida lo retoma.
    """
    precios = tabla_de_precios()
    metadatos = {"version_modelos": version_modelos(), "version_precios": precios["version"],
                 "instrumento_aceptacion": MODELO_ACEPTACION, "fase": fase, "exploratorio": fase == "piloto"}
    pendientes = [c for c in configuraciones if not registro.existe(asdict(c))]
    for i, config in enumerate(pendientes, start=1):
        etiqueta = f"  [{i}/{len(pendientes)}] {config.agente:<5} {config.modelo:<18} {config.caso:<22} r{config.repeticion}"
        try:
            for documento in ejecutar_matriz(
                [config],
                cargar_entradas=lambda caso: cargar_referencias(caso, VERSION),
                construir_llm=lambda nombre: catalogo()[nombre].construir(),
                registro=registro,
                costear=lambda modelo, tokens: costo_o_nada(modelo, tokens, precios),
                macro_qa=True,
                metadatos=metadatos,
                prompts=prompts,
                aceptacion=aceptacion,
            ):
                print(
                    f"{etiqueta} -> {documento['estado']} ({documento['intentos']} int., "
                    f"{documento['tokens'].get('total', 0)} tok, {documento.get('costo_usd')} USD)",
                    flush=True,
                )
        except Exception as exc:  # noqa: BLE001 - el lote sigue; el ensayo queda pendiente
            print(f"{etiqueta} -> FALLO DEL ENTORNO, queda pendiente: {type(exc).__name__}: {exc}"[:600], flush=True)


def _celda(
    experimento: str, agente: str, modelo: str, umbrales: dict[str, float] | None = None,
    anclas_aceptacion: dict[str, float] | None = None,
) -> dict[str, Any]:
    """La fila v2 de (agente, modelo) con lo que ya esta registrado."""
    from services import ensayos_repository

    ensayos = [
        e for e in ensayos_repository.listar(experimento, sin_artefacto=False)
        if e["agente"] == agente and e["modelo"] == modelo
    ]
    entradas: dict[str, Any] = {}
    for ensayo in ensayos:
        caso = ensayo["caso"]
        if caso not in entradas:
            entradas[caso] = cargar_referencias(caso, VERSION)
        ensayo["metricas_v2"] = oe3.metricas_del_ensayo(ensayo, entradas[caso])
    return oe3.resumir_celda_v2(ensayos, umbrales, anclas_aceptacion) if ensayos else {}


def _guardar(nombre: str, documento: dict[str, Any]) -> Path:
    RESULTADOS.mkdir(parents=True, exist_ok=True)
    destino = RESULTADOS / f"{nombre}.json"
    destino.write_text(json.dumps(documento, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return destino


# --------------------------------------------------------------------------
# Subcomandos
# --------------------------------------------------------------------------


def piloto(args: argparse.Namespace) -> int:
    documento = _documento_umbrales()
    experimento = f"{args.experimento}-piloto"
    diseno = documento["diseno"].get("piloto") or {}
    modelos = args.modelos or diseno.get("modelos") or documento["modelos"]
    caso = args.caso or diseno.get("caso") or CASO_PILOTO
    configuraciones = matriz(experimento, args.agentes, modelos, [caso], 1)
    print(f"Piloto {experimento} (exploratorio): {len(configuraciones)} ensayos; {', '.join(modelos)}; caso {caso}.")
    if not args.si:
        print("Ejecucion en seco: anade --si para invocar a los modelos.")
        return 0
    prompts = prompts_del_experimento()
    _correr(configuraciones, prompts, _registro(), _instrumento(prompts), fase="piloto")
    costos = {
        agente: {
            modelo: fila["costo_medio_ensayo_usd"]
            for modelo in modelos
            if (fila := _celda(experimento, agente, modelo)) and fila.get("costo_medio_ensayo_usd") is not None
        }
        for agente in args.agentes
    }
    destino = _guardar(experimento, {
        "experimento": experimento,
        "fase": "piloto",
        "exploratorio": True,
        "proposito": diseno.get("proposito", "Ordenar la escalera de cada agente por el costo medido."),
        "caso": caso,
        "modelos": modelos,
        "costo_medio_ensayo_usd": costos,
    })
    print(f"\nCosto medio por ensayo -> {destino.relative_to(RAIZ)}")
    for agente, por_modelo in costos.items():
        orden = sorted(por_modelo.items(), key=lambda par: par[1])
        print(f"  {agente}: " + ", ".join(f"{m} {c:.4f}" for m, c in orden))
    return 0


def _costos_piloto(experimento: str) -> dict[str, dict[str, float]] | None:
    ruta = RESULTADOS / f"{experimento}-piloto.json"
    return json.loads(ruta.read_text(encoding="utf-8"))["costo_medio_ensayo_usd"] if ruta.is_file() else None


def _repeticiones(documento: dict[str, Any], modelo: str, reducir: bool = True) -> int:
    """3 por caso; los modelos caros, las reducidas (decision del 19-oct: siempre)."""
    reducidas = documento["diseno"].get("repeticiones_reducidas") or {}
    if reducir and modelo in reducidas.get("modelos", []):
        return int(reducidas["repeticiones"])
    return int(documento["diseno"]["repeticiones_por_caso"])


def escalar(args: argparse.Namespace) -> int:
    try:
        regla, documento = oe3.cargar_regla_v2(exigir_registrados=args.si)
    except oe3.UmbralesNoRegistrados as exc:
        raise SystemExit(str(exc)) from exc
    costos = _costos_piloto(args.experimento)
    precios = tabla_de_precios()
    mezcla = float(documento.get("mezcla_entrada", 0.8))
    ordenes = {
        agente: oe3.orden_de_la_escalera(agente, documento["modelos"], costos, lambda m: precio(m, precios), mezcla)
        for agente in args.agentes
    }
    for agente, orden in ordenes.items():
        maximo = sum(_repeticiones(documento, m, args.reducir_caros) for m in orden) * len(CASOS_OE3)
        estimado = sum(
            ((costos or {}).get(agente, {}).get(m) or 0) * _repeticiones(documento, m, args.reducir_caros) * len(CASOS_OE3)
            for m in orden
        )
        print(f"{agente}: {' -> '.join(orden)} | como maximo {maximo} ensayos"
              + (f", ~{estimado:.2f} USD si se llega al ultimo" if costos else " (sin piloto: costo desconocido)"))
    if not args.si:
        print("Ejecucion en seco: anade --si para invocar a los modelos (exige umbrales registrados).")
        return 0

    prompts = prompts_del_experimento()
    registro = _registro()
    aceptacion = _instrumento(prompts)
    resultado: dict[str, Any] = {}
    for agente, orden in ordenes.items():
        print(f"\n{agente}:")

        def evaluar(modelo: str, agente: str = agente) -> dict[str, Any]:
            repeticiones = _repeticiones(documento, modelo, args.reducir_caros)
            _correr(matriz(args.experimento, [agente], [modelo], CASOS_OE3, repeticiones), prompts, registro,
                    aceptacion if agente == "CODE" else None)
            fila = _celda(args.experimento, agente, modelo)
            print(f"  {modelo}: validez {fila.get('exito_final')} | {fila.get('metricas_v2')}")
            return fila

        resultado[agente] = oe3.escalar_v2(agente, orden, evaluar, regla)
        print(f"  -> elegido: {resultado[agente]['elegido']} (conforme: {resultado[agente]['conforme']})")

    destino = _guardar(args.experimento, {
        "experimento": args.experimento,
        "version_entradas": VERSION,
        "umbrales": documento,
        "ordenes": ordenes,
        "agentes": resultado,
        "precios": {k: v for k, v in precios.items() if not k.startswith("_")},
    })
    print(f"\nInforme: {destino.relative_to(RAIZ)}")
    return 0


def informe(args: argparse.Namespace) -> int:
    documento = _documento_umbrales()
    filas = {
        agente: {modelo: fila for modelo in documento["modelos"] if (fila := _celda(args.experimento, agente, modelo))}
        for agente in args.agentes
    }
    destino = _guardar(f"{args.experimento}-celdas", {"experimento": args.experimento, "celdas": filas})
    print(f"Celdas: {destino.relative_to(RAIZ)}")
    return 0


# --------------------------------------------------------------------------
# Version 3: juez LLM (ADR-056)
# --------------------------------------------------------------------------

JUICIOS = RESULTADOS / "juicios"
ANCLA = "ancla"


def _juez(rol: str) -> tuple[str, Any]:
    """(nombre del modelo, motor) del juez declarado en umbrales_v3.json. Sin thinking: salida forzada."""
    from benchmarks.modelos import Modelo

    d = _documento_v3()["jueces"][rol]
    modelo = Modelo(nombre=d["nombre"], proveedor=d["proveedor"], modelo=d["modelo"],
                    temperatura=d.get("temperatura"), extra=d.get("extra") or {})
    return d["modelo"], modelo.construir()


def _archivo_juicios(experimento: str, rol: str) -> Path:
    return JUICIOS / f"{experimento}--{rol}.json"


def _leer_juicios(experimento: str, rol: str) -> list[dict[str, Any]]:
    ruta = _archivo_juicios(experimento, rol)
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else []


def _clave_juicio(r: dict[str, Any]) -> tuple:
    return (r["agente"], r["modelo"], r["caso"], r["repeticion"], r.get("pasada", 1))


def _tareas_del_experimento(experimento: str, agentes: list[str]) -> list[tuple[dict[str, Any], Any]]:
    """(clave, tarea) de las anclas de cada caso y de cada ensayo valido del experimento."""
    from benchmarks import juez
    from services import ensayos_repository

    ensayos = [e for e in ensayos_repository.listar(experimento, sin_artefacto=False)
               if e["agente"] in agentes and e.get("estado") == "valido" and e.get("artefacto")]
    entradas: dict[tuple[str, str], Any] = {}

    def de(caso: str, version: str) -> Any:
        if (caso, version) not in entradas:
            entradas[(caso, version)] = cargar_referencias(caso, version)
        return entradas[(caso, version)]

    salida = []
    for caso, version in sorted({(e["caso"], e.get("version_entrada", VERSION)) for e in ensayos}):
        for agente in agentes:
            tarea = juez.tarea_de_la_ancla(agente, de(caso, version))
            if tarea:
                salida.append(({"agente": agente, "modelo": ANCLA, "caso": caso, "repeticion": 0,
                                "version_entrada": version}, tarea))
    for e in ensayos:
        version = e.get("version_entrada", VERSION)
        tarea = juez.tarea_del_ensayo(e["agente"], e["artefacto"], de(e["caso"], version))
        if tarea:
            clave = {k: e[k] for k in ("agente", "modelo", "caso", "repeticion")}
            salida.append(({**clave, "version_entrada": version}, tarea))
    return salida


def _juzgar_lote(experimento: str, rol: str, trabajos: list[tuple[dict[str, Any], Any]], paralelo: int) -> None:
    """Juzga los trabajos pendientes y guarda cada juicio en cuanto llega (reanudable)."""
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timezone

    from benchmarks import juez

    hechos = _leer_juicios(experimento, rol)
    vistos = {_clave_juicio(r) for r in hechos}
    pendientes = [(c, t) for c, t in trabajos if _clave_juicio(c) not in vistos]
    print(f"Juez {rol}: {len(pendientes)} pendientes de {len(trabajos)}.", flush=True)
    if not pendientes:
        return
    nombre, llm = _juez(rol)
    huellas = juez.huellas_de_los_prompts()
    precios = tabla_de_precios()
    candado = threading.Lock()
    JUICIOS.mkdir(parents=True, exist_ok=True)

    def uno(par: tuple[dict[str, Any], Any]) -> None:
        clave, tarea = par
        etiqueta = (f"{clave['agente']:<4} {clave['modelo']:<28} {clave['caso']:<22} "
                    f"r{clave['repeticion']} p{clave.get('pasada', 1)}")
        try:
            juicio, tokens = juez.juzgar(tarea, llm)
        except Exception as exc:  # noqa: BLE001 - queda pendiente para la proxima
            print(f"  {etiqueta} -> FALLO, queda pendiente: {type(exc).__name__}: {exc}"[:400], flush=True)
            return
        registro = {**clave, "pasada": clave.get("pasada", 1), "juez": nombre, "rol": rol,
                    "huella_prompt": huellas[tarea.agente], "puntaje": juez.puntuar(tarea, juicio),
                    "juicio": juicio, "tokens": tokens, "costo_usd": costo_o_nada(nombre, tokens, precios),
                    "creado": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        with candado:
            hechos.append(registro)
            _archivo_juicios(experimento, rol).write_text(
                json.dumps(hechos, ensure_ascii=False, indent=1), encoding="utf-8")
        p = registro["puntaje"]
        costo = registro["costo_usd"]
        print(f"  {etiqueta} -> f1 {p.get('f1', p.get('cumplimiento_cuerpos'))} "
              f"({None if costo is None else round(costo, 4)} USD)", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, paralelo)) as grupo:
        list(grupo.map(uno, pendientes))


def generar(args: argparse.Namespace) -> int:
    documento = _documento_v3()
    if (args.casos or args.repeticiones) and args.experimento in ("oe3-v3", "oe3-aux"):
        raise SystemExit("--casos y --repeticiones son para el humo: la corrida formal usa el diseno registrado.")
    repeticiones = args.repeticiones or int(documento["diseno"]["repeticiones_por_caso"])
    modelos = args.modelos or documento["modelos"]
    configuraciones = matriz(args.experimento, args.agentes, modelos, args.casos or CASOS_OE3, repeticiones)
    costos = _costos_piloto(args.piloto) or {}
    estimado = sum((costos.get(c.agente) or {}).get(c.modelo) or 0 for c in configuraciones)
    print(f"{args.experimento}: {len(configuraciones)} ensayos ({', '.join(modelos)}; entradas {VERSION}); "
          f"~{estimado:.2f} USD con el piloto (los modelos sin piloto no suman).")
    if not args.si:
        print("Ejecucion en seco: anade --si para invocar a los modelos.")
        return 0
    prompts = prompts_del_experimento()
    registro = _registro()
    aceptacion = _instrumento(prompts)
    for agente in args.agentes:
        _correr([c for c in configuraciones if c.agente == agente], prompts, registro,
                aceptacion if agente == "CODE" else None, fase=args.experimento)
    return 0


def juzgar_cmd(args: argparse.Namespace) -> int:
    trabajos = _tareas_del_experimento(args.experimento, args.agentes)
    if args.solo_muestra:
        documento = json.loads((JUICIOS / f"muestra-{args.solo_muestra}.json").read_text(encoding="utf-8"))
        elegidos = {tuple(a["clave"]) for a in documento["artefactos"] if a["experimento"] == args.experimento}
        trabajos = [(c, t) for c, t in trabajos if _clave_juicio(c)[:4] in elegidos]
    print(f"{args.experimento}: {len(trabajos)} artefactos para el juez {args.juez}.")
    if not args.si:
        print("Ejecucion en seco: anade --si para invocar al juez.")
        return 0
    _juzgar_lote(args.experimento, args.juez, trabajos, args.paralelo)
    return 0


def _trabajos_de_calibracion() -> list[tuple[dict[str, Any], Any]]:
    """Cada ancla de CIM y PIM tres veces (estabilidad) y una vez por cada mutacion (sensibilidad)."""
    from benchmarks import juez

    trabajos: list[tuple[dict[str, Any], Any]] = []
    for caso in CASOS_OE3:
        entradas = cargar_referencias(caso, VERSION)
        for agente in ("CIM", "PIM"):
            base = {"agente": agente, "caso": caso, "repeticion": 0, "version_entrada": VERSION}
            for pasada in (1, 2, 3):
                trabajos.append(({**base, "modelo": ANCLA, "pasada": pasada}, juez.tarea_de_la_ancla(agente, entradas)))
            for mutacion in juez.mutaciones_de(agente):
                try:
                    tarea = _tarea_de_registro("", {**base, "modelo": f"mutacion:{mutacion.identificador}"})
                except ValueError:
                    continue
                trabajos.append(({**base, "modelo": f"mutacion:{mutacion.identificador}"}, tarea))
    return trabajos


def calibrar(args: argparse.Namespace) -> int:
    """Sensibilidad (mutaciones) y estabilidad (3 pasadas) del juez sobre las entradas congeladas."""
    import statistics

    from benchmarks import juez

    experimento = f"calibracion-{VERSION}"
    trabajos = _trabajos_de_calibracion()
    print(f"Calibracion {experimento}: {len(trabajos)} juicios (anclas x3 y mutaciones).")
    if not args.si:
        print("Ejecucion en seco: anade --si para invocar al juez.")
        return 0
    _juzgar_lote(experimento, "principal", trabajos, args.paralelo)

    registros = _leer_juicios(experimento, "principal")
    anclas: dict[tuple[str, str], list[float]] = {}
    for r in registros:
        if r["modelo"] == ANCLA and r["puntaje"].get("f1") is not None:
            anclas.setdefault((r["agente"], r["caso"]), []).append(r["puntaje"]["f1"])
    pares = []
    for r in registros:
        if r["modelo"].startswith("mutacion:") and (r["agente"], r["caso"]) in anclas:
            original = statistics.fmean(anclas[(r["agente"], r["caso"])])
            mutado = r["puntaje"].get("f1")
            pares.append({"agente": r["agente"], "caso": r["caso"], "mutacion": r["modelo"].split(":", 1)[1],
                          "f1_original": round(original, 4), "f1_mutado": mutado,
                          "baja": mutado is not None and mutado < original})
    juicios_ancla: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in registros:
        if r["modelo"] == ANCLA:
            juicios_ancla.setdefault((r["agente"], r["caso"]), []).append(r["juicio"])
    for par, r in zip(pares, [r for r in registros if r["modelo"].startswith("mutacion:")
                              and (r["agente"], r["caso"]) in anclas]):
        par["detectado"] = juez.defecto_detectado(par["mutacion"], r["juicio"], juicios_ancla[(r["agente"], r["caso"])])
    desvios = {f"{a}/{c}": round(statistics.pstdev(v), 4) for (a, c), v in anclas.items() if len(v) > 1}
    sensibilidad = round(sum(p["baja"] for p in pares) / len(pares), 4) if pares else None
    deteccion = round(sum(p["detectado"] for p in pares) / len(pares), 4) if pares else None
    informe = {
        "experimento": experimento,
        "version_entradas": VERSION,
        "huellas_prompts_juez": juez.huellas_de_los_prompts(),
        "sensibilidad": {"proporcion_que_baja": sensibilidad, "deteccion_por_elemento": deteccion,
                         "umbral": 0.9, "pares": pares},
        "estabilidad": {"desviacion_maxima": max(desvios.values()) if desvios else None, "umbral": 0.05,
                        "por_artefacto": desvios},
        "costo_usd": round(sum(r.get("costo_usd") or 0 for r in registros), 4),
    }
    destino = _guardar(f"calibracion-juez-{VERSION}", informe)
    print(f"Sensibilidad: F1 baja {sensibilidad}, deteccion por elemento {deteccion} (>= 0,9) | "
          f"desviacion maxima {informe['estabilidad']['desviacion_maxima']} "
          f"(<= 0,05) | {informe['costo_usd']} USD -> {destino.relative_to(RAIZ)}")
    return 0


def _tarea_de_registro(experimento: str, registro: dict[str, Any]) -> Any:
    """La tarea que se juzgo en un registro: ancla, mutacion o ensayo de Atlas."""
    from benchmarks import juez
    from services import ensayos_repository

    entradas = cargar_referencias(registro["caso"], registro.get("version_entrada", VERSION))
    agente, modelo = registro["agente"], registro["modelo"]
    if modelo == ANCLA:
        return juez.tarea_de_la_ancla(agente, entradas)
    if modelo.startswith("mutacion:"):
        mutacion = next(m for m in juez.MUTACIONES if m.identificador == modelo.split(":", 1)[1])
        mutado = mutacion.aplicar(entradas.cim if agente == "CIM" else entradas.pim)
        if agente == "CIM":
            return juez.tarea_cim(mutado, entradas.requisitos_aprobados, entradas.requisitos)
        return juez.tarea_pim(mutado, entradas.cim)
    clave = (registro["agente"], registro["modelo"], registro["caso"], registro["repeticion"])
    ensayo = next(e for e in ensayos_repository.listar(experimento, sin_artefacto=False)
                  if (e["agente"], e["modelo"], e["caso"], e["repeticion"]) == clave)
    return juez.tarea_del_ensayo(agente, ensayo["artefacto"], entradas)


def muestra(args: argparse.Namespace) -> int:
    """Muestra estratificada de artefactos para que el autor etiquete a ciegas (HTML sin el modelo)."""
    import random

    from benchmarks.juez_muestra import pagina

    azar = random.Random(args.semilla)
    estratos: dict[tuple[str, str], list[tuple[str, dict[str, Any]]]] = {}
    for experimento in args.experimentos:
        for r in _leer_juicios(experimento, "principal"):
            if r.get("pasada", 1) == 1 and r["agente"] in args.agentes:
                estratos.setdefault((r["agente"], r["modelo"].split(":")[0]), []).append((experimento, r))
    # Estratificada de verdad: un artefacto al azar por cada (agente, modelo), ancla incluida, y
    # dentro de cada uno una submuestra al azar de sus elementos, mitad cobertura y mitad
    # fidelidad, hasta reunir al menos `--elementos`. Antes se tomaban artefactos completos en
    # orden alfabetico y la cuota se llenaba con CIM antes de llegar a PIM.
    # Una muestra posterior no repite artefactos que el autor ya etiqueto.
    vistos = {tuple(a["clave"]) for previa in getattr(args, "excluir", None) or []
              for a in json.loads((JUICIOS / f"muestra-{previa}.json").read_text(encoding="utf-8"))["artefactos"]}
    estratos = {clave: [(e, r) for e, r in lista if tuple(_clave_juicio(r)[:4]) not in vistos]
                for clave, lista in estratos.items()}
    estratos = {clave: lista for clave, lista in estratos.items() if lista}
    claves = sorted(estratos)
    por_estrato = max(1, getattr(args, "por_estrato", 1))
    por_artefacto = -(-args.elementos // max(1, len(claves) * por_estrato))  # techo
    # En CODE un artefacto trae pocos cuerpos (2 a 8): con uno por modelo la muestra queda chica.
    elegidos = [(clave, r) for clave in claves
                for r in azar.sample(estratos[clave], min(por_estrato, len(estratos[clave])))]
    azar.shuffle(elegidos)
    artefactos, elementos = [], 0
    for n, (_, (experimento, r)) in enumerate(elegidos, start=1):
        tarea = _tarea_de_registro(experimento, r)
        aprobados, candidatos = list(tarea.aprobados), list(tarea.candidatos)
        if tarea.agente == "CODE":
            aprobados = sorted(azar.sample(aprobados, min(por_artefacto, len(aprobados))))
            candidatos = []
        else:
            mitad = por_artefacto // 2
            de_candidatos = min(len(candidatos), mitad)
            de_aprobados = min(len(aprobados), por_artefacto - de_candidatos)
            de_candidatos = min(len(candidatos), por_artefacto - de_aprobados)
            aprobados = sorted(azar.sample(aprobados, de_aprobados))
            candidatos = sorted(azar.sample(candidatos, de_candidatos))
        elementos += len(aprobados) + len(candidatos)
        artefactos.append({"id": f"A{n:02d}", "experimento": experimento, "clave": list(_clave_juicio(r)[:4]),
                           "agente": tarea.agente, "aprobados": aprobados, "candidatos": candidatos,
                           "entrada": tarea.entrada, "candidato": tarea.candidato})
    # La muestra de CODE va aparte: su acuerdo se informa y no entra en la contingencia de CIM/PIM.
    nombre = getattr(args, "nombre", None) or (
        "-".join(args.experimentos) + ("" if set(args.agentes) == {"CIM", "PIM"} else "-" + "-".join(args.agentes)))
    if getattr(args, "nombre", None) and (JUICIOS / f"muestra-{nombre}.json").exists():
        raise SystemExit(f"La muestra {nombre} ya existe: no se sobrescribe.")
    JUICIOS.mkdir(parents=True, exist_ok=True)
    (JUICIOS / f"muestra-{nombre}.json").write_text(json.dumps(
        {"nombre": nombre, "experimentos": args.experimentos, "semilla": args.semilla,
         "agentes": args.agentes, "elementos": elementos,
         "artefactos": [{k: a[k] for k in ("id", "experimento", "clave", "aprobados", "candidatos")} for a in artefactos]},
        ensure_ascii=False, indent=1), encoding="utf-8")
    html = JUICIOS / f"muestra-{nombre}.html"
    contenido = pagina(nombre, artefactos, con_rubrica=True) if getattr(args, "con_rubrica", False) else pagina(nombre, artefactos)
    html.write_text(contenido, encoding="utf-8")
    print(f"{len(artefactos)} artefactos, ~{elementos} elementos -> {html}")
    return 0


def acuerdo(args: argparse.Namespace) -> int:
    """Kappa ponderada autor-juez y entre jueces sobre los mismos elementos."""
    from benchmarks import juez

    etiquetas = json.loads(Path(args.etiquetas).read_text(encoding="utf-8"))
    documento = json.loads((JUICIOS / f"muestra-{etiquetas['muestra']}.json").read_text(encoding="utf-8"))
    por_id = {a["id"]: a for a in documento["artefactos"]}

    def veredictos(experimento: str, rol: str, clave: list) -> dict[str, str]:
        r = next((r for r in _leer_juicios(experimento, rol)
                  if list(_clave_juicio(r)[:4]) == clave and r.get("pasada", 1) == 1), None)
        if r is None:
            return {}
        j = r["juicio"]
        return {v["identificador"]: juez._estado(v)
                for v in j.get("cobertura", []) + j.get("fidelidad", []) + j.get("cuerpos", [])}

    pares: dict[str, list[tuple[str, str]]] = {
        "autor_vs_principal": [], "autor_vs_secundario": [], "principal_vs_secundario": []}
    f1: dict[str, list[float]] = {"principal": [], "secundario": []}
    for artefacto_id, humanas in etiquetas["etiquetas"].items():
        a = por_id[artefacto_id]
        principal = veredictos(a["experimento"], "principal", a["clave"])
        secundario = veredictos(a["experimento"], "secundario", a["clave"])
        for elemento, humana in humanas.items():
            if elemento in principal:
                pares["autor_vs_principal"].append((humana, principal[elemento]))
            if elemento in secundario:
                pares["autor_vs_secundario"].append((humana, secundario[elemento]))
        for elemento, v in principal.items():
            if elemento in secundario:
                pares["principal_vs_secundario"].append((v, secundario[elemento]))
        puntajes = {rol: next((r["puntaje"].get("f1") for r in _leer_juicios(a["experimento"], rol)
                               if list(_clave_juicio(r)[:4]) == a["clave"] and r.get("pasada", 1) == 1), None)
                    for rol in f1}
        if None not in puntajes.values():
            for rol, valor in puntajes.items():
                f1[rol].append(valor)
    resultado: dict[str, Any] = {
        nombre: {"kappa_ponderada": juez.kappa_ponderada(p), "n": len(p),
                 "acuerdo_exacto": round(sum(a == b for a, b in p) / len(p), 4) if p else None}
        for nombre, p in pares.items()
    }
    resultado["spearman_f1_principal_vs_secundario"] = juez.spearman(f1["principal"], f1["secundario"])
    resultado["umbral_kappa_autor"] = 0.6
    destino = _guardar(f"acuerdo-juez-{etiquetas['muestra']}", resultado)
    print(json.dumps(resultado, ensure_ascii=False, indent=1))
    print(f"-> {destino.relative_to(RAIZ)}")
    return 0


def seleccionar(args: argparse.Namespace) -> int:
    """Celdas v3 (metricas v2 + juez) y la regla registrada, sin llamadas."""
    try:
        regla, documento = oe3.cargar_regla_v2(oe3.UMBRALES_V3, exigir_registrados=not args.borrador)
    except oe3.UmbralesNoRegistrados as exc:
        raise SystemExit(f"{exc} (usa --borrador para verla sin registrar)") from exc
    acuerdo_medido = json.loads(Path(args.acuerdo).read_text(encoding="utf-8")) if args.acuerdo else None
    regla, juez_en_regla = oe3.regla_segun_acuerdo(
        regla, acuerdo_medido, documento["diseno"]["calibracion"]["contingencia_acuerdo"])
    print(f"Juez en la regla: {'si' if juez_en_regla['juez_en_la_regla'] else 'NO'} ({juez_en_regla['motivo']})")
    juicios =[r for r in _leer_juicios(args.experimento, "principal") if r.get("pasada", 1) == 1]
    anclas = {(r["agente"], r["caso"]): r["puntaje"].get("f1") for r in juicios if r["modelo"] == ANCLA}
    costos = _costos_piloto(args.piloto)
    precios = tabla_de_precios()
    mezcla = float(documento.get("mezcla_entrada", 0.8))
    resultado: dict[str, Any] = {}
    celdas: dict[str, dict[str, Any]] = {}
    for agente in args.agentes:
        celdas[agente] = {}
        # Los umbrales solo cuentan los ensayos que los alcanzan en el informe de dispersion.
        umbrales = {c: m["umbral"] for c, m in documento["agentes"][agente]["metricas"].items()}
        for modelo in documento["modelos"]:
            fila = _celda(args.experimento, agente, modelo, umbrales,
                          oe3.anclas_de_aceptacion(documento) if agente == "CODE" else None)
            if not fila:
                continue
            oe3.agregar_juez(fila, [r for r in juicios if r["agente"] == agente and r["modelo"] == modelo],
                             {c: f for (a, c), f in anclas.items() if a == agente and f is not None}, umbrales)
            celdas[agente][modelo] = fila
        orden = oe3.orden_de_la_escalera(agente, list(celdas[agente]), costos, lambda m: precio(m, precios), mezcla)
        resultado[agente] = oe3.escalar_v2(agente, orden, lambda m, a=agente: celdas[a][m], regla)
        print(f"{agente}: {' -> '.join(orden)} | elegido {resultado[agente]['elegido']} "
              f"(conforme: {resultado[agente]['conforme']})")
        for paso in resultado[agente]["ruta"]:
            print(f"   {paso['modelo']:<18} {paso['motivo']}")
        principal = next((c for c, m in documento["agentes"][agente]["metricas"].items() if m.get("principal")), None)
        for modelo, fila in celdas[agente].items():
            d = (fila.get("dispersion") or {}).get(principal)
            if d:
                cumplen = d.get("ensayos_que_cumplen") or ["-", "-"]
                print(f"   {modelo:<18} {principal} por caso: min {d['minimo']} (peor {d['peor_caso']}), "
                      f"mediana {d['mediana']}, max {d['maximo']}, IC95 {d['ic95_casos']}, "
                      f"ensayos >= umbral {cumplen[0]}/{cumplen[1]}")
    destino = _guardar(f"{args.experimento}{'-borrador' if args.borrador else ''}", {
        "experimento": args.experimento,
        "version_entradas": VERSION,
        "umbrales": documento,
        "anclas": {f"{a}/{c}": f for (a, c), f in anclas.items()},
        "celdas": celdas,
        "agentes": resultado,
        "juez_en_la_regla": juez_en_regla,
        "costo_juez_usd": round(sum(r.get("costo_usd") or 0 for r in juicios), 4),
    })
    print(f"Informe:{destino.relative_to(RAIZ)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="OE3: seleccion jerarquica de modelos por agente (umbrales v2).")
    sub = parser.add_subparsers(dest="comando", required=True)
    for nombre, funcion in (("piloto", piloto), ("escalar", escalar), ("informe", informe)):
        p = sub.add_parser(nombre)
        p.add_argument("--experimento", default="oe3-v2")
        p.add_argument("--agentes", nargs="+", default=["CIM", "PIM", "CODE"], choices=["CIM", "PIM", "CODE"])
        p.add_argument("--si", action="store_true", help="Ejecuta de verdad (consume tokens).")
        p.add_argument("--modelos", nargs="+", default=None, help="Solo el piloto: un subconjunto de la escalera.")
        p.add_argument("--caso", default=None, help="Solo el piloto: el caso (por defecto, el del documento).")
        p.add_argument("--sin-reducir", dest="reducir_caros", action="store_false",
                       help="Corre tambien los modelos caros con todas las repeticiones (por defecto se reducen).")
        p.set_defaults(funcion=funcion)

    # ADR-060: REQUISITOS, ARQ y PATRONES se comparan en el experimento oe3-aux.
    agentes = {"nargs": "+", "default": ["CIM", "PIM", "CODE"],
               "choices": ["REQUISITOS", "CIM", "PIM", "ARQ", "PATRONES", "CODE"]}
    p = sub.add_parser("generar", help="v3: los candidatos de umbrales_v3 completos, sin regla.")
    p.add_argument("--experimento", default="oe3-v3")
    p.add_argument("--agentes", **agentes)
    p.add_argument("--modelos", nargs="+", default=None)
    p.add_argument("--piloto", default="oe3-v2", help="Experimento cuyo piloto estima el costo.")
    # Solo para el humo (otro --experimento): la corrida formal usa el diseno registrado.
    p.add_argument("--casos", nargs="+", default=None, choices=CASOS_OE3)
    p.add_argument("--repeticiones", type=int, default=None)
    p.add_argument("--si", action="store_true")
    p.set_defaults(funcion=generar)

    p = sub.add_parser("juzgar", help="v3: el juez sobre las anclas y los ensayos validos.")
    p.add_argument("--experimento", default="oe3-v3")
    p.add_argument("--agentes", **agentes)
    p.add_argument("--juez", default="principal", choices=["principal", "secundario"])
    p.add_argument("--solo-muestra", default=None, help="Nombre de una muestra: solo sus artefactos.")
    p.add_argument("--paralelo", type=int, default=4)
    p.add_argument("--si", action="store_true")
    p.set_defaults(funcion=juzgar_cmd)

    p = sub.add_parser("calibrar", help="v3: sensibilidad y estabilidad del juez.")
    p.add_argument("--paralelo", type=int, default=4)
    p.add_argument("--si", action="store_true")
    p.set_defaults(funcion=calibrar)

    p = sub.add_parser("muestra", help="v3: HTML para etiquetar a ciegas.")
    p.add_argument("--experimentos", nargs="+", default=["oe3-v3"])
    p.add_argument("--agentes", nargs="+", default=["CIM", "PIM"], choices=["CIM", "PIM", "CODE"])
    p.add_argument("--elementos", type=int, default=170, help="Con margen sobre los 150 pares que exige la contingencia (abstenciones, elementos sin etiquetar).")
    p.add_argument("--semilla", type=int, default=56)
    p.add_argument("--por-estrato", type=int, default=1, help="Artefactos por (agente, modelo); 2 en CODE.")
    p.add_argument("--nombre", default=None, help="Nombre de una muestra posterior; nunca sobrescribe una existente.")
    p.add_argument("--excluir", nargs="+", default=None, help="Muestras cuyos artefactos no se repiten.")
    p.add_argument("--con-rubrica", action="store_true", help="Muestra al autor las definiciones que recibe el juez.")
    p.set_defaults(funcion=muestra)

    p = sub.add_parser("acuerdo", help="v3: kappa autor-juez y entre jueces.")
    p.add_argument("--etiquetas", required=True)
    p.set_defaults(funcion=acuerdo)

    p = sub.add_parser("seleccionar", help="v3: celdas y regla registrada, sin llamadas.")
    p.add_argument("--experimento", default="oe3-v3")
    p.add_argument("--agentes", **agentes)
    p.add_argument("--piloto", default="oe3-v2")
    p.add_argument("--borrador", action="store_true", help="Aplica los umbrales aunque sigan propuestos.")
    p.add_argument("--acuerdo", default=None,
                   help="JSON de `acuerdo` (resultados/acuerdo-juez-<muestra>.json). Sin el, o con kappa "
                        "autor-juez < 0,6 o < 150 elementos, el juez sale de la regla (contingencia v3).")
    p.set_defaults(funcion=seleccionar)
    args = parser.parse_args()
    from config.logging_config import setup_logging

    setup_logging()
    return args.funcion(args)


if __name__ == "__main__":
    raise SystemExit(main())
