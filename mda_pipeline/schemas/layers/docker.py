"""Contrato del informe de la Macro-QA: la salida de la capa DOCKER.

Es la unica capa cuyo artefacto no lo produce el modelo sino el prototipo al ejecutar el sistema. Es
un informe: dice hasta donde llego el sistema (ADR-012).

Niveles, acumulativos: 0 la imagen no se construyo, 1 se construyo, 2 el servicio arranco, 3 se
aplico el DDL, 4 todas las rutas respondieron bien.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, computed_field, model_validator

from schemas.layers.aceptacion import ResumenAceptacion
from schemas.layers.psm import PATRON_OPERACION, MetodoHTTP

# Tope de los extractos de log y de respuesta. El informe se persiste en Atlas y se
# transmitira por SSE: un log de construccion completo pesa megabytes y no aporta
# mas que su final, que es donde esta el error.
LONGITUD_MAXIMA_EXTRACTO = 4000


class Veredicto(str, Enum):
    """Hasta donde llego el sistema generado."""

    # La capa no se ejecuto: ejecucion sin efectos externos (run_id vacio).
    OMITIDO = "omitido"
    # El daemon de Docker no responde. No dice nada del codigo generado.
    ENTORNO_NO_DISPONIBLE = "entorno_no_disponible"
    IMAGEN_FALLIDA = "imagen_fallida"
    ARRANQUE_FALLIDO = "arranque_fallido"
    DDL_FALLIDO = "ddl_fallido"
    # El servicio corrio con su esquema aplicado y las rutas se sondearon. Que las
    # sondas hayan sido conformes o no lo dicen las metricas, no el veredicto.
    EVALUADO = "evaluado"


# Nivel que corresponde a cada veredicto, salvo EVALUADO, que admite 3 o 4.
_NIVEL_POR_VEREDICTO: dict[Veredicto, int] = {
    Veredicto.OMITIDO: 0,
    Veredicto.ENTORNO_NO_DISPONIBLE: 0,
    Veredicto.IMAGEN_FALLIDA: 0,
    Veredicto.ARRANQUE_FALLIDO: 1,
    Veredicto.DDL_FALLIDO: 2,
}


class NombreEtapa(str, Enum):
    """Etapas de la Macro-QA, en orden de ejecucion."""

    DISPONIBILIDAD = "disponibilidad"
    PLANTILLAS = "plantillas"
    CONSTRUCCION = "construccion"
    BASE_DE_DATOS = "base_de_datos"
    ARRANQUE = "arranque"
    DDL = "ddl"
    PRUEBAS_INTERNAS = "pruebas_internas"
    SONDAS = "sondas"
    # El frontend generado responde y alcanza al servicio por su proxy (ADR-021).
    # Informativa: no cambia el nivel alcanzado, que mide el backend.
    FRONTEND = "frontend"
    # Los criterios de aceptacion del usuario, ejecutados (R2-F3b). Informativa.
    ACEPTACION = "aceptacion"
    LIMPIEZA = "limpieza"


class Atribucion(str, Enum):
    """Quien escribio el codigo en el que ocurrio un fallo de ejecucion.

    Es el paralelo, en tiempo de ejecucion, de la distincion entre `EXHAUSTED` y
    `CONFIG_DEFECT`: un fallo en un cuerpo de operacion es del modelo; un fallo en
    un archivo de plantilla es del prototipo, y no debe imputarse al motor evaluado.
    """

    # Desde C1 (F06) la atribucion es por el cuerpo de la operacion, no solo por la
    # ubicacion: un `response_model` que rechaza el diccionario de un cuerpo falla en
    # el router de plantilla, pero el defecto es del cuerpo que lo devolvio.
    # Un cuerpo escrito por el agente de codigo.
    MODELO = "modelo"
    # Un cuerpo derivado del PIM (plantilla u OCL, ADR-030): defecto del prototipo.
    DERIVADO = "derivado"
    # Un archivo enteramente de plantilla (router, esquema, modelos, main).
    PLANTILLA = "plantilla"
    # La traza no apunta a ningun archivo del proyecto generado, o no hay traza.
    INDETERMINADA = "indeterminada"


class ClasificacionSonda(str, Enum):
    """Resultado de invocar una ruta del PSM sobre el servicio en ejecucion."""

    # El codigo obtenido es exactamente el `codigo_exito` que el PSM declaro.
    CONFORME = "conforme"
    # Otro codigo 2xx o 3xx: el endpoint funciona pero no cumple su contrato.
    CODIGO_INESPERADO = "codigo_inesperado"
    # Un 4xx que el servicio no explico: ni regla de negocio ni validacion de la
    # peticion (p. ej. un 404 de una ruta que no existe). No se imputa sin analisis.
    RECHAZO_4XX = "rechazo_4xx"
    # El servicio rechazo la peticion aplicando una regla de negocio VERIFICADA: el
    # rechazo se traza a una invariante o una precondicion del PIM (C1, F02). Es
    # comportamiento correcto ante los datos de la sonda, no un defecto.
    RECHAZO_REGLA = "rechazo_regla"
    # Un 422 «de regla de negocio» que no se traza a nada del PIM: cualquier
    # `ValueError` del servicio sale asi, incluidos los defectos del cuerpo (C1, F02).
    RECHAZO_NO_TRAZABLE = "rechazo_no_trazable"
    # FastAPI rechazo la peticion por no cumplir el esquema de entrada: la sonda y
    # el esquema generado no coinciden. Es un defecto de la cadena, no una regla.
    RECHAZO_CONTRATO = "rechazo_contrato"
    # Excepcion no controlada en el servicio: defecto de ejecucion inequivoco.
    ERROR_5XX = "error_5xx"
    # Tiempo agotado o conexion rechazada.
    SIN_RESPUESTA = "sin_respuesta"
    # La sonda no se envio: necesitaba un registro que ninguna sonda anterior pudo
    # crear (su alta fallo). Enviarla con un identificador inventado media a la
    # sonda, no al servicio.
    SIN_DEPENDENCIA = "sin_dependencia"


class MotivoRechazo(str, Enum):
    """Por que el servicio respondio con un 4xx, segun el cuerpo de la respuesta."""

    # `{"tipo": "regla_negocio"}` o un 422 con `detail` de texto (las versiones
    # anteriores del servicio generado no llevaban `tipo`).
    REGLA_NEGOCIO = "regla_negocio"
    # 422 con `detail` como lista: la validacion de la peticion de FastAPI.
    CONTRATO = "contrato"


def motivo_de_rechazo(codigo: int | None, cuerpo: object) -> MotivoRechazo | None:
    """Lee en el cuerpo de un 4xx si fue una regla de negocio o un error del contrato."""
    if codigo is None or not 400 <= codigo <= 499 or not isinstance(cuerpo, dict):
        return None
    if cuerpo.get("tipo") == MotivoRechazo.REGLA_NEGOCIO.value:
        return MotivoRechazo.REGLA_NEGOCIO
    detalle = cuerpo.get("detail")
    if codigo == 422 and isinstance(detalle, list):
        return MotivoRechazo.CONTRATO
    if codigo == 422 and isinstance(detalle, str):
        return MotivoRechazo.REGLA_NEGOCIO
    return None


def clasificar_codigo(
    esperado: int,
    obtenido: int | None,
    motivo: MotivoRechazo | None = None,
    sin_dependencia: bool = False,
    trazable: bool = False,
) -> ClasificacionSonda:
    """Clasificacion que corresponde a un par (esperado, obtenido).

    Vive en el esquema para que el validador del informe la use.
    """
    if sin_dependencia:
        return ClasificacionSonda.SIN_DEPENDENCIA
    if obtenido is None:
        return ClasificacionSonda.SIN_RESPUESTA
    if obtenido == esperado:
        return ClasificacionSonda.CONFORME
    if 500 <= obtenido <= 599:
        return ClasificacionSonda.ERROR_5XX
    if 400 <= obtenido <= 499:
        if motivo is MotivoRechazo.REGLA_NEGOCIO:
            return ClasificacionSonda.RECHAZO_REGLA if trazable else ClasificacionSonda.RECHAZO_NO_TRAZABLE
        if motivo is MotivoRechazo.CONTRATO:
            return ClasificacionSonda.RECHAZO_CONTRATO
        return ClasificacionSonda.RECHAZO_4XX
    return ClasificacionSonda.CODIGO_INESPERADO


class Etapa(BaseModel):
    """Una etapa de la Macro-QA, cronometrada."""

    nombre: NombreEtapa
    exito: bool
    segundos: float = Field(ge=0)
    detalle: str = Field(default="", max_length=LONGITUD_MAXIMA_EXTRACTO)


class VerificacionPostcondicion(BaseModel):
    """Una postcondicion del PIM evaluada en la base tras la sonda (oraculo OCL, R2-F3b)."""

    indice: int = Field(ge=0, description="Posicion de la postcondicion en la operacion.")
    texto: str
    ocl: str | None = None
    # True o False si se evaluo; None si no se pudo (sin OCL, no traducible o error).
    cumple: bool | None = None
    detalle: str | None = Field(default=None, max_length=500)


class ResultadoSonda(BaseModel):
    """Invocacion de una ruta del PSM y su resultado."""

    metodo: MetodoHTTP
    ruta: str = Field(description="Ruta tal como la declara el PSM.")
    ruta_invocada: str = Field(description="Ruta con sus parametros sustituidos.")
    origen_pim: str = Field(pattern=PATRON_OPERACION)
    codigo_esperado: int = Field(ge=200, le=299)
    codigo_obtenido: int | None = Field(default=None, ge=100, le=599)
    clasificacion: ClasificacionSonda
    segundos: float = Field(ge=0)
    extracto: str = Field(default="", max_length=LONGITUD_MAXIMA_EXTRACTO)
    # Solo para ERROR_5XX: donde ocurrio la excepcion, segun la traza del servicio,
    # y cual fue. La atribucion es por UBICACION, no por responsabilidad: un cuerpo
    # que devuelve un diccionario incompleto hace fallar al router de plantilla.
    atribucion: Atribucion | None = None
    archivo_del_fallo: str | None = None
    excepcion: str | None = Field(default=None, max_length=500)
    # Solo para 4xx: lo que el cuerpo de la respuesta dice del rechazo. Se guarda
    # aparte porque el extracto puede venir recortado.
    motivo_rechazo: MotivoRechazo | None = None
    # Regla del CIM que el servicio invoco al rechazar, si la informo (RN-xx).
    regla: str | None = None
    # Desde C1: a que invariante o precondicion del PIM se trazo el rechazo de regla
    # (p. ej. "OP-03, precondicion 1"). Sin traza, el rechazo no es verificado.
    traza_regla: str | None = Field(default=None, max_length=300)
    # Solo para SIN_DEPENDENCIA: el registro que faltaba (p. ej. "products.id").
    dependencia_faltante: str | None = None
    # Desde R2-F3b: las postcondiciones del PIM evaluadas en la base tras una respuesta
    # conforme. La clasificacion mide la ejecucion (el codigo HTTP); esto, la semantica:
    # que la operacion dejo el estado que el PIM promete.
    postcondiciones: list[VerificacionPostcondicion] = Field(default_factory=list)
    # M4: lo que la sonda envio (cuerpo JSON o parametros de la consulta) y, en un 5xx,
    # la ultima traza del servicio. Es lo que el agente de codigo necesita para reparar
    # el cuerpo en tiempo de ejecucion: sin la peticion, un 500 no se puede reproducir.
    peticion: dict[str, object] | None = None
    traza: str | None = Field(default=None, max_length=2000)

    @property
    def incumple_postcondiciones(self) -> bool:
        return any(p.cumple is False for p in self.postcondiciones)

    @model_validator(mode="after")
    def _clasificacion_coherente(self) -> ResultadoSonda:
        if self.dependencia_faltante is not None and self.codigo_obtenido is not None:
            raise ValueError(
                "Una sonda sin dependencia no se envio: no puede tener codigo obtenido."
            )
        esperada = clasificar_codigo(
            self.codigo_esperado,
            self.codigo_obtenido,
            self.motivo_rechazo,
            sin_dependencia=self.dependencia_faltante is not None,
            trazable=self.traza_regla is not None,
        )
        # Los informes anteriores a C1 llamaban «regla» a todo 422 de negocio y no
        # guardaban la traza: se leen como estaban, para no romper el historial.
        anterior_a_c1 = (
            self.clasificacion is ClasificacionSonda.RECHAZO_REGLA
            and esperada is ClasificacionSonda.RECHAZO_NO_TRAZABLE
        )
        if self.clasificacion is not esperada and not anterior_a_c1:
            raise ValueError(
                f"La sonda {self.metodo.value} {self.ruta} declara la clasificacion "
                f"'{self.clasificacion.value}' pero sus codigos (esperado "
                f"{self.codigo_esperado}, obtenido {self.codigo_obtenido}) implican "
                f"'{esperada.value}'."
            )
        if self.traza_regla is not None and self.clasificacion is not ClasificacionSonda.RECHAZO_REGLA:
            raise ValueError("Solo un rechazo de regla verificado lleva traza al PIM.")
        if self.atribucion is not None and self.clasificacion is not ClasificacionSonda.ERROR_5XX:
            raise ValueError(
                "Solo un error 5xx lleva atribucion: los demas resultados no tienen "
                "una excepcion que atribuir."
            )
        return self


class Metricas(BaseModel):
    """Resumen de las sondas, que es lo que la Fase 9 compara entre ejecuciones."""

    rutas_totales: int = Field(ge=0)
    conformes: int = Field(ge=0)
    codigo_inesperado: int = Field(ge=0)
    rechazos_4xx: int = Field(ge=0)
    errores_5xx: int = Field(ge=0)
    sin_respuesta: int = Field(ge=0)
    # Desde R2-F1. Valen 0 en los informes anteriores, que no los distinguian.
    # Desde C1, solo los rechazos trazados al PIM (verificados).
    rechazos_regla: int = Field(default=0, ge=0)
    rechazos_contrato: int = Field(default=0, ge=0)
    sin_dependencia: int = Field(default=0, ge=0)
    # Desde C1: 422 de negocio sin traza al PIM (defectos).
    rechazos_no_trazables: int = Field(default=0, ge=0)
    # Conformes sobre totales; 0 si no hubo rutas que sondear. Es la TASA REAL, la
    # metrica principal desde C1 (ver `tasa_real`).
    tasa_conformidad: float = Field(ge=0, le=1)
    # Conformes sobre las rutas no rechazadas por una regla verificada. Desde C1 ya no
    # descuenta las sondas sin dependencia ni los 422 sin traza (F02): un defecto que
    # bloquea a sus dependientes no puede mejorar la cifra. Es secundaria.
    tasa_conformidad_ajustada: float = Field(ge=0, le=1)
    # 5xx atribuidos (C1, F06): a un cuerpo del modelo, a un cuerpo derivado del PIM
    # o a un archivo de plantilla. El resto es indeterminado.
    errores_5xx_del_modelo: int = Field(default=0, ge=0)
    errores_5xx_derivados: int = Field(default=0, ge=0)
    errores_5xx_de_plantilla: int = Field(default=0, ge=0)
    # Desde R2-F3b (oraculo OCL): postcondiciones evaluadas y cumplidas en las sondas
    # conformes, y sondas conformes que dejaron un estado distinto del prometido.
    postcondiciones_evaluadas: int = Field(default=0, ge=0)
    postcondiciones_cumplidas: int = Field(default=0, ge=0)
    postcondiciones_no_evaluables: int = Field(default=0, ge=0)
    conformes_que_incumplen: int = Field(default=0, ge=0)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def tasa_real(self) -> float:
        """Conformes sobre todas las rutas: la metrica principal (C1)."""
        return self.tasa_conformidad

    @computed_field  # type: ignore[prop-decorator]
    @property
    def tasa_semantica(self) -> float:
        """Rutas conformes que ademas dejan el estado que el PIM promete, sobre todas (M5)."""
        if not self.rutas_totales:
            return 0.0
        return round((self.conformes - self.conformes_que_incumplen) / self.rutas_totales, 4)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def defectos_4xx(self) -> int:
        """4xx que no son una regla verificada: contrato, sin explicar o sin traza."""
        return self.rechazos_4xx + self.rechazos_contrato + self.rechazos_no_trazables

    @model_validator(mode="before")
    @classmethod
    def _ajustada_de_informes_anteriores(cls, datos: object) -> object:
        if isinstance(datos, dict) and "tasa_conformidad_ajustada" not in datos:
            return {**datos, "tasa_conformidad_ajustada": datos.get("tasa_conformidad", 0.0)}
        return datos

    @model_validator(mode="after")
    def _conteos_coherentes(self) -> Metricas:
        suma = (
            self.conformes
            + self.codigo_inesperado
            + self.rechazos_4xx
            + self.rechazos_regla
            + self.rechazos_contrato
            + self.rechazos_no_trazables
            + self.errores_5xx
            + self.sin_respuesta
            + self.sin_dependencia
        )
        if suma != self.rutas_totales:
            raise ValueError(
                f"Los conteos por clasificacion suman {suma}, pero hay "
                f"{self.rutas_totales} rutas."
            )
        atribuidos = self.errores_5xx_del_modelo + self.errores_5xx_derivados + self.errores_5xx_de_plantilla
        if atribuidos > self.errores_5xx:
            raise ValueError("Hay mas errores 5xx atribuidos que errores 5xx.")
        return self


def metricas_de(sondas: list[ResultadoSonda]) -> Metricas:
    """Calcula las metricas a partir de las sondas, unica forma de construirlas."""
    conteo = {clase: 0 for clase in ClasificacionSonda}
    for sonda in sondas:
        conteo[sonda.clasificacion] += 1
    total = len(sondas)
    conformes = conteo[ClasificacionSonda.CONFORME]
    ejercidas = total - conteo[ClasificacionSonda.RECHAZO_REGLA]
    return Metricas(
        rutas_totales=total,
        conformes=conformes,
        codigo_inesperado=conteo[ClasificacionSonda.CODIGO_INESPERADO],
        rechazos_4xx=conteo[ClasificacionSonda.RECHAZO_4XX],
        rechazos_regla=conteo[ClasificacionSonda.RECHAZO_REGLA],
        rechazos_contrato=conteo[ClasificacionSonda.RECHAZO_CONTRATO],
        rechazos_no_trazables=conteo[ClasificacionSonda.RECHAZO_NO_TRAZABLE],
        errores_5xx=conteo[ClasificacionSonda.ERROR_5XX],
        sin_respuesta=conteo[ClasificacionSonda.SIN_RESPUESTA],
        sin_dependencia=conteo[ClasificacionSonda.SIN_DEPENDENCIA],
        tasa_conformidad=round(conformes / total, 4) if total else 0.0,
        tasa_conformidad_ajustada=round(conformes / ejercidas, 4) if ejercidas else 0.0,
        errores_5xx_del_modelo=sum(1 for s in sondas if s.atribucion is Atribucion.MODELO),
        errores_5xx_derivados=sum(1 for s in sondas if s.atribucion is Atribucion.DERIVADO),
        errores_5xx_de_plantilla=sum(1 for s in sondas if s.atribucion is Atribucion.PLANTILLA),
        postcondiciones_evaluadas=sum(1 for s in sondas for p in s.postcondiciones if p.cumple is not None),
        postcondiciones_cumplidas=sum(1 for s in sondas for p in s.postcondiciones if p.cumple is True),
        postcondiciones_no_evaluables=sum(1 for s in sondas for p in s.postcondiciones if p.cumple is None),
        conformes_que_incumplen=sum(
            1 for s in sondas if s.clasificacion is ClasificacionSonda.CONFORME and s.incumple_postcondiciones
        ),
    )


class ResultadoPermiso(BaseModel):
    """Sonda negativa de permisos (C5): un rol que no puede ejecutar la operacion.

    Conforme si el servicio responde 403. Se cuenta aparte de las sondas, para que la
    tasa real siga midiendo las mismas rutas que antes de C5.
    """

    origen_pim: str
    metodo: str
    ruta: str
    rol: str
    codigo_obtenido: int | None = None
    conforme: bool


class ResultadoDueno(BaseModel):
    """Sonda del dueno de la instancia (M6g, P4): actua por otro y debe quedar a su nombre.

    El rol dueno envia en su entrada una referencia ajena (un id que no es el suyo). Conforme
    si la operacion se ejecuta sobre su propio registro: la sesion manda sobre la peticion.
    """

    origen_pim: str
    rol: str
    entrada: str
    codigo_obtenido: int | None = None
    conforme: bool
    detalle: str = Field(default="", max_length=500)


class ResultadoNegativo(BaseModel):
    """Sonda negativa de una regla del negocio (OE4): una peticion aceptada, alterada de una
    forma que el negocio prohibe, debe rechazarse. Se cuenta aparte, como los permisos.
    """

    familia: str
    origen_pim: str
    metodo: str
    ruta: str
    mutacion: str = Field(default="", max_length=300)
    codigo_obtenido: int | None = None
    conforme: bool
    detalle: str = Field(default="", max_length=500)


class VerificacionTactica(BaseModel):
    """Una tactica de un RNF comprobada sobre la aplicacion en marcha (M6d, ADR-048)."""

    rnf: str
    tactica: str
    realizacion: str
    # True o False si se comprobo; None si no se pudo (la app no llego a evaluarse).
    cumple: bool | None = None
    detalle: str = Field(default="", max_length=500)


class DockerReport(BaseModel):
    """Informe completo de la Macro-QA de una ejecucion."""

    veredicto: Veredicto
    nivel_alcanzado: int = Field(ge=0, le=4)
    motivo: str = Field(min_length=1, description="Explicacion breve del veredicto.")
    proyecto_compose: str = Field(default="", pattern=r"^[a-z0-9_-]*$")
    archivos_docker: list[str] = Field(default_factory=list)
    etapas: list[Etapa] = Field(default_factory=list)
    sondas: list[ResultadoSonda] = Field(default_factory=list)
    metricas: Metricas
    # Para ARRANQUE_FALLIDO: donde ocurrio la excepcion que impidio arrancar.
    atribucion_arranque: Atribucion | None = None
    archivo_del_fallo_arranque: str | None = None
    excepcion_arranque: str | None = Field(default=None, max_length=500)
    segundos_totales: float = Field(default=0.0, ge=0)
    # Desde R2-F3b: cada criterio de aceptacion de las historias, ejecutado.
    aceptacion: ResumenAceptacion | None = None
    # Desde C5: un rol no permitido por operacion restringida debe recibir 403.
    permisos: list[ResultadoPermiso] = Field(default_factory=list)
    # Desde M6d: cada tactica de los RNF del PSM, comprobada.
    tacticas: list[VerificacionTactica] = Field(default_factory=list)
    # Desde M6g: el dueno de la instancia solo actua sobre su registro.
    duenos: list[ResultadoDueno] = Field(default_factory=list)
    # Desde el OE4: las reglas del negocio, sondeadas con peticiones que deben rechazarse.
    negativas: list[ResultadoNegativo] = Field(default_factory=list)

    @model_validator(mode="after")
    def _coherencia_del_informe(self) -> DockerReport:
        # 1. El nivel es funcion del veredicto.
        if self.veredicto is Veredicto.EVALUADO:
            if self.nivel_alcanzado not in (3, 4):
                raise ValueError(
                    "Un informe EVALUADO aplico el DDL, de modo que su nivel es 3 o 4, "
                    f"no {self.nivel_alcanzado}."
                )
        elif self.nivel_alcanzado != _NIVEL_POR_VEREDICTO[self.veredicto]:
            raise ValueError(
                f"El veredicto '{self.veredicto.value}' corresponde al nivel "
                f"{_NIVEL_POR_VEREDICTO[self.veredicto]}, no al {self.nivel_alcanzado}."
            )

        # 2. Solo se sondea un servicio que corre con su esquema aplicado.
        if self.sondas and self.veredicto is not Veredicto.EVALUADO:
            raise ValueError(
                f"Un informe '{self.veredicto.value}' no puede contener sondas: el "
                "servicio no llego a ejecutarse con su esquema."
            )

        # 3. El nivel 4 exige que todas las rutas sean conformes.
        todas_conformes = bool(self.sondas) and all(
            s.clasificacion is ClasificacionSonda.CONFORME for s in self.sondas
        )
        if self.veredicto is Veredicto.EVALUADO and (self.nivel_alcanzado == 4) != todas_conformes:
            raise ValueError(
                "El nivel 4 se alcanza si y solo si todas las rutas son conformes."
            )

        # 4. Las metricas se derivan de las sondas, no se declaran aparte.
        if self.metricas != metricas_de(self.sondas):
            raise ValueError("Las metricas no coinciden con las sondas del informe.")

        # 5. La atribucion del arranque solo tiene sentido si el arranque fallo.
        if self.atribucion_arranque is not None and self.veredicto is not Veredicto.ARRANQUE_FALLIDO:
            raise ValueError("Solo un arranque fallido lleva atribucion de arranque.")
        return self
