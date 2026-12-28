"""Cuerpos de las operaciones derivados del PIM, sin modelo de lenguaje (R2-F3, ADR-029).

Antes el agente de codigo escribia todos los cuerpos. Ahora los que el PIM especifica por completo
(un alta, una consulta, un cambio de estado) se compilan aqui desde el OCL, y el agente solo escribe
el resto.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from jinja2 import TemplateError

from schemas.layers.code import OrigenCuerpo
from schemas.layers.pim import Naturaleza
from schemas.layers.patrones import estrategias_aplicadas
from services.disposicion import disposicion_de
from services.m2t_filtros import firma_operacion
from services.ocl.sintaxis import Binaria, Coleccion, Literal, Navegacion, Nodo, Unaria, Variable
from services.transformaciones.detalle import Elemento, elemento_de, es_calculo_de_la_linea, lineas_de_la_cabecera
from services.transformaciones.ocl_a_python import (
    Acceso,
    Col,
    Enlace,
    Enlaces,
    Expr,
    Fila,
    Modelo,
    NoTraducible,
    Obj,
    Traductor,
    Val,
    _categoria,
    conjuncion,
    entidad_de_todas,
    es_igualdad_de_instancia,
    menciona,
    navega_iterador,
)
from services.transformaciones.pim_a_psm import _clave_de_instancia, naturaleza_de


CRUD = {
    Naturaleza.CREACION,
    Naturaleza.CONSULTA,
    Naturaleza.LISTADO,
    Naturaleza.ACTUALIZACION,
    Naturaleza.ELIMINACION,
}


@dataclass
class Decision:
    """Como se obtuvo el cuerpo de una operacion y, si fue el agente, por que."""

    operacion: str
    nombre: str
    origen: str
    motivo: str | None = None

    def como_dict(self) -> dict[str, Any]:
        return {
            "operacion": self.operacion,
            "nombre": self.nombre,
            "origen": OrigenCuerpo(self.origen).value,
            "motivo": self.motivo,
        }


@dataclass
class Derivacion:
    """Los cuerpos derivados (con la forma de los del agente) y la decision por operacion."""

    cuerpos: list[dict[str, Any]] = field(default_factory=list)
    decisiones: list[Decision] = field(default_factory=list)

    @property
    def derivadas(self) -> set[str]:
        return {c["origen_pim"] for c in self.cuerpos}

    def resumen(self) -> dict[str, int]:
        cuenta = {origen.value: 0 for origen in OrigenCuerpo}
        for decision in self.decisiones:
            cuenta[OrigenCuerpo(decision.origen).value] += 1
        return cuenta


def derivar_cuerpos(
    psm: dict[str, Any], pim: dict[str, Any] | None = None, patrones: dict[str, Any] | None = None
) -> Derivacion:
    """Compila cada operacion cuyo contrato lo admite; las demas quedan para el agente.

    Los contratos y las politicas salen del PSM (M1); `pim` y `patrones`, solo para
    pruebas y PSM anteriores (`services/vista_psm.py`).
    """
    from services.m2t_service import ErrorDePlantillas
    from services.vista_psm import logico_de, patrones_de

    pim = logico_de(psm, pim)
    patrones = patrones_de(psm, patrones)
    estilo = psm.get("estilo_arquitectonico") or "por_capas"
    modelo = Modelo.de(pim, psm)
    con_estrategia: dict[str, str] = {}
    for estrategia in estrategias_aplicadas(patrones):
        for operacion_id in estrategia["operaciones"]:
            con_estrategia.setdefault(operacion_id, estrategia["regla"])
    rutas = {r["origen_pim"]: r for r in psm.get("rutas", [])}

    derivacion = Derivacion()
    for operacion in pim.get("operaciones", []):
        identificador = operacion["identificador"]
        try:
            if identificador in con_estrategia:
                raise NoTraducible(
                    f"aplica la politica de calculo {con_estrategia[identificador]} (patron Strategy)"
                )
            plan = _Compilador(operacion, pim, modelo, estilo, rutas.get(identificador), psm).compilar()
            cuerpo = _renderizar(plan, estilo)
        except NoTraducible as exc:
            derivacion.decisiones.append(Decision(identificador, operacion["nombre"], OrigenCuerpo.LLM, str(exc)))
            continue
        except (TemplateError, ErrorDePlantillas) as exc:  # pragma: no cover - defecto del prototipo
            derivacion.decisiones.append(
                Decision(identificador, operacion["nombre"], OrigenCuerpo.LLM, f"defecto de la plantilla: {exc}")
            )
            continue
        derivacion.cuerpos.append(cuerpo)
        derivacion.decisiones.append(Decision(identificador, operacion["nombre"], plan.origen))
    return derivacion


# --------------------------------------------------------------------------
# Plan de una operacion: lo que la plantilla escribe
# --------------------------------------------------------------------------


@dataclass
class Asignacion:
    variable: str  # instancia que se modifica
    columna: str
    valor: str
    condicion: str | None = None
    # Columnas de la misma instancia que el valor lee (estado posterior).
    lee: set[str] = field(default_factory=set)


@dataclass
class Plan:
    identificador: str
    nombre: str
    descripcion: str
    firma: str
    naturaleza: Naturaleza
    origen: str
    entidad: str
    tabla: str
    clase: str
    cargas: list[dict[str, Any]] = field(default_factory=list)
    guardas: list[dict[str, str]] = field(default_factory=list)
    previos: list[dict[str, str]] = field(default_factory=list)
    alta: dict[str, Any] | None = None
    asignaciones: list[dict[str, Any]] = field(default_factory=list)
    modificadas: list[dict[str, str]] = field(default_factory=list)
    borrar: str | None = None
    listado: dict[str, Any] | None = None
    retorno: dict[str, Any] = field(default_factory=dict)
    imports: list[str] = field(default_factory=list)
    # Entradas opcionales que toman el valor inicial de su atributo en un alta.
    normalizaciones: list[dict[str, str]] = field(default_factory=list)
    # Cabecera–detalle (C2): completar las lineas, crearlas y sus efectos.
    detalle: dict[str, Any] | None = None
    # Filas de otras entidades que la operacion deja creadas, al final (M6a).
    altas_otras: list[dict[str, Any]] = field(default_factory=list)


class _Compilador:
    """Compila UNA operacion a un `Plan`, o lanza `NoTraducible` con el motivo."""

    def __init__(
        self,
        operacion: dict[str, Any],
        pim: dict[str, Any],
        modelo: Modelo,
        estilo: str,
        ruta: dict[str, Any] | None,
        psm: dict[str, Any] | None = None,
    ) -> None:
        self.operacion = operacion
        self.psm = psm or {}
        self.detalle: Elemento | None = None
        self.efectos_linea: list[dict[str, Any]] = []
        self.locales_linea: dict[tuple[str, str], str] = {}
        self.pim = pim
        self.modelo = modelo
        self.estilo = estilo
        self.disposicion = disposicion_de(estilo)
        self.hexagonal = self.disposicion.paquete_entidades is not None
        self.ruta = ruta
        self.entidad = operacion["entidad_propietaria"]
        self.naturaleza, _ = naturaleza_de(operacion)
        self.entradas = {e["nombre"]: e for e in operacion.get("entradas", [])}
        # Entradas que dan la clave de una fila que la operacion crea (`staff_member_id`).
        self.origenes_de_clave: set[str] = set()
        self.asignaciones: list[Asignacion] = []
        self.resultado: dict[str, str] = {}
        self.filtros_resultado: list[tuple[str, Nodo]] = []
        # Campos de un listado que no son columnas y que una postcondicion define por fila
        # (`result->forAll(r | r.stock_value = r.stock * r.price)`): campo -> codigo (M5b, P5).
        self.campos_fila: dict[str, str] = {}
        # Filas de otras entidades que la operacion deja creadas (M6a).
        self.altas_otras: list[dict[str, Any]] = []
        # La columna del identificador natural, si la consulta busca por el (M6b).
        self.columna_natural: str | None = None
        # Una condicion de marco dice que la propia instancia sigue igual (M6b).
        self.conserva_la_instancia = False
        self.borrar = False

    # ---- entrada -----------------------------------------------------------

    def compilar(self) -> Plan:
        # M2: «No hay condiciones previas para consultar…» sin OCL no es una condicion,
        # y no debe mandar la operacion al agente.
        self.operacion = {
            **self.operacion,
            "precondiciones": [c for c in self.operacion.get("precondiciones", []) if not _sin_condicion(c)],
        }
        op = self.operacion
        if self.ruta is None:
            raise NoTraducible("el PSM no tiene ruta para la operacion")
        if self.entidad not in self.modelo.tablas:
            raise NoTraducible(f"la entidad '{self.entidad}' no tiene tabla")
        for condicion in op.get("precondiciones", []) + op.get("postcondiciones", []):
            # Una condicion como texto suelto es de un PIM anterior a OCL (ADR-022).
            if isinstance(condicion, str) or not (condicion.get("ocl") or "").strip():
                texto = condicion if isinstance(condicion, str) else condicion.get("texto")
                raise NoTraducible(f"la condicion «{texto}» no tiene OCL")
        for entrada in self.entradas.values():
            if str(entrada.get("tipo_logico")) == "lista":
                self._detalle(entrada)

        self.acceso = Acceso(self.hexagonal, self.modelo)
        reservados = (
            {self.disposicion.parametro_datos, op["nombre"], "resultado", "elementos", "filtros", "select", "Decimal"}
            | set(self.entradas)
            | set(self.modelo.clases.values())
        )
        self.enlaces = Enlaces(reservados)
        variables: dict[str, tuple[str, Any]] = {
            nombre: (nombre, Val(str(e["tipo_logico"]))) for nombre, e in self.entradas.items()
        }
        if self.detalle is not None:
            variables[self.detalle.entrada] = (self.detalle.entrada, Col(Fila(self.detalle.entidad)))

        self.objetivo: Enlace | None = None
        self.nuevo: str | None = None
        self.clave: str | None = None
        if self.naturaleza is Naturaleza.CREACION:
            self.nuevo = self._nombre_libre(self.entidad)
        elif self.naturaleza is not Naturaleza.LISTADO and not self._es_informe_global():
            self.clave = self._clave()
            self.objetivo = self.enlaces.obtener(self.entidad, self.clave, exigida=True)
            self.objetivo.columna = self.columna_natural
            variables["self"] = (self.objetivo.variable, Obj(self.entidad))

        self.traductor = Traductor(self.modelo, self.acceso, self.enlaces, variables, objetivo=self.objetivo)
        if self.naturaleza is Naturaleza.CREACION:
            self.traductor.entidad_nueva = self.entidad
        if self.detalle is not None:
            self._preparar_detalle()
        guardas = self._guardas()

        if self.nuevo is not None:
            variables["self"] = (self.nuevo, Obj(self.entidad))
        self.traductor.postcondicion = True
        for condicion in op.get("postcondiciones", []):
            self._postcondicion(condicion)
        self._efectos_de_la_naturaleza()
        self._entradas_usadas()
        return self._plan(guardas)

    # ---- cabecera–detalle (C2) ---------------------------------------------

    def _detalle(self, entrada: dict[str, Any]) -> None:
        """Acepta la lista si es el detalle de la entidad que la operacion da de alta."""
        contrato = elemento_de(self.operacion, entrada, self.pim, self.psm) if self.psm else None
        if contrato is None or contrato.foranea_cabecera is None or self.naturaleza is not Naturaleza.CREACION:
            raise NoTraducible(
                f"recibe la lista '{entrada['nombre']}': crear o recorrer sus elementos no esta especificado"
            )
        if self.detalle is not None:
            raise NoTraducible("recibe mas de una lista de elementos que crear")
        if contrato.entidad not in self.modelo.tablas:
            raise NoTraducible(f"el elemento '{contrato.entidad}' no tiene tabla")
        self.detalle = contrato

    def _preparar_detalle(self) -> None:
        """Las filas que referencia cada linea, con su variable en el recorrido."""
        assert self.detalle is not None
        self.cargas_linea: list[dict[str, Any]] = []
        for campo in self.detalle.campos:
            if campo.origen != "foranea" or not campo.entidad_referenciada:
                continue
            if campo.entidad_referenciada not in self.modelo.tablas:
                raise NoTraducible(f"'{campo.entidad_referenciada}' no tiene tabla")
            clave = f"elemento['{campo.nombre}']"
            variable = self._nombre_libre(campo.entidad_referenciada)
            codigo = self.acceso.obtener(campo.entidad_referenciada, clave)
            if not campo.obligatorio:
                codigo = f"{codigo} if elemento.get('{campo.nombre}') is not None else None"
            self.cargas_linea.append({
                "variable": variable,
                "codigo": codigo,
                "clave": clave,
                "entidad": campo.entidad_referenciada,
                "obligatoria": campo.obligatorio,
                "foranea": campo.nombre,
            })
            self.locales_linea[(campo.entidad_referenciada, clave)] = variable

    def _plan_detalle(self) -> dict[str, Any]:
        detalle = self.detalle
        assert detalle is not None
        variable_de = {c["foranea"]: c for c in self.cargas_linea}
        copias = []
        for campo in detalle.campos:
            if campo.origen == "de_referencia" and campo.foranea in variable_de:
                carga = variable_de[campo.foranea]
                copias.append({
                    "campo": campo.nombre,
                    "valor": f"{carga['variable']}.{campo.atributo_referenciado}",
                    "carga": carga["variable"],
                    "obligatoria": carga["obligatoria"],
                })
        calculados = []
        pendientes = list(detalle.calculados)
        while pendientes:
            listos = [
                c for c in pendientes
                if not any(o is not c and o.nombre in {n.nombre for n in _recorrer(c.expresion) if isinstance(n, Navegacion)} for o in pendientes)
            ]
            if not listos:
                raise NoTraducible(f"los atributos calculados de '{detalle.entidad}' se definen en ciclo")
            for calculado in listos:
                expresion = self.traductor._con_variable("self", "elemento", Fila(detalle.entidad), calculado.expresion)
                calculados.append({"campo": calculado.nombre, "valor": expresion.codigo})
            pendientes = [c for c in pendientes if c not in listos]

        entidad = detalle.entidad
        por_nombre = {c.nombre: c for c in detalle.campos}
        nombres_calculados = {c.nombre for c in detalle.calculados}
        campos, opcionales = [], []
        for columna in self.modelo.columnas[entidad]:
            if columna == "id":
                continue
            if columna == detalle.foranea_cabecera:
                campos.append({"columna": columna, "valor": f"{self.nuevo}.id"})
            elif columna in nombres_calculados or (
                columna in por_nombre and por_nombre[columna].origen != "inicial"
            ):
                campos.append({"columna": columna, "valor": f"elemento.get('{columna}')"})
            elif columna in por_nombre:
                opcionales.append({"columna": columna, "valor": f"elemento['{columna}']"})
            elif columna in self.modelo.obligatorias[entidad] - self.modelo.con_defecto[entidad]:
                raise NoTraducible(f"al crear cada '{entidad}' no se sabe que valor toma '{columna}'")
        self.acceso.clases_usadas.add(entidad)
        asignaciones = [e for e in self.efectos_linea if "alta" not in e]
        sin_condicion = [e for e in asignaciones if e["condicion"] is None]
        con_condicion = [e for e in asignaciones if e["condicion"] is not None]
        # Las filas que crea cada linea, al final: leen el estado que dejan los demas efectos (M6a).
        altas = [e for e in self.efectos_linea if "alta" in e]
        if self.hexagonal and altas:
            raise NoTraducible("crear otras filas desde cada linea por ahora solo se deriva en el estilo por capas")
        # En la hexagonal cada fila que un efecto modifica se guarda con `actualizar` (OE4: la
        # venta y la compra del caso salian del LLM porque la cabecera-detalle no se derivaba).
        por_variable = {c["variable"]: c["entidad"] for c in self.cargas_linea}
        modificadas_linea = []
        for efecto in asignaciones:
            variable = efecto["destino"].split(".", 1)[0]
            if variable in por_variable and variable not in {m["variable"] for m in modificadas_linea}:
                modificadas_linea.append({"variable": variable, "tabla": self.modelo.tablas[por_variable[variable]]})
        previos = [{"variable": v, "codigo": c} for v, c in self.traductor.previos_locales.items()]
        usado = " ".join(
            [p["codigo"] for p in previos]
            + [f"{e['destino']} {e['valor']} {e['condicion'] or ''}" for e in asignaciones]
            + [" ".join(c["valor"] for c in e["alta"]["campos"]) + f" {e['condicion'] or ''}" for e in altas]
        )
        return {
            "entrada": detalle.entrada,
            "cargas": self.cargas_linea,
            # Al crear las lineas solo se recarga la fila que algun efecto modifica.
            "cargas_creacion": [
                c for c in self.cargas_linea if re.search(rf"\b{re.escape(c['variable'])}\b", usado)
            ],
            "copias": copias,
            "calculados": calculados,
            "linea": {
                "clase": self.modelo.clases[entidad], "tabla": self.modelo.tablas[entidad],
                "campos": campos, "opcionales": opcionales,
            },
            "modificadas": modificadas_linea,
            "previos": previos,
            # Lo condicionado lee el estado que dejan los efectos sin condicion.
            "efectos": sin_condicion + con_condicion + altas,
        }

    def _efectos_por_linea(self, nodo: Coleccion) -> bool:
        """`lines->forAll(l | fila.a = ...)`: efectos sobre las filas que cada linea referencia."""
        assert self.detalle is not None and nodo.iterador is not None and nodo.argumento is not None
        traductor = self.traductor
        anteriores = dict(traductor.locales)
        previo = traductor.variables.get(nodo.iterador)
        traductor.locales.update(self.locales_linea)
        traductor.variables[nodo.iterador] = ("elemento", Fila(self.detalle.entidad))
        efectos: list[dict[str, Any]] = []
        try:
            if not all(
                # `l.line_amount = l.quantity * l.unit_price`: un calculado de la linea, que su
                # creacion ya hace (M5b, complejo c1).
                es_calculo_de_la_linea(atomo, nodo.iterador, self.detalle)
                or self._efecto_local(atomo, None, efectos)
                for atomo in conjuncion(nodo.argumento)
            ):
                return False
        finally:
            traductor.locales = anteriores
            if previo is None:
                traductor.variables.pop(nodo.iterador, None)
            else:
                traductor.variables[nodo.iterador] = previo
        self.efectos_linea.extend(efectos)
        return True

    def _efecto_local(self, nodo: Nodo, condicion: str | None, efectos: list[dict[str, Any]]) -> bool:
        if isinstance(nodo, Binaria) and nodo.operador == "implies":
            antecedente = self._traducir_booleano(nodo.izquierda)
            guarda = antecedente if condicion is None else f"({condicion}) and ({antecedente})"
            return all(self._efecto_local(atomo, guarda, efectos) for atomo in conjuncion(nodo.derecha))
        if isinstance(nodo, Coleccion) and nodo.operacion == "exists" and entidad_de_todas(nodo.origen) not in (
            None, self.entidad, self.detalle.entidad if self.detalle else None,
        ):
            # M6a: `E.allInstances()->exists(e | e.a = ...)` por linea: cada linea crea una fila de E
            # (el movimiento del kardex de cada renglon de una compra).
            alta = self._alta_de_otra(nodo, condicion, en_linea=True)
            if alta is None:
                return False
            efectos.append(alta)
            return True
        if not (isinstance(nodo, Binaria) and nodo.operador == "="):
            return False
        for izquierda, derecha in ((nodo.izquierda, nodo.derecha), (nodo.derecha, nodo.izquierda)):
            if not isinstance(izquierda, Navegacion) or izquierda.pre:
                continue
            try:
                origen = self.traductor.traducir(izquierda.origen)
            except NoTraducible:
                continue
            if not (isinstance(origen.tipo, Obj) and origen.codigo in self.locales_linea.values()):
                continue
            entidad = origen.tipo.entidad
            tipo = self.modelo.atributos.get(entidad, {}).get(izquierda.nombre)
            if tipo is None:
                continue
            valor = self._valor(derecha)
            if not isinstance(valor.tipo, Val) or (
                valor.tipo != Val("nulo") and _categoria(valor.tipo) != _categoria(Val(tipo))
            ):
                raise NoTraducible(f"a '{entidad}.{izquierda.nombre}' se le asigna algo de otro tipo")
            efectos.append({"destino": f"{origen.codigo}.{izquierda.nombre}", "valor": valor.codigo, "condicion": condicion})
            return True
        return False

    def _lineas_desde_la_entrada(self, plan: Plan) -> None:
        """Lo que la cabecera calcula de sus lineas se calcula con las lineas recibidas y no con las de la tabla (M4)."""
        assert plan.detalle is not None
        linea = plan.detalle["linea"]
        clase = linea["clase"]
        if plan.alta is None:
            return
        cabecera = f"{plan.alta['variable']}.id"
        clave = next((c["columna"] for c in linea["campos"] if c["valor"] == cabecera), None)
        # R4: `E.allInstances()->select(l | l.cabecera = self)` se compila como una comprension sobre la
        # tabla ([l for l in uow.purchase_lines.listar() if l.purchase_id == purchase.id], o con
        # session.scalars(select(...)).all()), a veces dentro del constructor de la cabecera. No se
        # reemplazaba: el total de la compra se calculaba antes de guardar sus lineas y quedaba en 0.
        comprension = (
            re.compile(
                rf"\[(\w+) for \1 in (?:uow\.\w+\.listar\(\)|session\.scalars\(select\({re.escape(clase)}\)\)\.all\(\)) "
                rf"if \1\.{re.escape(clave)} == {re.escape(cabecera)}\]"
            )
            if clave else None
        )

        def lee_sus_lineas(texto: str) -> bool:
            return f"select({clase})" in texto or bool(comprension and comprension.search(texto))

        textos = [f"{a['valor']} {a.get('condicion') or ''}" for a in plan.asignaciones]
        textos += [c["valor"] for c in plan.alta.get("campos", [])]
        if not any(lee_sus_lineas(t) for t in textos):
            return
        valores = [c["valor"] for c in linea["campos"] if c["columna"] != clave] + [
            o["valor"] for o in linea.get("opcionales", [])
        ]
        if clave is None or not all(re.fullmatch(r"elemento\.get\('\w+'\)", v) for v in valores):
            raise NoTraducible("la cabecera calcula sobre sus lineas con valores que no salen de la entrada")
        argumentos = [f"{c['columna']}={c['valor']}" for c in linea["campos"] if c["columna"] != clave]
        argumentos += [f"{o['columna']}={o['valor']}" for o in linea.get("opcionales", [])]
        consulta = f"session.scalars(select({clase}).filter_by({clave}={cabecera})).all()"
        en_memoria = f"[{clase}({', '.join(argumentos)}) for elemento in {plan.detalle['entrada']}]"
        def en_memoria_de(texto: str) -> str:
            texto = texto.replace(consulta, en_memoria)
            return comprension.sub(lambda _: en_memoria, texto) if comprension else texto

        for asignacion in plan.asignaciones:
            for clave_texto in ("valor", "condicion"):
                if asignacion.get(clave_texto):
                    asignacion[clave_texto] = en_memoria_de(asignacion[clave_texto])
            if lee_sus_lineas(f"{asignacion['valor']} {asignacion.get('condicion') or ''}"):
                raise NoTraducible("la cabecera consulta sus lineas de una forma que no se calcula antes de crearlas")
        for campo in plan.alta.get("campos", []):
            campo["valor"] = en_memoria_de(campo["valor"])
            if lee_sus_lineas(campo["valor"]):
                raise NoTraducible("la cabecera consulta sus lineas de una forma que no se calcula antes de crearlas")

    def _persistir_alta_antes_de_leerla(self, plan: Plan) -> None:
        """En un alta, `E.allInstances()` de una postcondicion incluye la fila nueva, por eso se guarda antes de leer."""
        assert plan.alta is not None
        primera = next(
            (i for i, a in enumerate(plan.asignaciones) if _lee_la_tabla(a, plan.alta)), None
        )
        if primera is None:
            return
        plan.asignaciones[primera]["persistir_alta_antes"] = True
        plan.alta["primero"] = True
        # En la hexagonal la entidad persistida es otra instancia: lo que se le asigne
        # despues se guarda con `actualizar`.
        plan.alta["modificada_despues"] = any(
            a["destino"].startswith(f"{plan.alta['variable']}.") for a in plan.asignaciones[primera:]
        )

    def _normalizaciones(self) -> list[dict[str, str]]:
        """En un alta, una entrada opcional que no llega toma el valor inicial de su atributo."""
        if self.naturaleza is not Naturaleza.CREACION:
            return []
        entidad = next((e for e in self.pim.get("entidades", []) if e["identificador"] == self.entidad), {})
        iniciales = {a["nombre"]: a for a in entidad.get("atributos", []) if a.get("valor_inicial") not in (None, "")}
        normalizaciones = []
        for nombre, entrada in self.entradas.items():
            if entrada.get("obligatorio", True) or nombre not in iniciales:
                continue
            valor = _literal_inicial(iniciales[nombre])
            if valor is not None:
                if valor.startswith("Decimal("):
                    self.traductor.usa_decimal = True
                normalizaciones.append({"variable": nombre, "valor": valor})
        return normalizaciones

    def _nombre_libre(self, base: str) -> str:
        nombre, numero = base, 2
        while nombre in self.enlaces.reservados:
            nombre, numero = f"{base}_{numero}", numero + 1
        self.enlaces.reservados.add(nombre)
        return nombre

    def _es_informe_global(self) -> bool:
        """Un informe sobre todas las instancias (C7, P5): sus condiciones no nombran `self`."""
        if self.naturaleza not in (Naturaleza.CONSULTA, Naturaleza.ACCION) or not self.operacion.get("resultado"):
            return False
        if self.operacion.get("salida_es_coleccion"):
            return False
        # Recibe la clave de su propia instancia (`movement_id`): actua sobre ella aunque las
        # condiciones la nombren por `E.allInstances()->any(m | m = movement_id)` y no por
        # `self` (M5b3, complejo c1: los campos que son columnas salian sin variable).
        entidad = next(e for e in self.pim.get("entidades", []) if e["identificador"] == self.entidad)
        clave = _clave_de_instancia(self.operacion, entidad)
        if clave is not None and str(self.entradas[clave].get("tipo_logico")) in ("referencia", "entero"):
            return False
        for condicion in self.operacion.get("precondiciones", []) + self.operacion.get("postcondiciones", []):
            if any(isinstance(n, Variable) and n.nombre == "self" for n in _recorrer(self._arbol(condicion["ocl"]))):
                return False
        return True

    def _clave(self) -> str:
        """La entrada que identifica la instancia: la misma que la ruta pone en la URL."""
        entidad = next(e for e in self.pim.get("entidades", []) if e["identificador"] == self.entidad)
        clave = _clave_de_instancia(self.operacion, entidad)
        if clave is not None and str(self.entradas[clave].get("tipo_logico")) in ("referencia", "entero"):
            return clave
        natural = self.modelo.naturales.get(self.entidad) or []
        if (
            self.naturaleza is Naturaleza.CONSULTA and clave is not None and natural == [clave]
            and clave in self.modelo.columnas[self.entidad]
        ):
            # M6b: una consulta por el identificador natural (el codigo del producto), que es unico.
            self.columna_natural = clave
            return clave
        # Sin la convencion de nombre, la que las condiciones comparan con la instancia.
        for condicion in self.operacion.get("precondiciones", []) + self.operacion.get("postcondiciones", []):
            for nodo in _recorrer(self._arbol(condicion["ocl"])):
                if (
                    isinstance(nodo, Coleccion)
                    and entidad_de_todas(nodo.origen) == self.entidad
                    and nodo.iterador
                    and nodo.argumento is not None
                ):
                    for atomo in conjuncion(nodo.argumento):
                        if es_igualdad_de_instancia(atomo, nodo.iterador):
                            otro = atomo.derecha if isinstance(atomo.izquierda, Variable) and atomo.izquierda.nombre == nodo.iterador else atomo.izquierda
                            if isinstance(otro, Variable) and otro.nombre in self.entradas:
                                return otro.nombre
        raise NoTraducible(f"no se identifica la instancia de '{self.entidad}' sobre la que actua")

    def _arbol(self, ocl: str) -> Nodo:
        return self.traductor.arbol(ocl) if hasattr(self, "traductor") else Traductor(
            self.modelo, Acceso(self.hexagonal, self.modelo), Enlaces(set()), {}
        ).arbol(ocl)

    # ---- precondiciones ----------------------------------------------------

    def _guardas(self) -> list[dict[str, str]]:
        guardas = []
        for condicion in self.operacion.get("precondiciones", []):
            ocl = condicion["ocl"]
            if self.nuevo is not None and menciona(self._arbol(ocl), "self"):
                raise NoTraducible(f"la precondicion «{condicion['texto']}» habla de la instancia que aun no existe")
            expresion = self.traductor.condicion(ocl)
            if expresion != "True":
                guardas.append({"rechazo": _negar(expresion), "mensaje": repr(condicion["texto"])})
        return guardas

    # ---- postcondiciones ---------------------------------------------------

    def _postcondicion(self, condicion: dict[str, Any]) -> None:
        arbol = self._arbol(condicion["ocl"])
        if self.detalle is not None and self.nuevo is not None:
            arbol = lineas_de_la_cabecera(arbol, self.detalle.entrada, self.detalle.entidad)
        for atomo in conjuncion(arbol):
            if not self._efecto(atomo, None):
                raise NoTraducible(
                    f"la postcondicion «{condicion['texto']}» no describe un efecto que pueda derivarse"
                    f" ({condicion['ocl']})"
                )

    def _efecto(self, nodo: Nodo, condicion: str | None) -> bool:
        """Registra el efecto que hace verdadera la postcondicion; False si no lo hay."""
        if (
            isinstance(nodo, Literal) and nodo.valor is True and condicion is None
            and self.naturaleza is Naturaleza.LISTADO
        ):
            # M6a: un listado cuyo filtro declaran sus entradas (una busqueda 'contiene').
            return True
        if condicion is None and _es_marco(nodo) and _marco_de_la_instancia(nodo, self.entidad):
            # La propia instancia sigue (con sus valores): una eliminacion asi no la borra.
            self.conserva_la_instancia = True
        if condicion is None and (_es_marco(nodo) or self._devuelve_la_instancia(nodo) or self._completitud(nodo)):
            # M6b: condiciones que solo comprueban (que algo no cambia, que se devuelve la
            # instancia, que el listado no omite ninguna): el cuerpo las cumple sin hacer
            # nada y el oraculo las sigue evaluando.
            return True
        if (
            isinstance(nodo, Binaria) and nodo.operador == "implies"
            and all(self._resultado_ya_definido(a) for a in conjuncion(nodo.derecha))
        ):
            # `A implies result.x = 0` con result.x ya definido: un caso de esa definicion (M6b).
            return True
        if (
            self.detalle is not None
            and condicion is None
            and isinstance(nodo, Coleccion)
            and nodo.operacion == "forAll"
            and isinstance(nodo.origen, Variable)
            and nodo.origen.nombre == self.detalle.entrada
            and nodo.iterador
            and nodo.argumento is not None
            and all(self._enlace_a_la_cabecera(a, nodo.iterador) for a in conjuncion(nodo.argumento))
        ):
            # `lines->forAll(l | l.sale = self)`: el alta ya liga cada linea a la cabecera (OE4).
            return True
        if (
            self.detalle is not None
            and condicion is None
            and isinstance(nodo, Coleccion)
            and nodo.operacion == "forAll"
            and isinstance(nodo.origen, Variable)
            and nodo.origen.nombre == self.detalle.entrada
            and nodo.iterador
            and nodo.argumento is not None
        ):
            return self._efectos_por_linea(nodo)
        # A implies (asignaciones): las asignaciones, solo si A.
        if isinstance(nodo, Binaria) and nodo.operador == "implies":
            antecedente = self._traducir_booleano(nodo.izquierda)
            guarda = antecedente if condicion is None else f"({condicion}) and ({antecedente})"
            return all(self._efecto(atomo, guarda) for atomo in conjuncion(nodo.derecha))

        if isinstance(nodo, Coleccion) and entidad_de_todas(nodo.origen) is not None:
            return self._efecto_sobre_todas(nodo, condicion)
        if isinstance(nodo, Unaria) and nodo.operador == "not":
            return condicion is None and self._es_baja(nodo.operando, negada=True)

        if isinstance(nodo, Coleccion) and _es_result(nodo.origen):
            if nodo.operacion == "forAll" and nodo.iterador and nodo.argumento is not None and condicion is None:
                if self.naturaleza is not Naturaleza.LISTADO:
                    return False
                for atomo in conjuncion(nodo.argumento):
                    if self._identidad_de_fila(nodo.iterador, atomo):
                        continue
                    if not self._campo_de_fila(nodo.iterador, atomo):
                        self.filtros_resultado.append((nodo.iterador, atomo))
                return True
            return False

        if isinstance(nodo, Binaria) and nodo.operador == "=":
            if condicion is None and self._son_las_lineas(nodo):
                return True
            for izquierda, derecha in ((nodo.izquierda, nodo.derecha), (nodo.derecha, nodo.izquierda)):
                if isinstance(izquierda, Navegacion) and _es_result(izquierda.origen) and not izquierda.pre:
                    if condicion is not None or self.operacion.get("salida_es_coleccion"):
                        return False
                    self.resultado[izquierda.nombre] = self._valor(derecha).codigo
                    return True
            destino = self._destino(nodo.izquierda)
            if destino is not None:
                self._asignar(destino, nodo.derecha, condicion)
                return True
        return False

    def _identidad_de_fila(self, iterador: str, atomo: Nodo) -> bool:
        """`e.a = e.b * e.c`: una propiedad de cada fila, no un filtro."""
        if not (isinstance(atomo, Binaria) and atomo.operador == "="):
            return False
        columnas = set(self.modelo.columnas[self.entidad])

        def de_la_fila(nodo: Nodo, cuenta: bool) -> bool:
            if isinstance(nodo, Navegacion):
                return (
                    not nodo.pre and isinstance(nodo.origen, Variable) and nodo.origen.nombre == iterador
                    and nodo.nombre in columnas
                )
            if isinstance(nodo, Literal):
                return nodo.tipo == "numero"
            return (
                cuenta and isinstance(nodo, Binaria) and nodo.operador in ("+", "-", "*", "/")
                and de_la_fila(nodo.izquierda, True) and de_la_fila(nodo.derecha, True)
            )

        return any(
            isinstance(lado, Navegacion) and de_la_fila(lado, False)
            and isinstance(otro, Binaria) and de_la_fila(otro, True)
            for lado, otro in ((atomo.izquierda, atomo.derecha), (atomo.derecha, atomo.izquierda))
        )

    def _campo_de_fila(self, iterador: str, atomo: Nodo) -> bool:
        """`r.campo = expresion` con `campo` de la salida: un valor por fila, no un filtro (P5)."""
        if not (isinstance(atomo, Binaria) and atomo.operador == "="):
            return False
        salida = set((self.ruta or {}).get("esquema_salida", []))
        columnas = set(self.modelo.columnas[self.entidad])
        for lado, otro in ((atomo.izquierda, atomo.derecha), (atomo.derecha, atomo.izquierda)):
            if (
                isinstance(lado, Navegacion) and not lado.pre and isinstance(lado.origen, Variable)
                and lado.origen.nombre == iterador and lado.nombre in salida and lado.nombre not in columnas
                and lado.nombre not in self.campos_fila
            ):
                marca = len(self.traductor._nulables)
                valor = self.traductor._con_variable(iterador, "elemento", Obj(self.entidad), otro, bucle=True)
                nulos = sorted({n for n in self.traductor._nulables[marca:] if n.startswith("elemento.")})
                self.campos_fila[lado.nombre] = (
                    f"({valor.codigo}) if {' and '.join(f'{n} is not None' for n in nulos)} else None"
                    if nulos else valor.codigo
                )
                return True
        return False

    def _son_las_lineas(self, nodo: Binaria) -> bool:
        """`self.sale_line = lines`: la cabecera queda con las lineas recibidas, que se crean."""
        if self.detalle is None or self.nuevo is None:
            return False
        rol = self.detalle.entidad
        if self.modelo.roles.get((self.entidad, rol)) is not True:
            return False
        for lado, otro in ((nodo.izquierda, nodo.derecha), (nodo.derecha, nodo.izquierda)):
            # `self.sale_line->size() = lines->size()`: tantas lineas como las recibidas (M5b, kardex c1).
            if (
                isinstance(lado, Coleccion) and lado.operacion == "size"
                and isinstance(otro, Coleccion) and otro.operacion == "size"
            ):
                lado, otro = lado.origen, otro.origen
            if (
                isinstance(lado, Navegacion)
                and not lado.pre
                and lado.nombre == rol
                and isinstance(lado.origen, Variable)
                and lado.origen.nombre == "self"
                and isinstance(otro, Variable)
                and otro.nombre == self.detalle.entrada
            ):
                return True
        return False

    def _efecto_sobre_todas(self, nodo: Coleccion, condicion: str | None) -> bool:
        entidad = entidad_de_todas(nodo.origen)
        if condicion is None and self._es_baja(nodo, negada=False):
            return True
        if nodo.operacion != "exists" or not nodo.iterador or nodo.argumento is None:
            return False
        atomos = conjuncion(nodo.argumento)
        clave = next((a for a in atomos if es_igualdad_de_instancia(a, nodo.iterador)), None)
        if clave is not None and len(atomos) == 1 and not (self.borrar and entidad == self.entidad):
            # `E.allInstances()->exists(e | e = x)`: solo reafirma que la instancia existe.
            self.traductor.nombradas |= {
                n.nombre for n in _recorrer(clave) if isinstance(n, Variable) and n.nombre in self.entradas
            }
            return True
        if entidad != self.entidad:
            if clave is None and self.naturaleza is not Naturaleza.CONSULTA and self.naturaleza is not Naturaleza.LISTADO:
                # M6a: la operacion deja creada una fila de otra entidad (el movimiento de un ajuste).
                alta = self._alta_de_otra(nodo, condicion, en_linea=False)
                if alta is None:
                    return False
                self.altas_otras.append(alta)
                return True
            return False
        if clave is not None:
            # La instancia existe (y, si hay mas terminos, con esos valores).
            if self.objetivo is None or not self._es_la_clave(clave, nodo.iterador):
                return False
            resto = [a for a in atomos if a is not clave]
            return all(self._asignacion_del_iterador(a, nodo.iterador, self.objetivo.variable, condicion) for a in resto)
        # En un alta: la instancia nueva existe con esos valores.
        if self.nuevo is None:
            return False
        return all(self._asignacion_del_iterador(a, nodo.iterador, self.nuevo, condicion) for a in atomos)

    def _enlace_a_la_cabecera(self, nodo: Nodo, iterador: str) -> bool:
        """`l.sale = self` dentro del recorrido de las lineas del alta de `sale`."""
        if not (isinstance(nodo, Binaria) and nodo.operador == "="):
            return False
        for a, b in ((nodo.izquierda, nodo.derecha), (nodo.derecha, nodo.izquierda)):
            if (
                isinstance(a, Navegacion) and not a.pre and a.nombre == self.entidad
                and isinstance(a.origen, Variable) and a.origen.nombre == iterador
                and isinstance(b, Variable) and b.nombre == "self"
            ):
                return True
        return False

    def _devuelve_la_instancia(self, nodo: Nodo) -> bool:
        """`result = E.allInstances()->any(e | e = clave)` (o por su identificador natural) en una consulta."""
        if self.naturaleza is not Naturaleza.CONSULTA or self.objetivo is None or self.operacion.get("resultado"):
            return False
        if not (isinstance(nodo, Binaria) and nodo.operador == "="):
            return False
        for lado, otro in ((nodo.izquierda, nodo.derecha), (nodo.derecha, nodo.izquierda)):
            # En una consulta `self` es la instancia pedida: `self = E.allInstances()->any(e | e = clave)`
            # dice lo mismo que `result = self` (corrida 2 del OE4).
            if not (isinstance(lado, Variable) and lado.nombre in ("result", "self")):
                continue
            if isinstance(otro, Variable) and otro.nombre in ("self", "result") and otro.nombre != lado.nombre:
                return True
            if not (
                isinstance(otro, Coleccion) and otro.operacion == "any" and otro.iterador
                and otro.argumento is not None and entidad_de_todas(otro.origen) == self.entidad
            ):
                return False
            atomos = conjuncion(otro.argumento)
            if len(atomos) != 1 or not isinstance(atomos[0], Binaria) or atomos[0].operador != "=":
                return False
            atomo = atomos[0]
            if es_igualdad_de_instancia(atomo, otro.iterador):
                return self._es_la_clave(atomo, otro.iterador)
            for a, b in ((atomo.izquierda, atomo.derecha), (atomo.derecha, atomo.izquierda)):
                if (
                    self.columna_natural and isinstance(a, Navegacion) and a.nombre == self.columna_natural
                    and isinstance(a.origen, Variable) and a.origen.nombre == otro.iterador
                    and isinstance(b, Variable) and b.nombre == self.clave
                ):
                    return True
        return False

    def _completitud(self, nodo: Nodo) -> bool:
        """En un listado de E, que no omite ni agrega instancias (`E->forAll(e | A implies result->excludes(e))`)."""
        if self.naturaleza is not Naturaleza.LISTADO or not isinstance(nodo, Coleccion) or nodo.operacion != "forAll":
            return False
        origen = nodo.origen
        if isinstance(origen, Coleccion) and origen.operacion in ("select", "reject"):
            origen = origen.origen
        if entidad_de_todas(origen) != self.entidad or nodo.argumento is None:
            return False
        return any(
            isinstance(n, Coleccion) and n.operacion in ("includes", "excludes", "exists")
            and isinstance(n.origen, Variable) and n.origen.nombre == "result"
            for n in _recorrer(nodo.argumento)
        )

    def _resultado_ya_definido(self, atomo: Nodo) -> bool:
        return (
            isinstance(atomo, Binaria) and atomo.operador == "="
            and any(
                isinstance(lado, Navegacion) and _es_result(lado.origen) and lado.nombre in self.resultado
                for lado in (atomo.izquierda, atomo.derecha)
            )
        )

    def _alta_de_otra(self, nodo: Coleccion, condicion: str | None, en_linea: bool) -> dict[str, Any] | None:
        """La fila de otra entidad que `E.allInstances()->exists(e | e.a = v and ...)` deja creada (M6a)."""
        entidad = entidad_de_todas(nodo.origen)
        if entidad is None or entidad not in self.modelo.tablas or not nodo.iterador or nodo.argumento is None:
            return None
        if self.hexagonal:
            raise NoTraducible(f"crear una fila de '{entidad}' por ahora solo se deriva en el estilo por capas")
        iterador = nodo.iterador
        campos: dict[str, str] = {}
        for atomo in conjuncion(nodo.argumento):
            if not (isinstance(atomo, Binaria) and atomo.operador == "="):
                return None
            for lado, otro in ((atomo.izquierda, atomo.derecha), (atomo.derecha, atomo.izquierda)):
                if navega_iterador(lado, iterador) and not menciona(otro, iterador):
                    break
            else:
                return None
            nombre = lado.nombre  # type: ignore[union-attr]
            columna = self._columna_destino(nombre, entidad)
            if columna is None:
                return None
            expresion = self._valor(otro)
            if columna != nombre:  # un rol: su clave
                codigo = self.traductor._clave(expresion)
            else:
                tipo = self.modelo.tipo_columna(entidad, columna) or "referencia"
                if isinstance(expresion.tipo, Obj) or not isinstance(expresion.tipo, Val):
                    raise NoTraducible(f"a '{entidad}.{columna}' se le asigna algo que no es un valor")
                if expresion.tipo != Val("nulo") and _categoria(expresion.tipo) != _categoria(Val(tipo)):
                    raise NoTraducible(f"a '{entidad}.{columna}' ({tipo}) se le asigna un {expresion.tipo.tipo}")
                codigo = expresion.codigo
            if columna in campos and campos[columna] != codigo:
                raise NoTraducible(f"la fila nueva de '{entidad}' recibe dos valores para '{columna}'")
            campos[columna] = codigo
        # El origen de la fila: la linea que se recorre y el documento que se crea.
        origenes = []
        if en_linea and self.detalle is not None:
            origenes.append((self.detalle.entidad, "linea.id"))
        if self.nuevo is not None:
            origenes.append((self.entidad, f"{self.nuevo}.id"))
        if en_linea:
            # Lo que la linea referencia (el producto de la linea): el lote que nace con un
            # renglon de compra es de ese mismo producto.
            origenes += [(c["entidad"], f"{c['variable']}.id") for c in self.cargas_linea if c["obligatoria"]]
        # Lote del 21-oct: una entrada que referencia a la entidad (`staff_member_id`, quien
        # registra el movimiento). Si su rol es dueno de su registro, la sesion la llena (M6g).
        origenes += [
            (nombre[:-3], nombre) for nombre, entrada in self.entradas.items()
            if nombre.endswith("_id") and str(entrada.get("tipo_logico")) == "referencia"
        ]
        for destino, valor in origenes:
            foranea = self.modelo.foraneas.get((entidad, destino))
            if foranea and foranea not in campos:
                campos[foranea] = valor
                if valor in self.entradas:
                    self.origenes_de_clave.add(valor)
        exigidas = self.modelo.obligatorias[entidad] - {"id"} - self.modelo.con_defecto[entidad]
        faltan = sorted(exigidas - set(campos))
        if faltan:
            raise NoTraducible(f"al crear cada '{entidad}' no se sabe que valor toman {faltan}")
        self.acceso.clases_usadas.add(entidad)
        return {
            "alta": {"clase": self.modelo.clases[entidad], "campos": [{"columna": c, "valor": v} for c, v in campos.items()]},
            "condicion": condicion,
        }

    def _asignacion_del_iterador(self, atomo: Nodo, iterador: str, variable: str, condicion: str | None) -> bool:
        if not (isinstance(atomo, Binaria) and atomo.operador == "="):
            return False
        for lado, otro in ((atomo.izquierda, atomo.derecha), (atomo.derecha, atomo.izquierda)):
            if navega_iterador(lado, iterador) and not menciona(otro, iterador):
                if (
                    variable == self.nuevo
                    and isinstance(otro, Navegacion)
                    and not otro.pre
                    and isinstance(otro.origen, Variable)
                    and otro.origen.nombre == "self"
                    and otro.nombre == lado.nombre  # type: ignore[union-attr]
                ):
                    # `E->exists(e | e.a = self.a)` en un alta: la instancia nueva existe.
                    return True
                columna = self._columna_destino(lado.nombre)  # type: ignore[union-attr]
                if columna is None:
                    return False
                self._asignar((variable, columna, lado.nombre), otro, condicion)  # type: ignore[union-attr]
                return True
        return False

    def _es_la_clave(self, igualdad: Binaria, iterador: str) -> bool:
        otro = igualdad.derecha if isinstance(igualdad.izquierda, Variable) and igualdad.izquierda.nombre == iterador else igualdad.izquierda
        return isinstance(otro, Variable) and otro.nombre == self.clave

    def _es_baja(self, nodo: Nodo, negada: bool) -> bool:
        """`not E.exists(e | e = clave)`, `E.forAll(e | e <> clave)` o `E->excludes(clave | self)`."""
        if self.naturaleza is not Naturaleza.ELIMINACION or self.objetivo is None:
            return False
        if not (isinstance(nodo, Coleccion) and entidad_de_todas(nodo.origen) == self.entidad):
            return False
        if negada and nodo.operacion == "exists" and nodo.iterador and nodo.argumento is not None:
            ok = isinstance(nodo.argumento, Binaria) and es_igualdad_de_instancia(nodo.argumento, nodo.iterador) and self._es_la_clave(nodo.argumento, nodo.iterador)
        elif not negada and nodo.operacion == "forAll" and nodo.iterador and isinstance(nodo.argumento, Binaria):
            argumento = nodo.argumento
            igualdad = Binaria("=", argumento.izquierda, argumento.derecha)
            ok = argumento.operador == "<>" and es_igualdad_de_instancia(igualdad, nodo.iterador) and self._es_la_clave(igualdad, nodo.iterador)
        elif not negada and nodo.operacion == "excludes":
            # `E->excludes(clave)` o `E->excludes(self)`: la instancia que se borra (M5b).
            ok = isinstance(nodo.argumento, Variable) and nodo.argumento.nombre in (self.clave, "self")
        else:
            ok = False
        if ok:
            self.borrar = True
            self.traductor.nombradas.add(self.clave or "")
        return ok

    def _destino(self, nodo: Nodo) -> tuple[str, str, str] | None:
        """(variable, columna, atributo) de `instancia.atributo` como lado izquierdo, o None."""
        if not isinstance(nodo, Navegacion) or nodo.pre:
            return None
        variable = self._instancia(nodo.origen)
        if variable is None:
            return None
        entidad = self._entidad_de_variable(variable)
        columna = self._columna_destino(nodo.nombre, entidad)
        if columna is None:
            return None
        return variable, columna, nodo.nombre

    def _instancia(self, nodo: Nodo) -> str | None:
        """Variable de la instancia que una expresion designa, si se puede modificar."""
        if isinstance(nodo, Variable) and nodo.nombre == "self":
            return self.nuevo or (self.objetivo.variable if self.objetivo else None)
        if isinstance(nodo, Coleccion) and nodo.operacion == "any" and entidad_de_todas(nodo.origen) is not None:
            entidad = entidad_de_todas(nodo.origen)
            if not nodo.iterador or nodo.argumento is None:
                return None
            atomos = conjuncion(nodo.argumento)
            if self.nuevo is not None and entidad == self.entidad:
                # En un alta, `E.allInstances()->any(e | e.a = x)` es la instancia nueva,
                # y sus terminos son tambien valores con que nace.
                if all(self._asignacion_del_iterador(a, nodo.iterador, self.nuevo, None) for a in atomos):
                    return self.nuevo
                return None
            if len(atomos) == 1 and es_igualdad_de_instancia(atomos[0], nodo.iterador):
                expresion = self.traductor.traducir(nodo)
                enlace = next((e for e in self.enlaces.lista if e.variable == expresion.codigo), None)
                if enlace is not None:
                    enlace.exigida = True
                    return enlace.variable
            relacionada = self._instancia_por_rol(nodo, entidad, atomos)
            if relacionada is not None:
                return relacionada
            return None
        if isinstance(nodo, Navegacion) and not nodo.pre and self.nuevo is None:
            # self.rol.atributo: la instancia relacionada, si la clave foranea es obligatoria.
            base = self._instancia(nodo.origen)
            if base is None:
                return None
            entidad = self._entidad_de_variable(base)
            columna = self.modelo.foraneas.get((entidad, nodo.nombre))
            if self.modelo.roles.get((entidad, nodo.nombre)) is not False or columna is None:
                return None
            if columna not in self.modelo.obligatorias.get(entidad, set()):
                return None
            return self.enlaces.obtener(nodo.nombre, f"{base}.{columna}", exigida=True).variable
        return None

    def _instancia_por_rol(self, nodo: Coleccion, entidad: str, atomos: list[Nodo]) -> str | None:
        """`product.allInstances()->any(p | p = linea.product)`: la fila que otra instancia referencia.

        Corrida 2 del OE4: la devolucion sube la existencia del producto de la linea devuelta;
        sin esto el cuerpo quedaba para el LLM, que omitio el tope acumulado del PIM.
        """
        if len(atomos) != 1 or not isinstance(atomos[0], Binaria) or atomos[0].operador != "=":
            return None
        for a, b in ((atomos[0].izquierda, atomos[0].derecha), (atomos[0].derecha, atomos[0].izquierda)):
            if not (
                isinstance(a, Variable) and a.nombre == nodo.iterador
                and isinstance(b, Navegacion) and not b.pre and b.nombre == entidad
            ):
                continue
            base = self._instancia(b.origen)
            if base is None or base == self.nuevo:
                return None
            entidad_base = self._entidad_de_variable(base)
            columna = self.modelo.foraneas.get((entidad_base, b.nombre))
            if (
                self.modelo.roles.get((entidad_base, b.nombre)) is not False or columna is None
                or columna not in self.modelo.obligatorias.get(entidad_base, set())
            ):
                return None
            return self.enlaces.obtener(b.nombre, f"{base}.{columna}", exigida=True).variable
        return None

    def _entidad_de_variable(self, variable: str) -> str:
        if variable == self.nuevo:
            return self.entidad
        return next(e.entidad for e in self.enlaces.lista if e.variable == variable)

    def _columna_destino(self, nombre: str, entidad: str | None = None) -> str | None:
        entidad = entidad or self.entidad
        if nombre in self.modelo.atributos.get(entidad, {}):
            return nombre
        if self.modelo.roles.get((entidad, nombre)) is False:
            return self.modelo.foraneas.get((entidad, nombre))
        return None

    def _asignar(self, destino: tuple[str, str, str], valor: Nodo, condicion: str | None) -> None:
        variable, columna, atributo = destino
        entidad = self._entidad_de_variable(variable)
        expresion = self._valor(valor)
        tipo = self.modelo.tipo_columna(entidad, columna) or "referencia"
        if columna != atributo:  # un rol: se asigna la clave
            codigo = self.traductor._clave(expresion)
        else:
            if isinstance(expresion.tipo, Obj) or not isinstance(expresion.tipo, Val):
                raise NoTraducible(f"a '{entidad}.{columna}' se le asigna algo que no es un valor")
            if expresion.tipo != Val("nulo") and _categoria(expresion.tipo) != _categoria(Val(tipo)):
                raise NoTraducible(
                    f"a '{entidad}.{columna}' ({tipo}) se le asigna un {expresion.tipo.tipo}"
                )
            codigo = expresion.codigo
        lee = {
            n.nombre for n in _recorrer(valor)
            if isinstance(n, Navegacion) and not n.pre and self._instancia_silenciosa(n.origen) == variable
        }
        if columna in lee:
            raise NoTraducible(
                f"'{entidad}.{columna}' se define en funcion de si misma; usa '@pre' para el valor anterior"
            )
        for previa in self.asignaciones:
            if previa.variable == variable and previa.columna == columna and previa.valor != codigo:
                # M2: `tipo = 'entrada' implies stock = stock@pre + q` y `tipo = 'salida'
                # implies stock = stock@pre - q` dan dos valores, cada uno bajo su
                # condicion: son ramas, no una contradiccion. Sin condicion en alguna de
                # las dos, si lo es.
                if previa.condicion is None or condicion is None or previa.condicion == condicion:
                    raise NoTraducible(f"las postcondiciones dan dos valores a '{entidad}.{columna}'")
        if any(
            a.variable == variable and a.columna == columna and a.valor == codigo and a.condicion == condicion
            for a in self.asignaciones
        ):
            return
        self.asignaciones.append(Asignacion(variable, columna, codigo, condicion, lee))

    def _instancia_silenciosa(self, nodo: Nodo) -> str | None:
        if isinstance(nodo, Variable) and nodo.nombre == "self":
            return self.nuevo or (self.objetivo.variable if self.objetivo else None)
        return None

    def _valor(self, nodo: Nodo) -> Expr:
        self.traductor._no_nulos = []
        expresion = self.traductor.traducir(nodo)
        self._exigir_enlaces()
        return expresion

    def _traducir_booleano(self, nodo: Nodo) -> str:
        self.traductor._no_nulos = []
        expresion = self.traductor.traducir(nodo)
        if expresion.tipo != Val("booleano"):
            raise NoTraducible(f"'{expresion.codigo}' no es una condicion")
        self._exigir_enlaces()
        return expresion.codigo

    def _exigir_enlaces(self) -> None:
        """Un valor que lee una instancia cargada exige que exista: se comprueba al cargarla."""
        for variable in self.traductor._no_nulos:
            for enlace in self.enlaces.lista:
                if enlace.variable == variable:
                    enlace.exigida = True

    # ---- lo que implica la naturaleza --------------------------------------

    def _efectos_de_la_naturaleza(self) -> None:
        columnas = set(self.modelo.columnas[self.entidad]) - {"id"}
        if self.naturaleza in (Naturaleza.CONSULTA, Naturaleza.LISTADO):
            if self.asignaciones or self.borrar:
                raise NoTraducible("una consulta no puede modificar datos y sus postcondiciones lo piden")
            return
        if self.naturaleza is Naturaleza.CREACION:
            asignadas = {a.columna for a in self.asignaciones}
            for nombre in self.entradas:
                if nombre in columnas and nombre not in asignadas:
                    self.asignaciones.append(Asignacion(self.nuevo or "", nombre, nombre))
            exigidas = self.modelo.obligatorias[self.entidad] - {"id"} - self.modelo.con_defecto[self.entidad]
            faltan = sorted(exigidas - {a.columna for a in self.asignaciones})
            if faltan:
                raise NoTraducible(f"al crear '{self.entidad}' no se sabe que valor toman {faltan}")
            return
        if self.naturaleza is Naturaleza.ACTUALIZACION and self.objetivo is not None:
            asignadas = {(a.variable, a.columna) for a in self.asignaciones}
            for nombre, entrada in self.entradas.items():
                if nombre == self.clave or nombre not in columnas:
                    continue
                if (self.objetivo.variable, nombre) in asignadas:
                    continue
                opcional = not entrada.get("obligatorio", True)
                self.asignaciones.append(
                    Asignacion(self.objetivo.variable, nombre, nombre, f"{nombre} is not None" if opcional else None)
                )
        if self.naturaleza is Naturaleza.ELIMINACION and not self.asignaciones and not self.conserva_la_instancia:
            # "La borra o la anula": sin un estado que fijar, la borra.
            self.borrar = True

    def _entradas_usadas(self) -> None:
        usadas = set(self.traductor.nombradas) | {a.valor for a in self.asignaciones} | {self.clave} | self.origenes_de_clave
        if self.detalle is not None:
            usadas.add(self.detalle.entrada)
        if self.naturaleza is Naturaleza.LISTADO:
            usadas |= {n for n in self.entradas if n in self.modelo.columnas[self.entidad]}
        sobrantes = sorted(set(self.entradas) - usadas)
        if sobrantes:
            raise NoTraducible(
                f"las entradas {sobrantes} no aparecen en ninguna condicion ni corresponden a un atributo"
            )

    # ---- plan --------------------------------------------------------------

    def _plan(self, guardas: list[dict[str, str]]) -> Plan:
        op = self.operacion
        # Plantilla: lo que hace la operacion se sigue de su naturaleza (las entradas van
        # a sus columnas homonimas). OCL: algun efecto o resultado sale de una postcondicion.
        def homonima(a: Asignacion) -> bool:
            return a.valor == a.columna and a.columna in self.entradas and a.condicion in (None, f"{a.columna} is not None")

        compilada = (
            self.naturaleza not in CRUD
            or bool(self.resultado or self.filtros_resultado or self.campos_fila)
            or not all(homonima(a) for a in self.asignaciones)
        )
        origen = (OrigenCuerpo.OCL if compilada else OrigenCuerpo.PLANTILLA).value
        plan = Plan(
            identificador=op["identificador"],
            nombre=op["nombre"],
            descripcion=op.get("descripcion", ""),
            firma=firma_operacion(op, self.estilo),
            naturaleza=self.naturaleza,
            origen=origen,
            entidad=self.entidad,
            tabla=self.modelo.tablas[self.entidad],
            clase=self.modelo.clases[self.entidad],
            guardas=guardas,
        )
        # El filtro del listado puede nombrar una instancia que hay que cargar (`b.product =
        # product.allInstances()->any(p | p = product_id)`): se traduce antes de fijar las
        # cargas y los previos, o el cuerpo usaria una variable que nunca asigna (R3d, farmacia OP-10).
        listado = self._listado() if self.naturaleza is Naturaleza.LISTADO else None
        plan.cargas = []
        for enlace in self.enlaces.lista:
            codigo = (
                self.acceso.obtener_por(enlace.entidad, enlace.columna, enlace.clave)
                if enlace.columna else self.acceso.obtener(enlace.entidad, enlace.clave)
            )
            entrada = self.entradas.get(enlace.clave)
            opcional = entrada is not None and not entrada.get("obligatorio", True)
            if opcional:
                # Una referencia opcional que no llega no carga nada, y no exige que exista
                # (M5b, medio c1: la factura a consumidor final, sin cliente, se rechazaba).
                codigo = f"{codigo} if {enlace.clave} is not None else None"
            plan.cargas.append({
                "variable": enlace.variable,
                "codigo": codigo,
                "opcional": enlace.clave if opcional else None,
                "mensaje": (
                    f'f"No existe {enlace.entidad} con identificador {{{enlace.clave}}}."'
                    if enlace.exigida else None
                ),
            })
        plan.previos = [{"variable": v, "codigo": c} for v, c in self.traductor.previos.items()]

        ordenadas = _en_orden(self.asignaciones)
        if self.nuevo is not None:
            iniciales = [a for a in ordenadas if a.variable == self.nuevo and not a.lee and a.condicion is None]
            plan.alta = {
                "variable": self.nuevo,
                "clase": self.modelo.clases[self.entidad],
                "tabla": self.modelo.tablas[self.entidad],
                "campos": [{"columna": a.columna, "valor": a.valor} for a in iniciales],
                "primero": False,
                "modificada_despues": False,
            }
            ordenadas = [a for a in ordenadas if a not in iniciales]
        plan.asignaciones = [
            {"destino": f"{a.variable}.{a.columna}", "valor": a.valor, "condicion": a.condicion,
             "persistir_alta_antes": False}
            for a in ordenadas
        ]
        if plan.alta is not None:
            self._persistir_alta_antes_de_leerla(plan)
        modificadas = dict.fromkeys(a.variable for a in ordenadas if a.variable != self.nuevo)
        plan.modificadas = [
            {"variable": v, "tabla": self.modelo.tablas[self._entidad_de_variable(v)]} for v in modificadas
        ]
        if self.borrar and self.objetivo is not None:
            plan.borrar = self.objetivo.variable

        plan.normalizaciones = self._normalizaciones()
        if self.detalle is not None:
            plan.detalle = self._plan_detalle()
            self._lineas_desde_la_entrada(plan)
        plan.altas_otras = self.altas_otras
        plan.retorno = self._retorno()
        if listado is not None:
            plan.listado = listado
        plan.imports = self._imports()
        return plan

    def _retorno(self) -> dict[str, Any]:
        salida = list((self.ruta or {}).get("esquema_salida", []))
        coleccion = bool(self.operacion.get("salida_es_coleccion"))
        if coleccion != (self.naturaleza is Naturaleza.LISTADO):
            raise NoTraducible(
                "devuelve varios elementos sin ser un listado" if coleccion else "un listado que devuelve un solo elemento"
            )
        variable = "elemento" if coleccion else (self.nuevo or (self.objetivo.variable if self.objetivo else ""))
        columnas = self.modelo.columnas[self.entidad]
        detalles = {d["campo"]: d for d in (self.ruta or {}).get("detalles", [])}
        campos = []
        for campo in salida:
            if campo in detalles and variable:
                # Las lineas de la cabecera, con todas sus columnas (F10, OE4).
                detalle = detalles[campo]
                filas = self.acceso.listar(detalle["entidad"], {detalle["foranea"]: f"{variable}.id"})
                columnas_linea = self.modelo.columnas[detalle["entidad"]]
                fila = "{" + ", ".join(f'"{c}": x.{c}' for c in columnas_linea) + "}"
                campos.append({"nombre": campo, "valor": f"[{fila} for x in {filas}]"})
            elif campo in self.resultado:
                campos.append({"nombre": campo, "valor": self.resultado[campo]})
            elif campo in self.campos_fila:
                campos.append({"nombre": campo, "valor": self.campos_fila[campo]})
            elif campo in columnas and variable:
                campos.append({"nombre": campo, "valor": f"{variable}.{campo}"})
            elif campo == f"{self.entidad}_id" and variable:
                campos.append({"nombre": campo, "valor": f"{variable}.id"})
            elif variable and (compuesto := self._campo_compuesto(campo, variable)) is not None:
                campos.append({"nombre": campo, "valor": compuesto})
            else:
                raise NoTraducible(
                    f"el campo de resultado '{campo}' no se define en ninguna postcondicion (result.{campo} = ...)"
                )
        return {"coleccion": coleccion, "variable": variable, "campos": campos}

    def _campo_compuesto(self, campo: str, variable: str) -> str | None:
        """Un campo de salida con el nombre de un atributo propio o de un rol (C7, P5)."""
        columnas = self.modelo.columnas[self.entidad]
        if campo.startswith(f"{self.entidad}_") and campo[len(self.entidad) + 1:] in columnas:
            return f"{variable}.{campo[len(self.entidad) + 1:]}"
        for (origen, rol), foranea in self.modelo.foraneas.items():
            if origen != self.entidad or rol not in self.modelo.tablas or not campo.startswith(f"{rol}_"):
                continue
            atributo = next(
                (a for a in (campo[len(rol) + 1:], campo) if a in self.modelo.columnas[rol] or a == "id"), None
            )
            if atributo is not None:
                return f"getattr({self.acceso.obtener(rol, f'{variable}.{foranea}')}, {atributo!r}, None)"
        # Sin prefijo: el atributo de la unica entidad relacionada que lo tiene.
        candidatos = [
            (rol, foranea) for (origen, rol), foranea in self.modelo.foraneas.items()
            if origen == self.entidad and rol in self.modelo.tablas and campo in self.modelo.columnas[rol]
        ]
        if len(candidatos) == 1:
            rol, foranea = candidatos[0]
            return f"getattr({self.acceso.obtener(rol, f'{variable}.{foranea}')}, {campo!r}, None)"
        return None

    def _listado(self) -> dict[str, Any]:
        columnas = self.modelo.columnas[self.entidad]
        contiene = {
            nombre for nombre, entrada in self.entradas.items()
            if nombre in columnas and entrada.get("coincidencia") == "contiene"
        }
        filtros = [
            {
                "columna": nombre,
                "valor": nombre,
                "opcional": not entrada.get("obligatorio", True),
            }
            for nombre, entrada in self.entradas.items()
            if nombre in columnas and nombre not in contiene
        ]
        # M6a: una busqueda por parte del texto, sin distinguir mayusculas; vacia, no filtra.
        condiciones = [
            f"({nombre} is None or {nombre}.casefold() in (elemento.{nombre} or '').casefold())"
            for nombre in sorted(contiene)
        ]
        for iterador, argumento in self.filtros_resultado:
            expresion = self.traductor._con_variable(iterador, "elemento", Obj(self.entidad), argumento)
            if expresion.tipo != Val("booleano"):
                raise NoTraducible("el filtro del listado no es una condicion")
            if expresion.codigo != "True":
                # Una postcondicion que siempre se cumple (que cada elemento sea el mismo
                # de la tabla) no filtra nada.
                condiciones.append(expresion.codigo)
        fijos = {f["columna"]: f["valor"] for f in filtros if not f["opcional"]}
        con_opcionales = any(f["opcional"] for f in filtros)
        if con_opcionales:
            consulta = (
                f"uow.{self.modelo.tablas[self.entidad]}.listar(**filtros)"
                if self.hexagonal
                else f"session.scalars(select({self.modelo.clases[self.entidad]}).filter_by(**filtros)).all()"
            )
            if not self.hexagonal:
                self.acceso.usa_select = True
                self.acceso.clases_usadas.add(self.entidad)
        else:
            consulta = self.acceso.listar(self.entidad, fijos)
        return {
            "consulta": consulta,
            "filtros": filtros if con_opcionales else [],
            "condicion": " and ".join(f"({c})" if len(condiciones) > 1 else c for c in condiciones) or None,
        }

    def _imports(self) -> list[str]:
        lineas: list[str] = []
        if self.traductor.usa_ahora:
            lineas.append("from datetime import datetime")
        if self.traductor.usa_decimal:
            lineas.append("from decimal import Decimal")
        if self.acceso.usa_select:
            lineas.append("from sqlalchemy import select")
        if not self.hexagonal:
            for entidad in sorted(self.acceso.clases_usadas | ({self.entidad} if self.nuevo else set())):
                lineas.append(
                    f"from {self.disposicion.paquete_orm}.{self.modelo.modulos[entidad]} import {self.modelo.clases[entidad]}"
                )
        elif self.nuevo:
            lineas.append(
                f"from {self.disposicion.paquete_entidades}.{self.modelo.modulos[self.entidad]} import {self.modelo.clases[self.entidad]}"
            )
            if self.detalle is not None and self.detalle.entidad != self.entidad:
                lineas.append(
                    f"from {self.disposicion.paquete_entidades}.{self.modelo.modulos[self.detalle.entidad]} "
                    f"import {self.modelo.clases[self.detalle.entidad]}"
                )
        return lineas


_SIN_CONDICION = re.compile(
    r"^\s*(no\s+(hay|tiene|requiere|existen?)|ninguna|sin)\b.*\b(condici|precondici|restricci|requisit)",
    re.IGNORECASE,
)


def _lee_la_tabla(asignacion: dict[str, Any], alta: dict[str, Any]) -> bool:
    """Si la asignacion consulta la tabla de la entidad que se esta creando."""
    consultas = (f"select({alta['clase']})", f"uow.{alta['tabla']}.listar(")
    texto = f"{asignacion.get('valor') or ''} {asignacion.get('condicion') or ''}"
    return any(consulta in texto for consulta in consultas)


def _sin_condicion(condicion: Any) -> bool:
    """Una precondicion sin OCL que solo dice que no hay precondiciones (M2)."""
    if isinstance(condicion, str):
        texto, ocl = condicion, None
    else:
        texto, ocl = str(condicion.get("texto") or ""), condicion.get("ocl")
    if (ocl or "").strip() and (ocl or "").strip().lower() != "true":
        return False
    if (ocl or "").strip().lower() == "true":
        return True
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    return bool(_SIN_CONDICION.search(sin_tildes))


def _en_orden(asignaciones: list[Asignacion]) -> list[Asignacion]:
    """Orden en que una asignacion que lee otra columna de la instancia va despues de ella."""
    pendientes = list(asignaciones)
    ordenadas: list[Asignacion] = []
    while pendientes:
        listas = [
            a for a in pendientes
            if not any(o is not a and o.variable == a.variable and o.columna in a.lee for o in pendientes)
        ]
        if not listas:
            raise NoTraducible("las postcondiciones se definen unas en funcion de otras en ciclo")
        ordenadas.extend(listas)
        pendientes = [a for a in pendientes if a not in listas]
    return ordenadas


def _literal_inicial(atributo: dict[str, Any]) -> str | None:
    """El valor inicial de un atributo como literal de Python, si es un escalar simple."""
    valor = str(atributo.get("valor_inicial")).strip()
    tipo = str(atributo.get("tipo_logico"))
    try:
        if tipo == "decimal":
            return f'Decimal("{Decimal(valor)}")'
        if tipo == "entero":
            return str(int(valor))
    except (ArithmeticError, ValueError):
        return None
    if tipo == "booleano" and valor.lower() in ("true", "false", "verdadero", "falso"):
        return "True" if valor.lower() in ("true", "verdadero") else "False"
    if tipo in ("texto", "enumeracion"):
        return repr(valor)
    return None


def _negar(condicion: str) -> str:
    """La condicion de rechazo de una guarda, legible: `x is None` y no `not (x is not None)`."""
    import re

    simple = re.fullmatch(r"([\w.]+) is (not )?None", condicion)
    if simple:
        return f"{simple.group(1)} is {'' if simple.group(2) else 'not '}None"
    return f"not ({condicion})"


def _es_marco(nodo: Nodo) -> bool:
    """`x.a = x.a@pre` (o `E->forAll(e | e.a = e.a@pre and ...)`): algo que la operacion no cambia (M6b)."""
    if isinstance(nodo, Coleccion) and nodo.operacion == "forAll" and nodo.argumento is not None:
        return all(_es_marco(a) for a in conjuncion(nodo.argumento))
    if not (isinstance(nodo, Binaria) and nodo.operador == "="):
        return False
    a, b = nodo.izquierda, nodo.derecha
    return (
        isinstance(a, Navegacion) and isinstance(b, Navegacion) and a.nombre == b.nombre
        and a.pre != b.pre and a.origen == b.origen
    )


def _marco_de_la_instancia(nodo: Nodo, entidad: str) -> bool:
    """Si la condicion de marco habla de la propia instancia (`self.a = self.a@pre`)."""
    if isinstance(nodo, Coleccion):
        return entidad_de_todas(nodo.origen) == entidad
    return isinstance(nodo, Binaria) and isinstance(nodo.izquierda, Navegacion) and nodo.izquierda.origen == Variable("self")


def _es_result(nodo: Nodo) -> bool:
    return isinstance(nodo, Variable) and nodo.nombre == "result"


def _recorrer(nodo: Nodo | None) -> list[Nodo]:
    if nodo is None:
        return []
    hijos = [getattr(nodo, a, None) for a in ("origen", "izquierda", "derecha", "operando", "argumento")]
    return [nodo] + [n for h in hijos if isinstance(h, Nodo) for n in _recorrer(h)]


# --------------------------------------------------------------------------
# Renderizado
# --------------------------------------------------------------------------


def _renderizar(plan: Plan, estilo: str) -> dict[str, Any]:
    """El cuerpo con la forma de los del agente: `{origen_pim, codigo, imports, origen}`."""
    from services.m2t_service import entorno_de_estilo

    entorno = entorno_de_estilo(estilo)
    codigo = entorno.get_template("app/services/cuerpo.py.jinja2").render(plan=plan, Naturaleza=Naturaleza)
    return {
        "origen_pim": plan.identificador,
        "codigo": codigo.strip("\n") + "\n",
        "imports": plan.imports,
        "origen": OrigenCuerpo(plan.origen).value,
    }
