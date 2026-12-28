"""Despliegue de demostracion de un sistema generado (ADR-021).

La Macro-QA levanta el sistema, lo evalua y lo destruye. Para mostrarlo al dueno del negocio hace
falta dejarlo corriendo: este modulo lo levanta, lo apaga y lo elimina, una demostracion por
ejecucion.

Desde la reunion 03 (24-oct) la aplicacion arranca vacia, como la usaria el negocio: sin datos de
ejemplo ni usuarios de prueba, y la primera visita crea al administrador. Los datos de ejemplo y
un usuario por rol solo se cargan si se pide una demostracion.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from config.logging_config import get_logger
from services.docker_service import PUERTO_WEB, EntornoCompose, Ejecutor
from services.m2t_filtros import nombre_proyecto_compose
from services.m2t_service import escribir_en_disco, render_docker

logger = get_logger(__name__)

ETIQUETA_DEMO = "mda.demo"
FILAS_DE_EJEMPLO = 3
SERVICIOS = {"db", "app", "web"}
APAGADA = "Apagada: sus contenedores y sus datos se conservan."

_CHECK_IN = re.compile(r"\b(\w+)\s+IN\s*\(([^)]*)\)", re.IGNORECASE)
# Longitud que fija el negocio (pim_a_psm._check_de_longitud): `char_length(tax_id) = 13`.
_CHECK_LONGITUD = re.compile(r"char_length\((\w+)\)\s*(?:=|>=)\s*(\d+)", re.IGNORECASE)


# --------------------------------------------------------------------------
# Datos de ejemplo
# --------------------------------------------------------------------------


def _valores_admitidos(tabla: dict[str, Any]) -> dict[str, list[str]]:
    """Columna -> valores de un CHECK `columna IN ('a', 'b')`."""
    admitidos: dict[str, list[str]] = {}
    for restriccion in tabla.get("restricciones", []):
        if restriccion.get("tipo") != "verificacion":
            continue
        for columna, lista in _CHECK_IN.findall(restriccion.get("expresion", "")):
            valores = [v.strip().strip("'\"") for v in lista.split(",") if v.strip()]
            if valores:
                admitidos[columna] = valores
    return admitidos


def _longitudes_minimas(tabla: dict[str, Any]) -> dict[str, int]:
    """Columna -> caracteres minimos de un CHECK `char_length(columna) >= n` (o `= n`)."""
    minimas: dict[str, int] = {}
    for restriccion in tabla.get("restricciones", []):
        for columna, minima in _CHECK_LONGITUD.findall(str(restriccion.get("expresion", ""))):
            minimas[columna] = int(minima)
    return minimas


def _literal(
    columna: dict[str, Any], indice: int, admitidos: dict[str, list[str]], minima: int | None = None
) -> str | None:
    """Valor SQL de ejemplo para una columna, o None si la base debe generarlo."""
    tipo = columna["tipo_sql"]
    nombre = columna["nombre"]
    if columna.get("clave_primaria") and (tipo == "SERIAL" or columna.get("valor_por_defecto")):
        return None
    if nombre in admitidos:
        valor = admitidos[nombre][indice % len(admitidos[nombre])]
        return "'" + valor.replace("'", "''") + "'"
    if tipo in ("INTEGER", "BIGINT", "SERIAL"):
        return str(indice + 1)
    if tipo == "NUMERIC":
        return f"{10 + indice}.50"
    if tipo == "BOOLEAN":
        return "false"
    if tipo == "DATE":
        return f"'{date.today().isoformat()}'"
    if tipo == "TIMESTAMP":
        return f"'{datetime.now().replace(microsecond=0).isoformat()}'"
    if tipo == "UUID":
        return "gen_random_uuid()"
    if tipo == "JSONB":
        return "'{}'"
    texto = f"{nombre} {indice + 1}"
    if minima:
        texto = texto.ljust(minima, "0")
    if columna.get("longitud"):
        texto = texto[-int(columna["longitud"]):]
    return "'" + texto.replace("'", "''") + "'"


def _orden_topologico(tablas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Las tablas referenciadas antes que las que las referencian."""
    por_nombre = {t["nombre"]: t for t in tablas}
    visitadas: set[str] = set()
    orden: list[dict[str, Any]] = []

    def visitar(nombre: str, camino: frozenset[str]) -> None:
        if nombre in visitadas or nombre in camino or nombre not in por_nombre:
            return
        for fk in por_nombre[nombre].get("claves_foraneas", []):
            visitar(fk["tabla_referenciada"], camino | {nombre})
        visitadas.add(nombre)
        orden.append(por_nombre[nombre])

    for tabla in tablas:
        visitar(tabla["nombre"], frozenset())
    return orden


_ANOTACIONES = {
    "INTEGER": "int", "BIGINT": "int", "NUMERIC": "Decimal", "BOOLEAN": "bool", "DATE": "date", "TIMESTAMP": "datetime",
}


def _cumplir_invariantes(
    tabla: dict[str, Any], columnas: list[str], valores: list[str], invariantes: list[str]
) -> list[str]:
    """Ajusta los literales de una fila de ejemplo para que cumplan las invariantes simples (M5b5)."""
    from services.ocl.satisfacer import satisfacer

    tipos = {c["nombre"]: c["tipo_sql"] for c in tabla["columnas"]}
    anotaciones = {c: _ANOTACIONES.get(tipos.get(c, ""), "str") for c in columnas}
    crudos: dict[str, Any] = {}
    for columna, valor in zip(columnas, valores):
        if valor.startswith("(SELECT") or valor in ("gen_random_uuid()", "'{}'"):
            continue
        crudos[columna] = valor[1:-1].replace("''", "'") if valor.startswith("'") else valor
    resultado = satisfacer(crudos, invariantes, anotaciones)
    ajustados = list(valores)
    for campo in resultado.ajustados:
        if campo not in columnas:
            continue
        nuevo = resultado.valores[campo]
        if isinstance(nuevo, bool):
            literal = "true" if nuevo else "false"
        elif isinstance(nuevo, (int, float)) or anotaciones.get(campo) in ("int", "Decimal"):
            literal = str(nuevo)
        else:
            literal = "'" + str(nuevo).replace("'", "''") + "'"
        ajustados[columnas.index(campo)] = literal
    return ajustados


def sql_de_ejemplo(
    psm: dict[str, Any], filas: int = FILAS_DE_EJEMPLO, invariantes: dict[str, list[str]] | None = None
) -> str:
    """INSERT de ejemplo para cada tabla del PSM, una sentencia por fila, ajustado a las invariantes simples."""
    sentencias = ["-- Datos de ejemplo de la demostracion (Agentic MDA). No son datos reales."]
    for tabla in _orden_topologico(psm.get("tablas", [])):
        admitidos = _valores_admitidos(tabla)
        minimas = _longitudes_minimas(tabla)
        foraneas = {fk["columna"]: fk for fk in tabla.get("claves_foraneas", [])}
        propias = (invariantes or {}).get(tabla.get("origen_pim", ""), [])
        for indice in range(filas):
            columnas: list[str] = []
            valores: list[str] = []
            for columna in tabla["columnas"]:
                fk = foraneas.get(columna["nombre"])
                if fk is not None:
                    if fk["tabla_referenciada"] == tabla["nombre"]:
                        continue  # autorreferencia: se deja nula
                    valor = (
                        f"(SELECT {fk['columna_referenciada']} FROM {fk['tabla_referenciada']} "
                        f"ORDER BY 1 LIMIT 1 OFFSET {indice})"
                    )
                else:
                    valor = _literal(columna, indice, admitidos, minimas.get(columna["nombre"]))
                if valor is not None:
                    columnas.append(columna["nombre"])
                    valores.append(valor)
            if propias and columnas:
                valores = _cumplir_invariantes(tabla, columnas, valores, propias)
            if columnas:
                sentencias.append(
                    f"INSERT INTO {tabla['nombre']} ({', '.join(columnas)}) "
                    f"VALUES ({', '.join(valores)});"
                )
    return "\n".join(sentencias) + "\n"


# --------------------------------------------------------------------------
# Ciclo de vida
# --------------------------------------------------------------------------


# detenida: no existe en Docker. apagada: sus contenedores existen, parados.
ESTADOS = ("detenida", "apagada", "levantando", "lista", "apagando", "eliminando", "error")
OCUPADOS = ("levantando", "apagando", "eliminando")


@dataclass
class EstadoDespliegue:
    estado: str = "detenida"  # uno de ESTADOS
    url: str | None = None
    detalle: str = ""
    etapas: list[str] = field(default_factory=list)


def proyecto_demo(run_id: str) -> str:
    return f"{nombre_proyecto_compose(run_id)}-demo"


class GestorDespliegues:
    """Levanta, apaga y elimina las demostraciones, una por ejecucion, en hilos aparte."""

    def __init__(
        self, directorio_base: str | Path | None = None, ejecutor: Ejecutor | None = None
    ) -> None:
        self._directorio_base = directorio_base
        self._ejecutor = ejecutor
        self._estados: dict[str, EstadoDespliegue] = {}
        self._lock = threading.Lock()

    def _entorno(self, directorio: Path, run_id: str) -> EntornoCompose:
        extra = {"ejecutor": self._ejecutor} if self._ejecutor is not None else {}
        return EntornoCompose(directorio, proyecto_demo(run_id), **extra)

    def estado(self, run_id: str) -> EstadoDespliegue:
        with self._lock:
            actual = self._estados.get(run_id)
        if actual is not None:
            return actual
        # Sin registro en memoria (la API se reinicio): la demostracion puede seguir
        # en Docker, corriendo o apagada.
        reconocido = self._reconocer(run_id)
        if reconocido is None:
            return EstadoDespliegue()
        with self._lock:
            return self._estados.setdefault(run_id, reconocido)

    def _reconocer(self, run_id: str) -> EstadoDespliegue | None:
        """La demostracion que ya existe en Docker, corriendo o apagada; o None."""
        directorio = self._directorio(run_id)
        if not (directorio / "docker-compose.yml").exists():
            return None
        entorno = self._entorno(directorio, run_id)
        if SERVICIOS <= entorno.servicios_en_marcha():
            url = entorno.url_de("web", PUERTO_WEB)
            if url is not None:
                logger.info("Demostracion de %s reconocida en marcha en %s", run_id, url)
                return EstadoDespliegue(estado="lista", url=url, detalle="La aplicación ya estaba en marcha.")
        if entorno.servicios_creados():
            return EstadoDespliegue(estado="apagada", detalle=APAGADA)
        return None

    def _fijar(self, run_id: str, **cambios: Any) -> None:
        with self._lock:
            actual = self._estados.setdefault(run_id, EstadoDespliegue())
            for clave, valor in cambios.items():
                setattr(actual, clave, valor)

    def levantar(
        self, run_id: str, psm: dict[str, Any], code: dict[str, Any], demostracion: bool = False
    ) -> bool:
        """Inicia el despliegue en segundo plano. False si ya estaba en curso o lista.

        Sin `demostracion`, la base arranca vacia y sin cuentas.
        """
        with self._lock:
            actual = self._estados.get(run_id)
            if actual and actual.estado in ("lista", *OCUPADOS):
                return False
            self._estados[run_id] = EstadoDespliegue(estado="levantando", detalle="Preparando el proyecto…")
        threading.Thread(
            target=self._levantar, args=(run_id, psm, code, demostracion), name=f"demo-{run_id}", daemon=True
        ).start()
        return True

    def _levantar(self, run_id: str, psm: dict[str, Any], code: dict[str, Any], demostracion: bool = False) -> None:
        try:
            archivos = code.get("archivos", [])
            docker = render_docker(
                psm.get("pila", "fastapi_postgresql"), run_id, ETIQUETA_DEMO, usuarios_de_prueba=demostracion
            )
            destino = escribir_en_disco(
                archivos + [{"ruta": r, "contenido": c} for r, c in docker.items()],
                run_id,
                self._directorio_base,
            )
            entorno = self._entorno(destino, run_id)

            # Ya en marcha (otro proceso de la API la levanto): basta con su URL.
            if SERVICIOS <= entorno.servicios_en_marcha():
                url = entorno.url_de("web", PUERTO_WEB)
                if url is not None:
                    self._fijar(run_id, estado="lista", url=url, detalle="La aplicación ya estaba en marcha.")
                    return

            ddl = next((a["contenido"] for a in archivos if a["ruta"] == "sql/schema.sql"), "")
            pasos = (
                ("Construyendo las imágenes…", entorno.construir),
                ("Levantando PostgreSQL…", entorno.levantar_base),
                ("Levantando el servicio…", entorno.levantar_servicio),
            )
            for mensaje, paso in pasos:
                self._ejecutar_paso(run_id, mensaje, paso)

            # El volumen sobrevive a los reinicios: si la base ya tiene su esquema, se
            # enciende tal cual, con los datos que tenga.
            if entorno.esquema_creado():
                self._fijar(run_id, detalle="La base ya existía: se conservan sus datos.")
            else:
                self._ejecutar_paso(run_id, "Creando las tablas…", lambda: entorno.aplicar_ddl(ddl))
                if demostracion:
                    self._fijar(run_id, detalle="Cargando datos de ejemplo…")
                    entorno._compose(  # noqa: SLF001 - misma via que aplicar_ddl, sin detenerse en errores
                        "exec", "-T", "db", "psql", "-U", "postgres", "-d", "app", "-q",
                        tiempo_maximo=60, entrada=sql_de_ejemplo(psm),
                    )

            self._fijar(run_id, detalle="Levantando el frontend…")
            web = entorno.levantar_web()
            if not web.exito:
                raise RuntimeError(f"El frontend no arrancó: {web.detalle[-800:]}")
            url = entorno.url_de("web", PUERTO_WEB)
            if url is None:
                raise RuntimeError("No se pudo resolver el puerto del frontend.")
            self._fijar(run_id, estado="lista", url=url, detalle="La aplicación está lista.")
            logger.info("Demostracion de %s lista en %s", run_id, url)
        except Exception as exc:  # noqa: BLE001
            logger.warning("No se pudo levantar la demostracion de %s: %s", run_id, exc)
            self._fijar(run_id, estado="error", url=None, detalle=str(exc))

    def _ejecutar_paso(self, run_id: str, mensaje: str, paso: Any) -> None:
        self._fijar(run_id, detalle=mensaje)
        etapa = paso()
        self._fijar(run_id, etapas=[*self.estado(run_id).etapas, etapa.nombre.value])
        if not etapa.exito:
            raise RuntimeError(f"{mensaje} falló: {etapa.detalle[-800:]}")

    def apagar(self, run_id: str) -> bool:
        """Para los contenedores en segundo plano. False si no hay nada encendido."""
        if not self._iniciar(run_id, "apagando", "Apagando la aplicación…", desde=("lista", "error")):
            return False
        threading.Thread(target=self._apagar, args=(run_id,), name=f"demo-apagar-{run_id}", daemon=True).start()
        return True

    def _apagar(self, run_id: str) -> None:
        entorno = self._entorno(self._directorio(run_id), run_id)
        etapa = entorno.apagar()
        if etapa.exito:
            # Un primer arranque fallido puede no haber creado nada que apagar.
            existe = bool(entorno.servicios_creados())
            self._fijar(
                run_id,
                estado="apagada" if existe else "detenida",
                url=None,
                detalle=APAGADA if existe else "",
                etapas=[],
            )
        else:
            self._fijar(run_id, estado="error", url=None, detalle=f"No se pudo apagar: {etapa.detalle[-800:]}")

    def eliminar(self, run_id: str) -> bool:
        """Borra contenedores, volumen (los datos) e imagenes, en segundo plano."""
        if not self._iniciar(
            run_id, "eliminando", "Eliminando la aplicación…", desde=("lista", "apagada", "error")
        ):
            return False
        threading.Thread(target=self._eliminar, args=(run_id,), name=f"demo-baja-{run_id}", daemon=True).start()
        return True

    def _eliminar(self, run_id: str) -> None:
        etapa = self._entorno(self._directorio(run_id), run_id).limpiar()
        if etapa.exito:
            self._fijar(run_id, estado="detenida", url=None, detalle="", etapas=[])
        else:
            self._fijar(run_id, estado="error", url=None, detalle=f"No se pudo eliminar: {etapa.detalle[-800:]}")

    def _iniciar(self, run_id: str, estado: str, detalle: str, desde: tuple[str, ...]) -> bool:
        """Pasa a un estado de trabajo si el actual lo admite."""
        actual = self.estado(run_id).estado
        with self._lock:
            if actual not in desde:
                return False
            self._estados[run_id] = EstadoDespliegue(estado=estado, detalle=detalle)
        return True

    def _directorio(self, run_id: str) -> Path:
        base = self._directorio_base
        if base is None:
            from config.settings import get_settings

            base = get_settings().generated_output_dir
        return Path(base).resolve() / run_id


# Un gestor por proceso: las demostraciones viven lo que vive el servidor.
gestor = GestorDespliegues()
