"""Capa CODE: el artefacto de codigo y su Micro-QA basado en `ast`.

El artefacto no es un modelo JSON sino codigo ejecutable, asi que se valida con el arbol sintactico
de Python: que compile, que sus imports resuelvan y que cada elemento del PSM y del PIM tenga su
contraparte.
"""

from __future__ import annotations

import ast
import re
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, ValidationInfo, model_validator

from schemas.layers.psm import EstiloArquitectonico, PATRON_OPERACION, PilaTecnologica
from services.m2t_service import MARCA_DEFECTO_PLANTILLA

# Se importa del motor en lugar de reimplementarse: el nombre de clase que el
# generador escribe y el que el validador espera deben ser el mismo por
# construccion, no por coincidencia. Duplicar la regla seria admitir que puedan
# divergir sin que ninguna prueba lo note.
from services.m2t_filtros import mapa_de_modelos, nombres_parametros
from services.disposicion import disposicion_de

# Extensiones admitidas en el arbol generado. Cerrar la lista evita que un artefacto
# arrastre binarios o archivos que la imagen Docker de la Fase 6 no espera.
EXTENSIONES_ADMITIDAS = frozenset(
    {".py", ".sql", ".txt", ".md", ".example", ".cfg", ".toml", ".ini", ".yml", ".yaml",
     # Frontend generado (ADR-021): la app compilada y su modelo.
     ".html", ".js", ".css", ".json", ".svg", ".conf"}
)

PREFIJO_PAQUETE = "app"


class OrigenArchivo(str, Enum):
    """Quien produjo un archivo del artefacto.

    Permite medir que proporcion del codigo proviene de la transformacion
    determinista y que proporcion del modelo, que es una de las cifras que la
    evaluacion de la tesis necesita.
    """

    PLANTILLA = "plantilla"
    LLM = "llm"
    MIXTO = "mixto"


# --------------------------------------------------------------------------
# Salida del modelo: solo los cuerpos
# --------------------------------------------------------------------------


class CuerpoOperacion(BaseModel):
    """Implementacion de una operacion de dominio, escrita por el modelo."""

    origen_pim: str = Field(
        pattern=PATRON_OPERACION,
        description=(
            "OBLIGATORIO. Identificador de la operacion de dominio del PIM que este "
            "cuerpo implementa. Ej: 'OP-03'."
        ),
    )
    codigo: str = Field(
        min_length=20,
        description=(
            "La definicion COMPLETA de la funcion, empezando por 'def' en la columna "
            "cero, con su docstring y su cuerpo. No incluir imports aqui ni envolverla "
            "en una clase."
        ),
    )
    imports: list[str] = Field(
        default_factory=list,
        description=(
            "Lineas de import adicionales que la funcion necesita, una por elemento. "
            "Solo de la biblioteca estandar, de sqlalchemy o del paquete 'app'."
        ),
    )


class CuerpoPolitica(BaseModel):
    """Implementacion de una politica de calculo (patron Strategy), escrita por el modelo."""

    origen_cim: str = Field(
        pattern=r"^RN-\d{2}$",
        description="OBLIGATORIO. Regla de calculo del CIM que esta politica implementa. Ej: 'RN-01'.",
    )
    codigo: str = Field(
        min_length=20,
        description=(
            "La definicion COMPLETA de la funcion de la politica, empezando por 'def' en la "
            "columna cero, con el nombre que se indica. Solo calcula: no accede a datos."
        ),
    )
    imports: list[str] = Field(
        default_factory=list,
        description="Lineas de import que la politica necesita (solo biblioteca estandar).",
    )


class CuerposDeOperaciones(BaseModel):
    """Conjunto de cuerpos que el modelo entrega para una ejecucion.

    Es el esquema que viaja al proveedor. Deliberadamente minimo: el modelo no ve ni
    produce el arbol de archivos, solo las funciones que ninguna plantilla puede
    deducir.
    """

    cuerpos: list[CuerpoOperacion] = Field(
        min_length=1,
        description="Una entrada por cada operacion de dominio del PIM.",
    )
    politicas: list[CuerpoPolitica] = Field(
        default_factory=list,
        description=(
            "Una entrada por cada politica de calculo que se pida implementar (patron "
            "Strategy). Vacia si no se pide ninguna."
        ),
    )


# --------------------------------------------------------------------------
# Analisis sintactico
# --------------------------------------------------------------------------


def _arbol(contenido: str) -> ast.Module:
    return ast.parse(contenido)


def _primera_inalcanzable(cuerpo: list[ast.stmt]) -> int | None:
    """La linea de la primera sentencia que sigue a un return, raise, break o continue."""
    for nodo in cuerpo[:-1]:
        if isinstance(nodo, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
            return nodo.lineno + 1
    for nodo in cuerpo:
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue  # se revisan por separado
        bloques = [getattr(nodo, c, None) for c in ("body", "orelse", "finalbody")]
        bloques += [h.body for h in getattr(nodo, "handlers", [])]
        for bloque in bloques:
            if isinstance(bloque, list) and bloque and isinstance(bloque[0], ast.stmt):
                linea = _primera_inalcanzable(bloque)
                if linea:
                    return linea
    return None


def _clases(arbol: ast.Module) -> set[str]:
    return {n.name for n in arbol.body if isinstance(n, ast.ClassDef)}


def _funciones(arbol: ast.Module) -> dict[str, ast.FunctionDef]:
    """Funciones declaradas en el nivel superior del modulo, por nombre."""
    return {
        n.name: n
        for n in arbol.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _parametros(funcion: ast.FunctionDef) -> list[str]:
    argumentos = funcion.args
    nombres = [a.arg for a in argumentos.posonlyargs + argumentos.args]
    nombres += [a.arg for a in argumentos.kwonlyargs]
    return nombres


def _endpoints(arbol: ast.Module) -> set[tuple[str, str]]:
    """Pares (METODO, ruta) que el modulo expone con decoradores de APIRouter."""
    encontrados: set[tuple[str, str]] = set()
    for nodo in arbol.body:
        if not isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorador in nodo.decorator_list:
            if not isinstance(decorador, ast.Call):
                continue
            funcion = decorador.func
            if not isinstance(funcion, ast.Attribute):
                continue
            if not decorador.args:
                continue
            primero = decorador.args[0]
            if isinstance(primero, ast.Constant) and isinstance(primero.value, str):
                encontrados.add((funcion.attr.upper(), primero.value))
    return encontrados


def _diccionarios_devueltos(funcion: ast.FunctionDef) -> list[tuple[int, set[str]]]:
    """Claves de cada diccionario literal que la funcion devuelve, con su linea."""
    def literales(nodo: ast.expr | None) -> list[ast.Dict]:
        if isinstance(nodo, ast.Dict):
            return [nodo]
        if isinstance(nodo, (ast.ListComp, ast.GeneratorExp)):
            return literales(nodo.elt)
        if isinstance(nodo, ast.List):
            return [d for elemento in nodo.elts for d in literales(elemento)]
        return []

    # Recorrido propio y no `ast.walk`: el `return` de una funcion anidada no es la
    # salida de la operacion.
    retornos: list[ast.Return] = []
    pendientes: list[ast.AST] = list(funcion.body)
    while pendientes:
        nodo = pendientes.pop()
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if isinstance(nodo, ast.Return):
            retornos.append(nodo)
        pendientes.extend(ast.iter_child_nodes(nodo))

    def acumulados(nombre: str) -> list[tuple[int, ast.Dict]]:
        """Los diccionarios que se agregan a la lista `nombre` antes de devolverla (M4).

        `resultado.append({...})` dentro de un ciclo y `resultado = [{...} for ...]`. En
        la regresion de M4 un listado devolvia asi un diccionario sin un campo de su
        salida y la regla no lo veia: respondio 500 en ejecucion.
        """
        encontrados: list[tuple[int, ast.Dict]] = []
        cola: list[ast.AST] = list(funcion.body)
        while cola:
            nodo = cola.pop()
            if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                continue
            if (
                isinstance(nodo, ast.Call)
                and isinstance(nodo.func, ast.Attribute)
                and nodo.func.attr == "append"
                and isinstance(nodo.func.value, ast.Name)
                and nodo.func.value.id == nombre
                and nodo.args
            ):
                encontrados += [(nodo.lineno, d) for d in literales(nodo.args[0])]
            elif isinstance(nodo, (ast.Assign, ast.AnnAssign)) and isinstance(
                nodo.value, (ast.List, ast.ListComp)
            ):
                # Solo listas: un diccionario en una variable puede cambiar antes del
                # `return`, y el arbol no demuestra con que claves sale.
                destinos = nodo.targets if isinstance(nodo, ast.Assign) else [nodo.target]
                if any(isinstance(d, ast.Name) and d.id == nombre for d in destinos):
                    encontrados += [(nodo.lineno, d) for d in literales(nodo.value)]
            cola.extend(ast.iter_child_nodes(nodo))
        return encontrados

    devueltos: list[tuple[int, set[str]]] = []
    for nodo in sorted(retornos, key=lambda r: r.lineno):
        candidatos = [(nodo.lineno, d) for d in literales(nodo.value)]
        if isinstance(nodo.value, ast.Name):
            candidatos += acumulados(nodo.value.id)
        for linea, diccionario in sorted(candidatos, key=lambda par: par[0]):
            claves = diccionario.keys
            if all(isinstance(c, ast.Constant) and isinstance(c.value, str) for c in claves):
                devueltos.append((linea, {c.value for c in claves}))  # type: ignore[union-attr]
    return devueltos


def _todos_los_importes(arbol: ast.Module) -> set[str]:
    """Todos los modulos que el archivo importa, internos o de terceros."""
    modulos: set[str] = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            modulos |= {alias.name for alias in nodo.names}
        elif isinstance(nodo, ast.ImportFrom) and nodo.module and nodo.level == 0:
            modulos.add(nodo.module)
    return modulos


def _modulos_importados(arbol: ast.Module) -> set[str]:
    """Modulos del paquete generado que el archivo importa."""
    internos: set[str] = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                if alias.name.split(".")[0] == PREFIJO_PAQUETE:
                    internos.add(alias.name)
        elif isinstance(nodo, ast.ImportFrom):
            # `level > 0` es un import relativo, que estas plantillas no usan.
            if nodo.module and nodo.level == 0:
                if nodo.module.split(".")[0] == PREFIJO_PAQUETE:
                    internos.add(nodo.module)
    return internos


# --------------------------------------------------------------------------
# Artefacto
# --------------------------------------------------------------------------


class ArchivoGenerado(BaseModel):
    """Un archivo del proyecto generado."""

    ruta: str = Field(
        min_length=3,
        description="Ruta relativa dentro del proyecto. Ej: 'app/models/invoice.py'.",
    )
    contenido: str = Field(min_length=1, description="Contenido textual del archivo.")
    origen: OrigenArchivo = Field(
        default=OrigenArchivo.PLANTILLA,
        description="Quien produjo el archivo: plantilla, modelo o ambos.",
    )


class OrigenCuerpo(str, Enum):
    """Quien escribio el cuerpo de una operacion de dominio (R2-F3)."""

    PLANTILLA = "plantilla"  # el esqueleto CRUD de su naturaleza, con sus guardas OCL
    OCL = "ocl"  # ademas, efectos o resultados compilados de sus postcondiciones
    LLM = "llm"  # el agente de codigo


class DecisionCuerpo(BaseModel):
    """Como se obtuvo el cuerpo de una operacion y, si lo escribio el modelo, por que."""

    operacion: str = Field(pattern=PATRON_OPERACION)
    nombre: str
    origen: OrigenCuerpo
    motivo: str | None = Field(
        default=None, description="Por que el PIM no basto para derivar el cuerpo."
    )


class CodeArtifact(BaseModel):
    """Proyecto generado completo, listo para contenerizar."""

    pila: PilaTecnologica = Field(description="Pila con la que se genero el proyecto.")
    estilo_arquitectonico: EstiloArquitectonico = Field(
        default=EstiloArquitectonico.POR_CAPAS,
        description="Estilo con el que se organizo el proyecto.",
    )
    archivos: list[ArchivoGenerado] = Field(
        min_length=5, description="Archivos del proyecto, con su ruta relativa."
    )
    # Desde R2-F3. Vacio en los artefactos anteriores, en los que el modelo escribia
    # todos los cuerpos.
    cuerpos: list[DecisionCuerpo] = Field(
        default_factory=list,
        description="Origen del cuerpo de cada operacion: derivado del PIM o del modelo.",
    )

    # ----------------------------------------------------------------------
    # Coherencia interna
    # ----------------------------------------------------------------------

    @model_validator(mode="after")
    def _rutas_seguras(self) -> CodeArtifact:
        """Las rutas deben ser relativas, unicas y no escapar del proyecto."""
        rutas = [archivo.ruta for archivo in self.archivos]
        duplicadas = sorted({r for r in rutas if rutas.count(r) > 1})
        if duplicadas:
            raise ValueError(f"Hay archivos con ruta duplicada: {duplicadas}.")

        problemas: list[str] = []
        for ruta in rutas:
            normalizada = ruta.replace("\\", "/")
            if normalizada.startswith("/") or ":" in normalizada.split("/")[0]:
                problemas.append(f"'{ruta}' es absoluta")
            elif ".." in normalizada.split("/"):
                problemas.append(f"'{ruta}' contiene '..'")
            elif "." + normalizada.rsplit(".", 1)[-1] not in EXTENSIONES_ADMITIDAS:
                problemas.append(f"'{ruta}' tiene una extension no admitida")

        if problemas:
            raise ValueError(
                f"Estas rutas no son aceptables: {problemas}. Deben ser relativas al "
                f"proyecto y con una de estas extensiones: "
                f"{sorted(EXTENSIONES_ADMITIDAS)}."
            )
        return self

    @model_validator(mode="after")
    def _el_codigo_compila(self) -> CodeArtifact:
        """Todo archivo Python debe ser sintacticamente valido: algo que un esquema de datos no puede comprobar."""
        problemas: list[str] = []
        ajenos: list[str] = []
        for archivo in self.archivos:
            if not archivo.ruta.endswith(".py"):
                continue
            try:
                # ast.parse no ve todo: la posicion de `from __future__` (o un `return` fuera de
                # funcion) la comprueba el compilador. Se compila el archivo ya armado, con los
                # cuerpos insertados en su hueco, igual que lo hara Python al arrancar.
                compile(_arbol(archivo.contenido), archivo.ruta, "exec", dont_inherit=True)
            except SyntaxError as exc:
                problemas.append(f"{archivo.ruta}:{exc.lineno or '?'}: {exc.msg}")
                if archivo.origen is OrigenArchivo.PLANTILLA:
                    ajenos.append(archivo.ruta)

        if problemas:
            # La atribucion importa. Un archivo de origen 'plantilla' que no compila
            # no es culpa del modelo —no escribio una sola linea de el— y pedirle que
            # lo corrija gasta la cota entera sin posibilidad de exito, porque el
            # motor volvera a generar el mismo archivo. Se marca como defecto del
            # prototipo para que el nodo terminal lo clasifique como tal.
            if ajenos:
                raise ValueError(
                    f"{MARCA_DEFECTO_PLANTILLA} Estos archivos generados por plantilla "
                    f"no compilan: {ajenos}. No los escribio el modelo, de modo que el "
                    f"defecto esta en el motor de generacion. Detalle: {problemas}."
                )
            raise ValueError(
                f"Estos archivos no compilan: {problemas}. Corrige la sintaxis de la "
                "funcion afectada; el resto del archivo lo genera una plantilla y es "
                "correcto."
            )
        return self

    @model_validator(mode="after")
    def _sin_codigo_inalcanzable(self) -> CodeArtifact:
        """Ninguna sentencia queda despues de un return o un raise en el mismo bloque (R4).

        Un cuerpo que devuelve antes de hacer nada compila y respeta su contrato, pero no
        hace lo que el PIM pide. En 10.902 funciones generadas no hubo un solo caso legitimo.
        """
        problemas: list[str] = []
        for archivo in self.archivos:
            if not archivo.ruta.endswith(".py"):
                continue
            try:
                arbol = _arbol(archivo.contenido)
            except SyntaxError:
                continue  # lo reporta _el_codigo_compila
            for funcion in ast.walk(arbol):
                if isinstance(funcion, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    linea = _primera_inalcanzable(funcion.body)
                    if linea:
                        problemas.append(f"{archivo.ruta}:{linea} ({funcion.name})")
        if problemas:
            raise ValueError(
                f"Codigo que nunca se ejecuta tras un return o un raise: {problemas}. Una operacion "
                "devuelve su resultado al final, despues de hacer lo que su contrato pide."
            )
        return self

    @model_validator(mode="after")
    def _cuerpos_del_modelo_respetan_el_contrato(self, info: ValidationInfo) -> CodeArtifact:
        """Un cuerpo escrito por el modelo guarda los valores admitidos tal cual y devuelve sus lineas (R4).

        En el OE4 un cuerpo pasaba el tipo de documento a mayusculas ('RUC') y la base lo rechazaba
        contra su CHECK ('ruc', 'cedula'); otro devolvia la venta sin sus lineas, de modo que una
        devolucion no podia citar la linea vendida.
        """
        contexto = info.context or {}
        psm, pim = contexto.get("psm"), contexto.get("pim")
        del_modelo = [c for c in self.cuerpos if c.origen is OrigenCuerpo.LLM]
        if not psm or not del_modelo:
            return self
        admitidos_de: dict[str, set[str]] = {}
        for entidad in (pim or {}).get("entidades", []):
            for atributo in entidad.get("atributos", []):
                if atributo.get("valores_admitidos"):
                    admitidos_de.setdefault(atributo["nombre"], set()).update(atributo["valores_admitidos"])
        enumeraciones = set(admitidos_de)
        # Lo que pone el sistema (numero consecutivo, fecha del alta) no lo fija un cuerpo con un literal.
        del_sistema = {
            a["nombre"] for e in (pim or {}).get("entidades", []) for a in e.get("atributos", [])
            if str(a.get("valor_inicial") or "").strip().lower() in ("consecutivo", "ahora")
        }
        detalles = {r["origen_pim"]: [d["campo"] for d in r.get("detalles") or []] for r in psm.get("rutas", [])}
        funciones: dict[str, str] = {}
        for archivo in self.archivos:
            if not archivo.ruta.endswith(".py") or "/routers/" in archivo.ruta or "/inbound/" in archivo.ruta:
                continue
            try:
                arbol = _arbol(archivo.contenido)
            except SyntaxError:
                continue
            for nodo in ast.walk(arbol):
                if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    funciones.setdefault(nodo.name, ast.get_source_segment(archivo.contenido, nodo) or "")
        problemas: list[str] = []
        for cuerpo in del_modelo:
            fuente = funciones.get(cuerpo.nombre)
            if not fuente:
                continue
            for nombre in sorted(enumeraciones):
                if re.search(rf"\b{re.escape(nombre)}\b(?:\.\w+\(\))*\.(upper|lower|title|capitalize)\(", fuente):
                    problemas.append(
                        f"{cuerpo.operacion} ({cuerpo.nombre}) cambia las mayusculas de '{nombre}': se guarda el "
                        "valor admitido tal como llega, que la API ya normaliza"
                    )
                # Una asignacion de un literal (status="registrada" o venta.status = "registrada") que
                # ninguna entidad admite para ese atributo: la base la rechaza con su CHECK.
                patron = rf"(?:\b|\.){re.escape(nombre)}\s*=(?!=)\s*[\"']([^\"']+)[\"'](?!\s*[+%\[.])"
                ajenos = sorted({v for v in re.findall(patron, fuente) if v not in admitidos_de[nombre]})
                if ajenos:
                    problemas.append(
                        f"{cuerpo.operacion} ({cuerpo.nombre}) asigna a '{nombre}' {ajenos}, que no es un valor "
                        f"admitido ({sorted(admitidos_de[nombre])})"
                    )
            for nombre in sorted(del_sistema):
                if re.search(rf"(?:\b|\.){re.escape(nombre)}\s*=(?!=)\s*(?:-?\d+|None)\b", fuente):
                    problemas.append(
                        f"{cuerpo.operacion} ({cuerpo.nombre}) fija '{nombre}' con un literal, pero lo pone el "
                        "sistema (consecutivo o fecha del alta): no lo asignes"
                    )
            for campo in detalles.get(cuerpo.operacion, []):
                if not re.search(rf"[\"']{re.escape(campo)}[\"']", fuente):
                    problemas.append(
                        f"{cuerpo.operacion} ({cuerpo.nombre}) no devuelve sus lineas en '{campo}': agrega al "
                        f"resultado resultado['{campo}'] = [linea.a_dict() ...] con el id de cada linea"
                    )
        if problemas:
            raise ValueError("Cuerpos escritos por el modelo que no respetan su contrato: " + "; ".join(problemas) + ".")
        return self

    @model_validator(mode="after")
    def _escrituras_confirmadas(self) -> CodeArtifact:
        """Un servicio que agrega o borra filas confirma la transaccion (R4).

        Sin `session.commit()` la respuesta dice que se registro, pero la base no lo guarda.
        """
        problemas: list[str] = []
        for archivo in self.archivos:
            if not archivo.ruta.endswith(".py") or "/services/" not in f"/{archivo.ruta}":
                continue
            try:
                arbol = _arbol(archivo.contenido)
            except SyntaxError:
                continue
            for funcion in ast.walk(arbol):
                if not isinstance(funcion, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                metodos = {
                    n.func.attr for n in ast.walk(funcion)
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and isinstance(n.func.value, ast.Name) and n.func.value.id in ("session", "db")
                }
                # Una fila leida de la sesion (product = session.get(...)) que se modifica tambien es
                # una escritura: product.is_active = False.
                leidas = {
                    t.id for n in ast.walk(funcion) if isinstance(n, ast.Assign)
                    and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute)
                    and isinstance(n.value.func.value, ast.Name) and n.value.func.value.id in ("session", "db")
                    and n.value.func.attr in ("get", "scalar")
                    for t in n.targets if isinstance(t, ast.Name)
                }
                modifica = any(
                    isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id in leidas
                    for n in ast.walk(funcion) if isinstance(n, (ast.Assign, ast.AugAssign))
                    for t in (n.targets if isinstance(n, ast.Assign) else [n.target])
                )
                if (metodos & {"add", "add_all", "delete"} or modifica) and "commit" not in metodos:
                    problemas.append(f"{archivo.ruta} ({funcion.name})")
        if problemas:
            raise ValueError(
                f"Operaciones que escriben en la base sin confirmar: {problemas}. Tras agregar o borrar "
                "filas, llama a session.commit() antes de devolver el resultado."
            )
        return self

    @model_validator(mode="after")
    def _los_imports_internos_resuelven(self) -> CodeArtifact:
        """Ningun archivo puede importar un modulo del proyecto que no existe."""
        rutas = {archivo.ruta.replace("\\", "/") for archivo in self.archivos}

        def existe(modulo: str) -> bool:
            base = modulo.replace(".", "/")
            return f"{base}.py" in rutas or f"{base}/__init__.py" in rutas

        problemas: list[str] = []
        for archivo in self.archivos:
            if not archivo.ruta.endswith(".py"):
                continue
            try:
                arbol = _arbol(archivo.contenido)
            except SyntaxError:
                continue  # ya lo reporta la regla anterior
            for modulo in sorted(_modulos_importados(arbol)):
                if not existe(modulo):
                    problemas.append(f"{archivo.ruta} importa '{modulo}', inexistente")

        if problemas:
            raise ValueError(
                f"Estos imports no resuelven dentro del proyecto generado: {problemas}. "
                "Importa solo modulos que existan en el arbol."
            )
        return self

    @model_validator(mode="after")
    def _regla_de_dependencia(self) -> CodeArtifact:
        """En la hexagonal, el dominio y la aplicacion no dependen de la infraestructura (ADR-020)."""
        disposicion = disposicion_de(self.estilo_arquitectonico)
        if not disposicion.paquetes_puros:
            return self

        violaciones: list[str] = []
        ajenas: list[str] = []
        for archivo in self.archivos:
            ruta = archivo.ruta.replace("\\", "/")
            if not ruta.endswith(".py") or not ruta.startswith(disposicion.paquetes_puros):
                continue
            try:
                arbol = _arbol(archivo.contenido)
            except SyntaxError:
                continue  # ya lo reporta la regla de compilacion
            for modulo in sorted(_todos_los_importes(arbol)):
                prohibido = next(
                    (p for p in disposicion.importes_prohibidos
                     if modulo == p or modulo.startswith(p + ".")),
                    None,
                )
                if prohibido:
                    violaciones.append(f"{ruta} importa '{modulo}'")
                    if archivo.origen is OrigenArchivo.PLANTILLA:
                        ajenas.append(ruta)

        if ajenas:
            raise ValueError(
                f"{MARCA_DEFECTO_PLANTILLA} Estos archivos generados por plantilla violan "
                f"la regla de dependencia de la arquitectura hexagonal: {violaciones}."
            )
        if violaciones:
            raise ValueError(
                f"Arquitectura hexagonal: el dominio y la aplicacion no pueden depender de "
                f"la infraestructura, y estos archivos lo hacen: {violaciones}. En un caso "
                "de uso no importes sqlalchemy, fastapi, app.adapters ni app.core.database: "
                "accede a los datos solo a traves de los repositorios de 'uow' y confirma "
                "con uow.commit()."
            )
        return self

    # ----------------------------------------------------------------------
    # Coherencia con el PSM y el PIM
    # ----------------------------------------------------------------------

    @model_validator(mode="after")
    def _trazabilidad_con_los_modelos(self, info: ValidationInfo) -> CodeArtifact:
        """Cada elemento del PSM y del PIM debe tener su contraparte en el codigo."""
        contexto = info.context or {}
        psm = contexto.get("psm")
        pim = contexto.get("pim")
        if not psm or not pim:
            # Sin contexto solo se valida la coherencia interna. El grafo siempre
            # provee el contexto.
            return self

        disposicion = disposicion_de(self.estilo_arquitectonico)
        estilo_psm = psm.get("estilo_arquitectonico") or EstiloArquitectonico.POR_CAPAS.value
        if estilo_psm != self.estilo_arquitectonico.value:
            raise ValueError(
                f"El codigo esta organizado como '{self.estilo_arquitectonico.value}' y el "
                f"PSM declara '{estilo_psm}'."
            )

        arboles: dict[str, ast.Module] = {}
        for archivo in self.archivos:
            if archivo.ruta.endswith(".py"):
                try:
                    arboles[archivo.ruta.replace("\\", "/")] = _arbol(archivo.contenido)
                except SyntaxError:
                    continue

        # 1. TOTALIDAD: toda tabla del PSM tiene su clase de modelo. El nombre del
        #    modulo y de la clase los da la misma funcion que usa el generador, de
        #    modo que dos tablas de una misma entidad no se confundan entre si.
        #    En la hexagonal, ademas, su entidad de dominio pura.
        sin_modelo: list[str] = []
        modelos = mapa_de_modelos(psm)
        for tabla in psm.get("tablas", []):
            destino = modelos[tabla["nombre"]]
            esperados = [
                (
                    disposicion.ruta(disposicion.paquete_orm, destino["modulo"]),
                    disposicion.clase_orm(destino["clase"]),
                )
            ]
            if disposicion.paquete_entidades:
                esperados.append(
                    (
                        disposicion.ruta(disposicion.paquete_entidades, destino["modulo"]),
                        destino["clase"],
                    )
                )
            for esperado, clase in esperados:
                arbol = arboles.get(esperado)
                if arbol is None or clase not in _clases(arbol):
                    sin_modelo.append(f"{tabla['nombre']} -> {esperado}:{clase}")
        if sin_modelo:
            raise ValueError(
                f"Estas tablas del PSM no tienen su clase de modelo en el codigo: "
                f"{sin_modelo}."
            )

        # 2. TOTALIDAD: toda ruta del PSM esta expuesta por una funcion decorada.
        expuestos: set[tuple[str, str]] = set()
        for ruta_archivo, arbol in arboles.items():
            if ruta_archivo.startswith(disposicion.paquete_rutas.replace(".", "/") + "/"):
                expuestos |= _endpoints(arbol)

        sin_endpoint = sorted(
            f"{r['metodo']} {r['ruta']}"
            for r in psm.get("rutas", [])
            if (r["metodo"], r["ruta"]) not in expuestos
        )
        if sin_endpoint:
            raise ValueError(
                f"Estas rutas del PSM no estan expuestas por ninguna funcion del "
                f"codigo: {sin_endpoint}. Encontradas: "
                f"{sorted(f'{m} {r}' for m, r in expuestos)}."
            )

        # 3. TOTALIDAD: toda operacion del PIM tiene su funcion de servicio, con la
        #    firma que el PIM declaro. Comprobar la firma y no solo la presencia es
        #    lo que impide que el modelo simplifique el contrato de la operacion.
        problemas_firma: list[str] = []
        for operacion in pim.get("operaciones", []):
            esperado = disposicion.archivo_operacion(operacion["nombre"])
            arbol = arboles.get(esperado)
            if arbol is None:
                problemas_firma.append(
                    f"{operacion['identificador']}: falta el modulo '{esperado}'"
                )
                continue
            funcion = _funciones(arbol).get(operacion["nombre"])
            if funcion is None:
                problemas_firma.append(
                    f"{operacion['identificador']}: '{esperado}' no declara la funcion "
                    f"'{operacion['nombre']}'"
                )
                continue
            esperados = nombres_parametros(operacion, self.estilo_arquitectonico.value)
            obtenidos = _parametros(funcion)
            if obtenidos != esperados:
                problemas_firma.append(
                    f"{operacion['identificador']}: la funcion '{operacion['nombre']}' "
                    f"declara {obtenidos} y el PIM exige {esperados}"
                )

        if problemas_firma:
            raise ValueError(
                f"Estas operaciones del PIM no estan implementadas conforme a su "
                f"contrato: {problemas_firma}. No modifiques la firma que se te "
                "entrego: los parametros y su orden los fija el PIM."
            )

        # 3b. CONTRATO DE SALIDA: un diccionario literal que la operacion devuelve
        #     lleva todos los campos obligatorios de la salida de su ruta. El router
        #     construye la salida con `Salida(**resultado)`: un campo de menos era un
        #     500 en ejecucion (`RegisterNoShowSalida`, 3-oct) que aqui se detecta y
        #     se repara antes de llegar a Docker.
        from services.m2t_service import columnas_para_tipos, indexar, salida_opcional

        indices = indexar(psm, pim)
        exigidos: dict[str, set[str]] = {}
        for ruta in psm.get("rutas", []):
            operacion = indices["operaciones"].get(ruta["origen_pim"])
            if operacion is None:
                continue
            tabla = columnas_para_tipos(indices, operacion["entidad_propietaria"])
            exigidos.setdefault(operacion["identificador"], set()).update(
                campo
                for campo in ruta.get("esquema_salida", [])
                if not salida_opcional(campo, operacion, tabla, ruta)
            )
        problemas_salida: list[str] = []
        for operacion in pim.get("operaciones", []):
            campos = exigidos.get(operacion["identificador"])
            arbol = arboles.get(disposicion.archivo_operacion(operacion["nombre"]))
            funcion = _funciones(arbol).get(operacion["nombre"]) if arbol else None
            if not campos or funcion is None:
                continue
            for linea, claves in _diccionarios_devueltos(funcion):
                faltan = sorted(campos - claves)
                if faltan:
                    problemas_salida.append(
                        f"{operacion['identificador']} ('{operacion['nombre']}', linea "
                        f"{linea}) devuelve un diccionario sin {faltan}"
                    )
        if problemas_salida:
            raise ValueError(
                f"Estas operaciones no devuelven todos los campos de la salida de su ruta: "
                f"{problemas_salida}. Incluye en el diccionario devuelto cada campo de "
                "'esquema_salida' (los valores de la fila actualizada y los calculados)."
            )

        # 4. PATRONES: cada estrategia activa tiene su politica implementada, y las
        #    operaciones que la aplican la usan en lugar de recalcular la regla.
        from schemas.layers.patrones import estrategias_aplicadas, nombre_politica

        problemas_patrones: list[str] = []
        archivo_de_operacion = {
            o["identificador"]: disposicion.archivo_operacion(o["nombre"])
            for o in pim.get("operaciones", [])
        }
        for estrategia in estrategias_aplicadas(contexto.get("patrones")):
            modulo = nombre_politica(estrategia["regla"])
            ruta_politica = disposicion.archivo_politica(modulo)
            arbol = arboles.get(ruta_politica)
            funcion = f"{modulo}_estandar"
            if arbol is None or funcion not in _funciones(arbol):
                problemas_patrones.append(
                    f"{estrategia['regla']}: '{ruta_politica}' no declara la funcion '{funcion}'"
                )
                continue
            modulo_politica = f"{disposicion.paquete_politicas}.{modulo}"
            for operacion_id in estrategia["operaciones"]:
                arbol_op = arboles.get(archivo_de_operacion.get(operacion_id, ""))
                if arbol_op is not None and modulo_politica not in _todos_los_importes(arbol_op):
                    problemas_patrones.append(
                        f"{operacion_id} aplica {estrategia['regla']} pero no usa su politica "
                        f"'{modulo_politica}'"
                    )
        if problemas_patrones:
            raise ValueError(
                f"Patron Strategy incompleto: {problemas_patrones}. Implementa cada politica "
                "en 'politicas' y, en las operaciones que aplican la regla, importa y llama "
                "a su 'politica_vigente' en lugar de recalcularla."
            )

        # Cuarta regla descartada durante la implementacion, y conviene dejar
        # constancia de por que. Se planifico comprobar que toda ruta de
        # `psm.estructura_directorios` existiera entre los archivos generados, como
        # cierre del hilo que la Fase 4 dejo abierto. Al implementarla se vio que
        # esta invertida: la organizacion del proyecto la deciden las plantillas de
        # forma determinista —un router por entidad propietaria, por ejemplo—,
        # mientras que `estructura_directorios` es una CONJETURA del modelo sobre
        # nombres de archivo. Validar el codigo correcto contra esa conjetura haria
        # fallar al generador por no haber adivinado lo mismo que el LLM, que es
        # exactamente la inversion de autoridad que esta fase elimino al dejar de
        # permitir que el modelo elija plataforma. El campo queda por tanto sin
        # autoridad sobre el codigo; la Fase 6 deberia retirarlo del PSM.

        return self


def contexto_code(
    psm: dict[str, Any], pim: dict[str, Any] | None = None, patrones: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Contexto de validacion del codigo: el PSM (estructura fisica, contratos y politicas)."""
    from services.vista_psm import logico_de, patrones_de

    if pim is None and not psm.get("modelo_logico"):
        return {"psm": psm, "pim": None, "patrones": patrones}
    return {"psm": psm, "pim": logico_de(psm, pim), "patrones": patrones_de(psm, patrones)}
