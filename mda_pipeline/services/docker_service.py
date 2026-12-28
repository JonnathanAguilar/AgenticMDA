"""Control del entorno de ejecucion: construir, levantar, sondear y limpiar.

Es la infraestructura de la Macro-QA y no juzga la calidad: cada operacion devuelve una `Etapa`
cronometrada con su resultado.
"""

from __future__ import annotations

import logging
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from schemas.layers.docker import LONGITUD_MAXIMA_EXTRACTO, Etapa, NombreEtapa

logger = logging.getLogger(__name__)

ETIQUETA = "mda.run_id"
PUERTO_SERVICIO = 8000
PUERTO_WEB = 80
TIEMPO_LIMPIEZA_S = 120
TIEMPO_COMANDO_BREVE_S = 30


@dataclass(frozen=True)
class ResultadoComando:
    """Salida de un comando externo."""

    codigo: int
    salida: str = ""
    error: str = ""

    @property
    def exito(self) -> bool:
        return self.codigo == 0

    @property
    def texto(self) -> str:
        return "\n".join(parte for parte in (self.salida, self.error) if parte)


# Recibe cada linea de salida en cuanto el comando la produce.
AlLinea = Callable[[str], None]

# (argumentos, directorio de trabajo, tiempo maximo, entrada estandar, al_linea)
# -> resultado. Debe lanzar `subprocess.TimeoutExpired` al agotar el tiempo, como
# `subprocess.run`. `al_linea` es opcional y solo se pasa cuando hay un oyente.
Ejecutor = Callable[..., ResultadoComando]


def ejecutar_comando(
    argumentos: list[str],
    directorio: Path | None,
    tiempo_maximo: float,
    entrada: str | None = None,
    al_linea: AlLinea | None = None,
) -> ResultadoComando:
    """Ejecuta un comando y lee su salida linea a linea mientras corre, para mostrar el avance en vivo."""
    proceso = subprocess.Popen(  # noqa: S603 - argumentos construidos aqui, sin shell
        argumentos,
        cwd=str(directorio) if directorio else None,
        stdin=subprocess.PIPE if entrada is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    salida: list[str] = []
    error: list[str] = []

    def leer(flujo, destino: list[str]) -> None:
        for linea in flujo:
            linea = linea.rstrip("\r\n")
            destino.append(linea)
            if al_linea is not None:
                try:
                    al_linea(linea)
                except Exception as exc:  # noqa: BLE001
                    # Un oyente defectuoso no debe interrumpir el comando.
                    logger.debug("El oyente de la salida fallo: %s", exc)

    lectores = [
        threading.Thread(target=leer, args=(proceso.stdout, salida), daemon=True),
        threading.Thread(target=leer, args=(proceso.stderr, error), daemon=True),
    ]
    for lector in lectores:
        lector.start()

    if entrada is not None and proceso.stdin is not None:
        try:
            proceso.stdin.write(entrada)
            proceso.stdin.close()
        except OSError:
            # El proceso termino antes de leer toda la entrada; su codigo de salida
            # y su error explican por que.
            pass

    try:
        codigo = proceso.wait(timeout=tiempo_maximo)
    except subprocess.TimeoutExpired:
        proceso.kill()
        proceso.wait()
        for lector in lectores:
            lector.join(timeout=5)
        raise
    for lector in lectores:
        lector.join(timeout=5)
    return ResultadoComando(codigo, "\n".join(salida), "\n".join(error))


def recortar(texto: str, limite: int = LONGITUD_MAXIMA_EXTRACTO) -> str:
    """Conserva el FINAL de un log: es donde un fallo deja su diagnostico."""
    texto = texto.strip()
    if len(texto) <= limite:
        return texto
    marca = "[...]\n"
    return marca + texto[-(limite - len(marca)) :]


# --------------------------------------------------------------------------
# Disponibilidad
# --------------------------------------------------------------------------


def docker_disponible(ejecutor: Ejecutor | None = None) -> tuple[bool, str]:
    """Comprueba que el daemon de Docker responde. Devuelve (disponible, diagnostico)."""
    if ejecutor is None:
        try:
            import docker

            cliente = docker.from_env(timeout=5)
            try:
                cliente.ping()
                return True, "el daemon responde (SDK)"
            finally:
                cliente.close()
        except Exception as exc:  # noqa: BLE001
            logger.debug("El SDK de Docker no pudo conectarse: %s", exc)

    ejecutor = ejecutor or ejecutar_comando
    try:
        resultado = ejecutor(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            None,
            TIEMPO_COMANDO_BREVE_S,
            None,
        )
    except FileNotFoundError:
        return False, "la CLI de Docker no esta instalada"
    except subprocess.TimeoutExpired:
        return False, "el daemon de Docker no respondio a tiempo"
    if resultado.exito:
        return True, f"el daemon responde (version {resultado.salida.strip()})"
    return False, recortar(resultado.texto) or "el daemon de Docker no responde"


# --------------------------------------------------------------------------
# Ciclo de vida de un proyecto de Compose
# --------------------------------------------------------------------------


@dataclass
class EntornoCompose:
    """Un proyecto de Compose del servicio generado, operado etapa a etapa.

    Cada metodo publico ejecuta una etapa y devuelve su `Etapa`; ninguno lanza por un fallo del
    servicio o por agotar el tiempo.
    """

    directorio: Path
    proyecto: str
    ejecutor: Ejecutor = ejecutar_comando
    tiempo_construccion_s: float = 600
    tiempo_arranque_s: float = 120
    # Oyente de la salida en vivo de cada etapa: (etapa, linea). Lo usa la capa
    # DOCKER para transmitir los logs mientras la imagen se construye.
    al_linea: Callable[[NombreEtapa, str], None] | None = None
    # Registro de cada etapa ejecutada, en orden, incluida la limpieza.
    etapas: list[Etapa] = field(default_factory=list)

    # --- infraestructura ------------------------------------------------

    def _compose(
        self,
        *argumentos: str,
        tiempo_maximo: float,
        entrada: str | None = None,
        al_linea: AlLinea | None = None,
    ) -> ResultadoComando:
        comando = [
            "docker",
            "compose",
            "-p",
            self.proyecto,
            "-f",
            str(self.directorio / "docker-compose.yml"),
            *argumentos,
        ]
        # El oyente solo se pasa si existe, para que un ejecutor alternativo que no
        # lo admita siga siendo valido.
        extra = {"al_linea": al_linea} if al_linea is not None else {}
        return self.ejecutor(comando, self.directorio, tiempo_maximo, entrada, **extra)

    def _etapa(
        self,
        nombre: NombreEtapa,
        *argumentos: str,
        tiempo_maximo: float,
        entrada: str | None = None,
    ) -> Etapa:
        """Ejecuta un comando de Compose y lo registra como etapa."""
        inicio = time.perf_counter()
        oyente = partial(self.al_linea, nombre) if self.al_linea is not None else None
        try:
            resultado = self._compose(
                *argumentos, tiempo_maximo=tiempo_maximo, entrada=entrada, al_linea=oyente
            )
            exito, detalle = resultado.exito, resultado.texto
        except subprocess.TimeoutExpired:
            exito, detalle = False, f"Tiempo agotado tras {tiempo_maximo:.0f} s."
        except FileNotFoundError:
            exito, detalle = False, "La CLI de Docker no esta instalada."
        etapa = Etapa(
            nombre=nombre,
            exito=exito,
            segundos=round(time.perf_counter() - inicio, 3),
            detalle=recortar(detalle),
        )
        self.etapas.append(etapa)
        logger.info(
            "Macro-QA %s: etapa %s %s (%.1f s)",
            self.proyecto,
            nombre.value,
            "correcta" if exito else "FALLIDA",
            etapa.segundos,
        )
        return etapa

    # --- etapas ---------------------------------------------------------

    def construir(self) -> Etapa:
        """Nivel (i): la imagen del servicio se construye."""
        return self._etapa(
            NombreEtapa.CONSTRUCCION, "build", tiempo_maximo=self.tiempo_construccion_s
        )

    def levantar_base(self) -> Etapa:
        """PostgreSQL arriba y aceptando conexiones (su healthcheck)."""
        return self._etapa(
            NombreEtapa.BASE_DE_DATOS,
            "up",
            "-d",
            "--quiet-pull",
            "--wait",
            "--wait-timeout",
            str(int(self.tiempo_arranque_s)),
            "db",
            tiempo_maximo=self.tiempo_construccion_s,
        )

    def levantar_servicio(self) -> Etapa:
        """Nivel 2: el servicio arranca y su sonda de vida responde.

        Se levanta antes de aplicar el DDL a proposito.
        """
        etapa = self._etapa(
            NombreEtapa.ARRANQUE,
            "up",
            "-d",
            "--no-build",
            "--wait",
            "--wait-timeout",
            str(int(self.tiempo_arranque_s)),
            "app",
            tiempo_maximo=self.tiempo_arranque_s + 30,
        )
        if not etapa.exito:
            # El error de `up --wait` solo dice que el contenedor no esta sano; la
            # causa —la traza de Python— esta en el log del servicio.
            logs = self.logs("app")
            if logs:
                etapa = etapa.model_copy(update={"detalle": recortar(f"{etapa.detalle}\n{logs}")})
                self.etapas[-1] = etapa
        return etapa

    def aplicar_ddl(self, ddl: str) -> Etapa:
        """Nivel 3: PostgreSQL acepta el DDL generado desde el PSM.

        Se envia por entrada estandar para no depender de rutas de Docker Desktop.
        """
        return self._etapa(
            NombreEtapa.DDL,
            "exec",
            "-T",
            "db",
            "psql",
            "-U",
            "postgres",
            "-d",
            "app",
            "-v",
            "ON_ERROR_STOP=1",
            "--single-transaction",
            "-q",
            tiempo_maximo=TIEMPO_COMANDO_BREVE_S * 2,
            entrada=ddl,
        )

    def pruebas_internas(self) -> Etapa:
        """Ejecuta dentro del contenedor las pruebas que el proyecto generado trae."""
        return self._etapa(
            NombreEtapa.PRUEBAS_INTERNAS,
            "exec",
            "-T",
            "app",
            "python",
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            tiempo_maximo=self.tiempo_arranque_s,
        )

    def levantar_web(self) -> Etapa:
        """Levanta el frontend (nginx), que espera a que el servicio este sano."""
        return self._etapa(
            NombreEtapa.FRONTEND,
            "up",
            "-d",
            "--no-build",
            "--wait",
            "--wait-timeout",
            str(int(self.tiempo_arranque_s)),
            "web",
            tiempo_maximo=self.tiempo_arranque_s + 30,
        )

    def url_base(self) -> str | None:
        """URL del servicio en el host, resuelta sobre el puerto efimero publicado."""
        return self.url_de("app", PUERTO_SERVICIO)

    def url_de(self, servicio: str, puerto: int) -> str | None:
        """URL en el host del puerto efimero que publica un servicio del proyecto."""
        try:
            resultado = self._compose(
                "port", servicio, str(puerto), tiempo_maximo=TIEMPO_COMANDO_BREVE_S
            )
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return None
        direccion = resultado.salida.strip().splitlines()[-1:] if resultado.exito else []
        if not direccion or ":" not in direccion[0]:
            return None
        _, puerto = direccion[0].rsplit(":", 1)
        return f"http://127.0.0.1:{puerto}"

    def servicios_en_marcha(self) -> set[str]:
        """Servicios del proyecto con su contenedor corriendo; vacio si no hay o no se sabe."""
        return self._servicios("--status", "running")

    def servicios_creados(self) -> set[str]:
        """Servicios del proyecto con contenedor, corriendo o parado."""
        return self._servicios("--all")

    def _servicios(self, *filtro: str) -> set[str]:
        try:
            resultado = self._compose("ps", *filtro, "--services", tiempo_maximo=TIEMPO_COMANDO_BREVE_S)
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return set()
        if not resultado.exito:
            return set()
        return {linea.strip() for linea in resultado.salida.splitlines() if linea.strip()}

    def apagar(self) -> Etapa:
        """Para los contenedores sin borrarlos: el volumen y sus datos se conservan."""
        return self._etapa(
            NombreEtapa.LIMPIEZA, "stop", "--timeout", "10", tiempo_maximo=TIEMPO_LIMPIEZA_S
        )

    def comando_exec(self, servicio: str, *comando: str) -> list[str]:
        """Argumentos de `docker compose exec -T` para un proceso de larga vida (oraculo)."""
        return [
            "docker", "compose", "-p", self.proyecto, "-f", str(self.directorio / "docker-compose.yml"),
            "exec", "-T", servicio, *comando,
        ]

    def copiar(self, origen: Path, servicio: str, destino: str) -> bool:
        """Copia un archivo del anfitrion al contenedor de un servicio."""
        try:
            resultado = self._compose(
                "cp", str(origen), f"{servicio}:{destino}", tiempo_maximo=TIEMPO_COMANDO_BREVE_S
            )
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False
        return resultado.exito

    def ejecutar_sql(self, sql: str) -> ResultadoComando | None:
        """Ejecuta SQL en la base del proyecto; None si Docker no respondio.

        Cada sentencia vale por si misma.
        """
        try:
            return self._compose(
                "exec", "-T", "db", "psql", "-U", "postgres", "-d", "app", "-tAq",
                tiempo_maximo=TIEMPO_COMANDO_BREVE_S * 2,
                entrada=sql,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return None

    def esquema_creado(self) -> bool:
        """Si la base ya tiene tablas, es decir, el DDL se aplico en un arranque anterior."""
        try:
            resultado = self._compose(
                "exec", "-T", "db", "psql", "-U", "postgres", "-d", "app", "-tAc",
                "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'",
                tiempo_maximo=TIEMPO_COMANDO_BREVE_S,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False
        cuenta = resultado.salida.strip()
        return resultado.exito and cuenta.isdigit() and int(cuenta) > 0

    def logs(self, servicio: str | None = None, ultimas: int = 300) -> str:
        """Log reciente de un servicio, o de todos. Vacio si no puede obtenerse."""
        argumentos = ["logs", "--no-color", "--no-log-prefix", "--tail", str(ultimas)]
        if servicio:
            argumentos.append(servicio)
        try:
            resultado = self._compose(*argumentos, tiempo_maximo=TIEMPO_COMANDO_BREVE_S)
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return ""
        return resultado.texto

    def limpiar(self) -> Etapa:
        """Elimina contenedores, red, volumen e imagen construida del proyecto."""
        return self._etapa(
            NombreEtapa.LIMPIEZA,
            "down",
            "-v",
            "--remove-orphans",
            "--rmi",
            "local",
            "--timeout",
            "5",
            tiempo_maximo=TIEMPO_LIMPIEZA_S,
        )


@contextmanager
def entorno_compose(
    directorio: Path,
    proyecto: str,
    ejecutor: Ejecutor | None = None,
    tiempo_construccion_s: float | None = None,
    tiempo_arranque_s: float | None = None,
    al_linea: Callable[[NombreEtapa, str], None] | None = None,
) -> Iterator[EntornoCompose]:
    """Entrega un `EntornoCompose` y garantiza su limpieza al salir, incluso si hay un error."""
    if tiempo_construccion_s is None or tiempo_arranque_s is None:
        from config.settings import get_settings

        settings = get_settings()
        tiempo_construccion_s = tiempo_construccion_s or settings.docker_build_timeout_s
        tiempo_arranque_s = tiempo_arranque_s or settings.docker_ready_timeout_s

    entorno = EntornoCompose(
        directorio=directorio,
        proyecto=proyecto,
        ejecutor=ejecutor or ejecutar_comando,
        tiempo_construccion_s=tiempo_construccion_s,
        tiempo_arranque_s=tiempo_arranque_s,
        al_linea=al_linea,
    )
    try:
        yield entorno
    finally:
        limpieza = entorno.limpiar()
        if not limpieza.exito:
            logger.warning(
                "No se pudo limpiar el proyecto %s: %s", proyecto, limpieza.detalle
            )


def limpiar_huerfanos(ejecutor: Ejecutor | None = None) -> list[str]:
    """Elimina los proyectos de la Macro-QA que un proceso interrumpido dejo (busca contenedores con la etiqueta `mda.run_id`)."""
    ejecutor = ejecutor or ejecutar_comando
    try:
        resultado = ejecutor(
            [
                "docker",
                "ps",
                "-a",
                "--filter",
                f"label={ETIQUETA}",
                "--format",
                '{{.Label "com.docker.compose.project"}}',
            ],
            None,
            TIEMPO_COMANDO_BREVE_S,
            None,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return []
    if not resultado.exito:
        return []

    proyectos = sorted({linea.strip() for linea in resultado.salida.splitlines() if linea.strip()})
    for proyecto in proyectos:
        try:
            ejecutor(
                ["docker", "compose", "-p", proyecto, "down", "-v", "--remove-orphans", "--rmi", "local"],
                None,
                TIEMPO_LIMPIEZA_S,
                None,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError):
            logger.warning("No se pudo limpiar el proyecto huerfano %s", proyecto)
    return proyectos


def recursos_etiquetados(ejecutor: Ejecutor | None = None) -> dict[str, list[str]]:
    """Contenedores y volumenes con la etiqueta de la Macro-QA que siguen existiendo: sirve para comprobar que la limpieza funciono."""
    ejecutor = ejecutor or ejecutar_comando
    restantes: dict[str, list[str]] = {}
    for tipo, comando in (
        ("contenedores", ["docker", "ps", "-a", "-q", "--filter", f"label={ETIQUETA}"]),
        ("volumenes", ["docker", "volume", "ls", "-q", "--filter", f"label={ETIQUETA}"]),
    ):
        resultado = ejecutor(comando, None, TIEMPO_COMANDO_BREVE_S, None)
        restantes[tipo] = [linea for linea in resultado.salida.split() if linea]
    return restantes
