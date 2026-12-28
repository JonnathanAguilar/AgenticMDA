"""Capa REQUISITOS: la lista que el usuario aprueba antes del CIM (ADR-027).

Incluye los requisitos funcionales con sus criterios de aceptacion, los no funcionales (ISO/IEC
25010), lo que queda fuera de alcance y las preguntas pendientes.
"""

from __future__ import annotations

from enum import Enum
import re
import unicodedata
from typing import Any

from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_validator

from schemas.layers.aclaraciones import PreguntaAclaratoria

PATRON_RF = r"^RF-\d{2}$"
PATRON_RNF = r"^RNF-\d{2}$"
PATRON_FA = r"^FA-\d{2}$"


class CategoriaCalidad(str, Enum):
    """Caracteristica de calidad de ISO/IEC 25010:2023 a la que pertenece un RNF."""

    ADECUACION_FUNCIONAL = "adecuacion_funcional"
    EFICIENCIA_DE_DESEMPENO = "eficiencia_de_desempeno"
    COMPATIBILIDAD = "compatibilidad"
    CAPACIDAD_DE_INTERACCION = "capacidad_de_interaccion"
    FIABILIDAD = "fiabilidad"
    SEGURIDAD = "seguridad"
    MANTENIBILIDAD = "mantenibilidad"
    FLEXIBILIDAD = "flexibilidad"
    PROTECCION = "proteccion"


# Los nombres de la edicion de 2011 que la de 2023 renombro. Los artefactos anteriores
# (corridas, referencias) los traen y siguen cargando con su equivalente; el metamodelo
# los anota como alias del literal (`services/mda/ecore.py`).
CATEGORIAS_2011 = {
    "rendimiento": CategoriaCalidad.EFICIENCIA_DE_DESEMPENO,
    "usabilidad": CategoriaCalidad.CAPACIDAD_DE_INTERACCION,
    "portabilidad": CategoriaCalidad.FLEXIBILIDAD,
}


# Lo que abarca cada caracteristica, para el agente y para el usuario. M6d: los modelos
# clasificaban como 'proteccion' la privacidad y la integridad de los datos, que en la
# norma son seguridad; 'proteccion' (safety) es no causar dano a personas ni bienes.
CATALOGO_CATEGORIAS = (
    "Caracteristica de calidad de ISO/IEC 25010:2023. "
    "adecuacion_funcional: hace lo que el negocio necesita, completo y correcto. "
    "eficiencia_de_desempeno: rapidez, tiempos de respuesta, cuantas personas o datos soporta. "
    "compatibilidad: convive o intercambia datos con otros sistemas o navegadores. "
    "capacidad_de_interaccion: facil de aprender y de usar, mensajes claros. "
    "fiabilidad: no pierde datos, no deja operaciones a medias, sigue funcionando ante fallos. "
    "seguridad: quien entra y que puede hacer cada persona, datos reservados o personales "
    "(confidencialidad), que nadie altere o borre registros (integridad), dejar constancia de quien "
    "hizo que (responsabilidad). "
    "mantenibilidad: facil de corregir, ampliar o probar. "
    "flexibilidad: se instala o adapta a otro entorno sin rehacerlo. "
    "proteccion: que el uso del sistema no cause dano fisico a personas, bienes o al ambiente "
    "(safety); la privacidad y la integridad de los datos NO son proteccion sino seguridad."
)


def _clave_de_categoria(valor: str) -> str:
    """'Eficiencia de desempeño' -> 'eficiencia_de_desempeno': la frase como valor."""
    sin_tildes = unicodedata.normalize("NFKD", valor).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[\s-]+", "_", sin_tildes.strip().casefold())


class RequisitoFuncionalAprobado(BaseModel):
    """Capacidad que el sistema se compromete a ofrecer, con su forma de comprobarla."""

    identificador: str = Field(
        pattern=PATRON_RF, description="Identificador secuencial con formato 'RF-01'."
    )
    enunciado: str = Field(
        min_length=15,
        description="'El sistema debe ...', en espanol y sin tecnicismos.",
    )
    criterios_aceptacion: list[str] = Field(
        min_length=1,
        description=(
            "Condiciones verificables desde fuera del sistema que demuestran que el "
            "requisito se cumple: que se hace y que se observa. Ej: 'Si la membresia "
            "esta vencida, el ingreso se rechaza y se informa el motivo'. Una condicion "
            "por elemento."
        ),
    )


class RequisitoNoFuncional(BaseModel):
    """Cualidad que el sistema debe tener, clasificada segun ISO/IEC 25010."""

    identificador: str = Field(
        pattern=PATRON_RNF, description="Identificador secuencial con formato 'RNF-01'."
    )
    categoria: CategoriaCalidad = Field(description=CATALOGO_CATEGORIAS)
    enunciado: str = Field(
        min_length=15,
        description="La cualidad exigida, en espanol. Ej: 'El cobro no debe tardar...'.",
    )
    criterio_medible: str | None = Field(
        default=None,
        description=(
            "Como se comprueba, si el negocio lo dio: una cifra o una condicion "
            "verificable. Ej: 'menos de 2 segundos con 5 cajas a la vez'. No inventar "
            "cifras que el negocio no dijo."
        ),
    )

    @field_validator("categoria", mode="before")
    @classmethod
    def _categoria_de_2023(cls, valor: Any) -> Any:
        """Acepta la frase ('eficiencia de desempeño') y los nombres de 2011."""
        if not isinstance(valor, str):
            return valor
        clave = _clave_de_categoria(valor)
        return CATEGORIAS_2011.get(clave, clave)


class CategoriaExclusion(str, Enum):
    """Por que algo que pide el negocio queda fuera del sistema (docs/alcance.md)."""

    INTEGRACION_EXTERNA = "integracion_externa"
    OTRA_FUNCIONALIDAD = "otra_funcionalidad"
    OTRA_PLATAFORMA = "otra_plataforma"
    AUTENTICACION_FEDERADA = "autenticacion_federada"
    ESTADOS_COMPLEJOS = "estados_complejos"
    TIEMPO_REAL = "tiempo_real"
    ANALITICA_COMPLEJA = "analitica_compleja"


# El catalogo, en el texto que el agente lee en el esquema. Es la frontera de
# docs/alcance.md: si el alcance cambia, se cambia aqui y se regenera el metamodelo.
CATALOGO_EXCLUSIONES = (
    "integracion_externa: conectarse con otro sistema o servicio (enviar o autorizar "
    "comprobantes en el SRI con firma y clave de acceso, pasarelas de pago, bancos, correo, "
    "SMS o WhatsApp, otro software). otra_funcionalidad: lo que no es ventas, inventario, "
    "compras, facturacion electronica (los datos del comprobante) ni reportes: contabilidad "
    "(asientos, balances, declaraciones), nomina, tramites de importacion o aduana, produccion. "
    "Registrar los gastos del local y ver ingresos, egresos y utilidad con sumas y restas SI es "
    "parte del sistema (un registro y un reporte), no otra_funcionalidad. "
    "otra_plataforma: algo distinto de una aplicacion web (app movil, escritorio) o una "
    "tecnologia concreta (otro lenguaje o base de datos). autenticacion_federada: ingresar "
    "con Google, Microsoft o similares (OAuth, SSO). estados_complejos: flujos de varios "
    "pasos o aprobaciones encadenadas. tiempo_real: que algo se actualice al instante en "
    "varias pantallas. analitica_compleja: proyecciones, prediccion, maximos o minimos por "
    "fecha ('el proveedor con mejor precio ultimamente'), tableros con filtros cruzados."
)


class ExclusionAlcance(BaseModel):
    """Algo que el negocio pide y el sistema no hara, con el motivo y lo que si hace."""

    identificador: str = Field(
        pattern=PATRON_FA, description="Identificador secuencial con formato 'FA-01'."
    )
    cita: str = Field(
        min_length=3,
        description=(
            "Las palabras del negocio que lo piden, copiadas tal cual del texto o de una "
            "respuesta del usuario: un fragmento continuo, sin '...'."
        ),
    )
    categoria: CategoriaExclusion = Field(description=f"Por que queda fuera. {CATALOGO_EXCLUSIONES}")
    motivo: str = Field(
        min_length=15,
        description="Por que queda fuera, en espanol sencillo y dirigido al dueno del negocio.",
    )
    alternativa: str | None = Field(
        default=None,
        description=(
            "Lo que el sistema si hace en su lugar, si hace algo. Ej: 'La factura queda "
            "completa en el sistema; el envio al SRI lo hace el programa del contador'."
        ),
    )


ALCANCE_DEL_SISTEMA = (
    "gestion comercial de un pequeno negocio del comercio al por menor: ventas, inventario "
    "(existencias y sus movimientos), compras a proveedores, los datos de la factura y reportes "
    "sobre esas operaciones"
)


class AlcanceNegocio(BaseModel):
    """Si el negocio, en conjunto, es del tipo que el sistema genera (M6a).

    Una exclusion (`fuera_de_alcance`) deja fuera una parte de lo que se pide. Esto juzga
    el negocio entero: en la corrida del gimnasio (18-oct) el agente uso una exclusion
    para decir que todo el dominio quedaba fuera y aun asi armo la lista, sin que nadie
    lo decidiera. Ahora lo dice aqui y el usuario decide si continua.
    """

    en_alcance: bool = Field(
        description=(
            f"True si el negocio es de {ALCANCE_DEL_SISTEMA}, aunque alguna parte quede fuera. "
            "False si su actividad principal es otra (un gimnasio, una clinica, un colegio, "
            "reservas de turnos)."
        ),
    )
    actividad: str = Field(
        min_length=5,
        description="La actividad del negocio en pocas palabras. Ej: 'ferreteria', 'gimnasio'.",
    )
    motivo: str | None = Field(
        default=None,
        description=(
            "Obligatorio si en_alcance es false: por que no es gestion comercial y que parte, "
            "si alguna, se parece a lo que el sistema hace. En espanol sencillo, para el dueno."
        ),
    )

    @model_validator(mode="after")
    def _motivo_si_esta_fuera(self) -> AlcanceNegocio:
        if not self.en_alcance and len((self.motivo or "").strip()) < 15:
            raise ValueError(
                "Si el negocio queda fuera del alcance (en_alcance false), explica en 'motivo' por que, "
                "en una o dos frases para el dueno."
            )
        return self


def _forma_comparable(texto: str) -> str:
    """Para buscar una cita: mayusculas, espacios y comillas de los bordes no cuentan."""
    plano = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", texto).casefold())
    return plano.strip(" \"'«».,;:")


def contexto_requisitos(texto: str | None) -> dict[str, Any]:
    """Contexto de validacion de la lista: el texto del negocio con sus aclaraciones."""
    return {"texto": texto or ""}


class RequisitosArtifact(BaseModel):
    """La lista de requisitos del negocio, su frontera y las dudas que quedan por resolver."""

    requisitos_funcionales: list[RequisitoFuncionalAprobado] = Field(
        min_length=1,
        description="Lo que el sistema debe hacer, cada requisito con sus criterios.",
    )
    requisitos_no_funcionales: list[RequisitoNoFuncional] = Field(
        min_length=1,
        description="Cualidades que el sistema debe tener (ISO/IEC 25010).",
    )
    preguntas: list[PreguntaAclaratoria] = Field(
        default_factory=list,
        max_length=8,
        description=(
            "Solo las dudas cuya respuesta cambiaria un requisito de la lista "
            "(lo dice 'afecta'); puede no haber ninguna. No preguntar lo que el texto ya dice "
            "ni lo que esta en 'fuera_de_alcance' (tampoco ofrecerlo como respuesta). Las ya "
            "respondidas se conservan con su respuesta."
        ),
    )
    fuera_de_alcance: list[ExclusionAlcance] = Field(
        default_factory=list,
        description=(
            "Lo que el negocio pide y queda fuera del alcance del sistema. No se convierte "
            "en requisito ni en pregunta: se registra aqui, con su cita y lo que el sistema si "
            "hace. Vacia si todo lo que pide esta dentro del alcance. No la uses para decir que "
            "el negocio entero queda fuera: eso va en 'alcance_del_negocio'."
        ),
    )
    alcance_del_negocio: AlcanceNegocio | None = Field(
        default=None,
        description=(
            "Si el negocio, en conjunto, es del tipo que el sistema genera. Aunque no lo sea, "
            "arma la lista igual: el dueno decide si continua."
        ),
    )

    @property
    def fuera_del_alcance(self) -> bool:
        """Si el agente juzgo que el negocio entero queda fuera del alcance."""
        return self.alcance_del_negocio is not None and not self.alcance_del_negocio.en_alcance

    @model_validator(mode="after")
    def _alcance_evaluado(self, info: ValidationInfo) -> RequisitosArtifact:
        """El agente siempre debe decir si el negocio esta en el alcance (M6a).

        Solo se exige a lo que genera el agente.
        """
        contexto = info.context or {}
        if contexto.get("texto") and not contexto.get("edicion_humana") and self.alcance_del_negocio is None:
            raise ValueError(
                "Falta 'alcance_del_negocio': di si el negocio, en conjunto, es de "
                f"{ALCANCE_DEL_SISTEMA} (en_alcance), su actividad y, si queda fuera, el motivo."
            )
        return self

    @model_validator(mode="after")
    def _identificadores_unicos(self) -> RequisitosArtifact:
        """Detecta identificadores repetidos."""
        for campo, elementos in (
            ("requisitos_funcionales", self.requisitos_funcionales),
            ("requisitos_no_funcionales", self.requisitos_no_funcionales),
            ("preguntas", self.preguntas),
            ("fuera_de_alcance", self.fuera_de_alcance),
        ):
            vistos: set[str] = set()
            duplicados: set[str] = set()
            for elemento in elementos:
                if elemento.identificador in vistos:
                    duplicados.add(elemento.identificador)
                vistos.add(elemento.identificador)
            if duplicados:
                raise ValueError(
                    f"La seccion '{campo}' tiene identificadores duplicados: "
                    f"{sorted(duplicados)}. Cada elemento debe tener uno unico."
                )
        return self

    @model_validator(mode="after")
    def _criterios_no_vacios(self) -> RequisitosArtifact:
        """Un criterio en blanco no se puede convertir en prueba."""
        vacios = sorted(
            rf.identificador
            for rf in self.requisitos_funcionales
            if any(not criterio.strip() for criterio in rf.criterios_aceptacion)
        )
        if vacios:
            raise ValueError(
                f"Estos requisitos tienen criterios de aceptacion vacios: {vacios}. "
                "Cada criterio debe describir una condicion verificable."
            )
        return self

    @model_validator(mode="after")
    def _preguntas_trazadas(self, info: ValidationInfo) -> RequisitosArtifact:
        """Cada duda pendiente debe decir que requisitos cambiaria; si no, es relleno."""
        contexto = info.context or {}
        if not contexto.get("texto") or contexto.get("edicion_humana"):
            return self
        existentes = {r.identificador for r in [*self.requisitos_funcionales, *self.requisitos_no_funcionales]}
        problemas = []
        for pregunta in self.preguntas:
            if pregunta.respuesta is not None:
                continue
            if not pregunta.afecta:
                problemas.append(f"{pregunta.identificador} no dice que requisito cambiaria")
            elif desconocidos := sorted(set(pregunta.afecta) - existentes):
                problemas.append(f"{pregunta.identificador} cita requisitos que no existen: {desconocidos}")
        if problemas:
            raise ValueError(
                "Estas preguntas no estan trazadas a la lista: " + "; ".join(problemas) + ". En 'afecta' "
                "van los RF o RNF que cambiarian segun la respuesta; si ninguno cambia, quita la pregunta."
            )
        return self

    @model_validator(mode="after")
    def _citas_en_el_texto(self, info: ValidationInfo) -> RequisitosArtifact:
        """Cada exclusion debe citar palabras del texto del negocio, para que el agente no invente fronteras."""
        contexto = info.context or {}
        texto = contexto.get("texto")
        if not texto or contexto.get("edicion_humana"):
            return self
        comparable = _forma_comparable(texto)
        inventadas = [
            f"{fa.identificador} ('{fa.cita}')"
            for fa in self.fuera_de_alcance
            if _forma_comparable(fa.cita) not in comparable
        ]
        if inventadas:
            raise ValueError(
                f"Estas exclusiones citan palabras que no estan en el texto del negocio: "
                f"{inventadas}. Copia en 'cita' un fragmento continuo del texto, tal cual, o "
                "quita la exclusion si el negocio no lo pidio."
            )
        return self

