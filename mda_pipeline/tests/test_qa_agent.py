"""Pruebas de la Macro-QA que no necesitan Docker."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from agents.qa_agent import (
    atribuir_fallo,
    ejecutar_macro_qa,
    planificar_sondas,
    sondear,
    valor_sintetico,
)
from schemas.layers.docker import (
    Atribucion,
    ClasificacionSonda,
    DockerReport,
    NombreEtapa,
    ResultadoSonda,
    Veredicto,
    clasificar_codigo,
    metricas_de,
    motivo_de_rechazo,
)
from services.docker_service import ResultadoComando
from tests.fixtures.artefactos import code_valido, pim_valido, psm_valido

# --------------------------------------------------------------------------
# Planificacion de las sondas
# --------------------------------------------------------------------------


def test_hay_una_sonda_por_ruta_del_psm() -> None:
    sondas = planificar_sondas(psm_valido(), pim_valido())

    assert {(s.metodo, s.ruta) for s in sondas} == {
        (r["metodo"], r["ruta"]) for r in psm_valido()["rutas"]
    }


def test_las_escrituras_van_antes_que_las_lecturas_y_el_borrado_al_final() -> None:
    """Un GET antes del POST que crea el dato mediria el orden, no el codigo."""
    metodos = [s.metodo for s in planificar_sondas(psm_valido(), pim_valido())]

    assert metodos == ["POST", "GET", "DELETE"]


def test_el_cuerpo_usa_los_tipos_del_esquema_generado() -> None:
    """La sonda envia lo que el esquema Pydantic generado espera recibir."""
    sondas = {s.ruta: s for s in planificar_sondas(psm_valido(), pim_valido())}

    venta = sondas["/sales"].cuerpo({})
    # Las lineas son objetos; la FK opcional sin cliente viaja nula.
    assert venta == {
        "product_lines": [{"name": "sonda-1", "unit_price": "10.00", "stock_quantity": 1}],
        "customer_id": None,
    }
    assert sondas["/sales"].cuerpo({"customer": {"id": 7}})["customer_id"] == 7

    reporte = sondas["/reports/daily"].cuerpo({})
    assert set(reporte) == {"report_date"}
    assert len(reporte["report_date"]) == 10  # fecha ISO


def test_una_ruta_sin_entrada_no_envia_cuerpo() -> None:
    psm = psm_valido()
    psm["rutas"][2]["esquema_entrada"] = []

    sonda = next(s for s in planificar_sondas(psm, pim_valido()) if s.metodo == "GET")
    assert sonda.cuerpo({}) is None


def test_los_valores_capturados_encadenan_las_sondas() -> None:
    """El DELETE anula la factura que el POST acaba de crear, no una inexistente."""
    borrado = next(
        s for s in planificar_sondas(psm_valido(), pim_valido()) if s.metodo == "DELETE"
    )
    capturados = {"invoice": {"invoice_number": "F-000001"}}

    assert borrado.ruta_invocada(capturados) == "/invoices/F-000001"
    assert borrado.cuerpo(capturados) == {"invoice_number": "F-000001"}


def test_las_capturas_son_por_entidad() -> None:
    """El numero de otra entidad no alimenta el parametro de la factura (R2-F1)."""
    borrado = next(
        s for s in planificar_sondas(psm_valido(), pim_valido()) if s.metodo == "DELETE"
    )
    capturados = {"product": {"invoice_number": "AJENO"}, "invoice": {"invoice_number": "F-1"}}
    assert borrado.ruta_invocada(capturados) == "/invoices/F-1"


def test_un_parametro_de_ruta_sin_fila_es_una_dependencia_faltante() -> None:
    borrado = next(
        s for s in planificar_sondas(psm_valido(), pim_valido()) if s.metodo == "DELETE"
    )
    assert borrado.dependencia_faltante({}) == "invoice.invoice_number"
    assert borrado.dependencia_faltante({"invoice": {"invoice_number": "F-1"}}) is None


def test_un_parametro_de_ruta_sin_valor_capturado_usa_el_del_cuerpo() -> None:
    borrado = next(
        s for s in planificar_sondas(psm_valido(), pim_valido()) if s.metodo == "DELETE"
    )
    cuerpo = borrado.cuerpo({})

    assert borrado.ruta_invocada({}) == f"/invoices/{cuerpo['invoice_number']}"


def test_los_parametros_de_ruta_se_escapan() -> None:
    borrado = next(
        s for s in planificar_sondas(psm_valido(), pim_valido()) if s.metodo == "DELETE"
    )
    assert (
        borrado.ruta_invocada({"invoice": {"invoice_number": "a/b c"}}) == "/invoices/a%2Fb%20c"
    )


def test_las_altas_siguen_el_orden_de_las_claves_foraneas() -> None:
    """El cliente se crea antes que la factura que lo referencia, aunque se declare despues."""
    from agents.qa_agent import _orden_topologico

    orden = _orden_topologico(psm_valido(), pim_valido())
    assert orden.index("customer") < orden.index("invoice")


def test_un_ciclo_de_claves_se_rompe_por_la_nulable() -> None:
    from agents.qa_agent import _orden_topologico

    psm = psm_valido()
    clientes = next(t for t in psm["tablas"] if t["nombre"] == "customers")
    clientes["columnas"].append(
        {**clientes["columnas"][0], "nombre": "last_invoice_id", "tipo_sql": "INTEGER",
         "clave_primaria": False, "nulable": False}
    )
    clientes["claves_foraneas"] = [
        {"columna": "last_invoice_id", "tabla_referenciada": "invoices",
         "columna_referenciada": "id", "al_borrar": "RESTRICT"}
    ]
    # invoices.customer_id es nulable: el ciclo se rompe creando primero la factura.
    orden = _orden_topologico(psm, pim_valido())
    assert orden.index("invoice") < orden.index("customer")


def test_las_entidades_sin_alta_se_siembran_por_sql() -> None:
    """Ni productos ni clientes tienen ruta de alta en la fixture: se siembran."""
    from agents.qa_agent import entidades_sin_alta, leer_siembra, sql_de_siembra

    sondas = planificar_sondas(psm_valido(), pim_valido())
    entidades = entidades_sin_alta(psm_valido(), pim_valido(), sondas)
    assert set(entidades) == {"product", "customer"}

    sql, tablas = sql_de_siembra(psm_valido(), entidades)
    assert "INSERT INTO products" in sql and "INSERT INTO customers" in sql
    assert "row_to_json" in sql
    assert tablas == {"products": "product", "customers": "customer"}

    salida = 'products\t{"id": 3, "stock_quantity": 1}\nbasura\ncustomers\t{"id": 9}\n'
    assert leer_siembra(salida, tablas) == {
        "product": {"id": 3, "stock_quantity": 1},
        "customer": {"id": 9},
    }


def test_un_alta_espera_a_las_filas_que_referencian_sus_lineas() -> None:
    """La venta exige productos a traves de sus lineas, sin FK en su propia tabla."""
    pim = pim_valido()
    producto = next(e for e in pim["entidades"] if e["identificador"] == "product")
    producto["atributos"].append(
        {"nombre": "customer_id", "tipo_logico": "referencia", "obligatorio": True,
         "descripcion": "Cliente que reservo el producto."}
    )
    psm = psm_valido()
    psm["rutas"].append(
        {**psm["rutas"][0], "metodo": "POST", "ruta": "/customers", "origen_pim": "OP-03"}
    )
    # OP-03 es de 'invoice' en la fixture; se reasigna a 'customer' para tener su alta.
    next(o for o in pim["operaciones"] if o["identificador"] == "OP-03")["entidad_propietaria"] = "customer"
    sondas = planificar_sondas(psm, pim)
    altas = [s.ruta for s in sondas if s.metodo == "POST"]
    assert altas.index("/customers") < altas.index("/sales")
    venta = next(s for s in sondas if s.ruta == "/sales")
    assert venta.dependencia_faltante({}) == "customer.id"
    assert venta.cuerpo({"customer": {"id": 4}})["product_lines"][0]["customer_id"] == 4


def test_los_valores_cumplen_las_invariantes_simples() -> None:
    """Una invariante como la RN-14 real (stock < minimo) ya no la incumple la sonda."""
    pim = pim_valido()
    producto = next(e for e in pim["entidades"] if e["identificador"] == "product")
    producto["invariantes"] = [
        {"ocl": "self.stock_quantity < self.unit_price", "origen_cim": "RN-01",
         "descripcion": "Invariante de prueba con dos atributos."}
    ]
    venta = next(s for s in planificar_sondas(psm_valido(), pim) if s.ruta == "/sales")
    linea = venta.cuerpo({})["product_lines"][0]
    assert linea["stock_quantity"] < float(linea["unit_price"])


def test_una_enumeracion_usa_un_valor_admitido() -> None:
    psm = psm_valido()
    psm["rutas"][1]["esquema_entrada"] = ["invoice_number", "status"]

    borrado = next(s for s in planificar_sondas(psm, pim_valido()) if s.metodo == "DELETE")
    assert borrado.cuerpo({})["status"] == "emitida"


def test_los_textos_respetan_la_longitud_de_la_columna() -> None:
    assert len(valor_sintetico("str", 12, longitud=4)) == 4


def test_los_textos_varian_por_sonda_para_no_violar_unicidad() -> None:
    assert valor_sintetico("str", 1) != valor_sintetico("str", 2)


# --------------------------------------------------------------------------
# Clasificacion y atribucion
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("esperado", "obtenido", "clase"),
    [
        (201, 201, ClasificacionSonda.CONFORME),
        (201, 200, ClasificacionSonda.CODIGO_INESPERADO),
        (200, 422, ClasificacionSonda.RECHAZO_4XX),
        (200, 404, ClasificacionSonda.RECHAZO_4XX),
        (200, 500, ClasificacionSonda.ERROR_5XX),
        (200, None, ClasificacionSonda.SIN_RESPUESTA),
    ],
)
def test_clasificacion_de_respuestas(
    esperado: int, obtenido: int | None, clase: ClasificacionSonda
) -> None:
    assert clasificar_codigo(esperado, obtenido) is clase


@pytest.mark.parametrize(
    ("codigo", "cuerpo", "clase"),
    [
        # Manejadores del servicio generado desde R2-F1. Sin traza al PIM, un 422 de
        # negocio es un defecto (C1, F02); la traza la prueban test_trazabilidad.py.
        (422, {"detail": "El producto no existe.", "tipo": "regla_negocio"}, ClasificacionSonda.RECHAZO_NO_TRAZABLE),
        (422, {"detail": "x", "tipo": "regla_negocio", "regla": "RN-14"}, ClasificacionSonda.RECHAZO_NO_TRAZABLE),
        # Servicios anteriores: el 422 con texto solo lo produce el manejador de reglas.
        (422, {"detail": "La cita debe estar registrada."}, ClasificacionSonda.RECHAZO_NO_TRAZABLE),
        # Validacion de la peticion de FastAPI: la sonda y el esquema no coinciden.
        (422, {"detail": [{"loc": ["body", "x"], "msg": "field required"}]}, ClasificacionSonda.RECHAZO_CONTRATO),
        # Un 404 de ruta inexistente no es ninguna de las dos.
        (404, {"detail": "Not Found"}, ClasificacionSonda.RECHAZO_4XX),
    ],
)
def test_el_cuerpo_explica_el_rechazo(
    codigo: int, cuerpo: dict[str, Any], clase: ClasificacionSonda
) -> None:
    assert clasificar_codigo(200, codigo, motivo_de_rechazo(codigo, cuerpo)) is clase


def test_un_rechazo_de_negocio_trazado_es_regla_verificada() -> None:
    motivo = motivo_de_rechazo(422, {"detail": "x", "tipo": "regla_negocio"})
    assert clasificar_codigo(200, 422, motivo, trazable=True) is ClasificacionSonda.RECHAZO_REGLA
    assert clasificar_codigo(200, 422, motivo, trazable=False) is ClasificacionSonda.RECHAZO_NO_TRAZABLE


def test_la_tasa_ajustada_solo_descuenta_reglas_verificadas() -> None:
    """C1 (F02): ni las dependencias ni los 422 sin traza mejoran la cifra."""
    sondas = [
        _sonda(200, ClasificacionSonda.CONFORME),
        _sonda(422, ClasificacionSonda.RECHAZO_REGLA, motivo_rechazo="regla_negocio", traza_regla="OP-01, precondicion 1"),
        _sonda(422, ClasificacionSonda.RECHAZO_NO_TRAZABLE, motivo_rechazo="regla_negocio"),
        _sonda(None, ClasificacionSonda.SIN_DEPENDENCIA, dependencia_faltante="product.id"),
        _sonda(500, ClasificacionSonda.ERROR_5XX),
    ]
    metricas = metricas_de(sondas)
    assert metricas.tasa_conformidad == metricas.tasa_real == 0.2
    assert metricas.tasa_conformidad_ajustada == 0.25
    assert (metricas.rechazos_regla, metricas.rechazos_no_trazables, metricas.sin_dependencia) == (1, 1, 1)
    assert metricas.defectos_4xx == 1
    assert metricas.model_dump()["tasa_real"] == 0.2


def test_solo_un_rechazo_verificado_lleva_traza() -> None:
    with pytest.raises(ValidationError, match="traza"):
        _sonda(422, ClasificacionSonda.RECHAZO_NO_TRAZABLE, motivo_rechazo="regla_negocio", traza_regla="RN-01")


def test_un_informe_anterior_a_c1_conserva_sus_rechazos_de_regla() -> None:
    """Los informes guardados llamaban regla a todo 422 de negocio, sin traza."""
    sonda = _sonda(422, ClasificacionSonda.RECHAZO_REGLA, motivo_rechazo="regla_negocio")
    assert sonda.clasificacion is ClasificacionSonda.RECHAZO_REGLA


def test_las_metricas_de_un_informe_anterior_siguen_validando() -> None:
    """Un informe guardado antes de R2-F1 no trae los campos nuevos."""
    informe = _informe(sondas=[_sonda(200, ClasificacionSonda.CONFORME)])
    for campo in ("rechazos_regla", "rechazos_contrato", "sin_dependencia", "tasa_conformidad_ajustada"):
        informe["metricas"].pop(campo)
    DockerReport.model_validate(informe)


_TRAZA_EN_SERVICIO = """INFO:     127.0.0.1 - "POST /sales HTTP/1.1" 500
Traceback (most recent call last):
  File "/usr/local/lib/python3.12/site-packages/starlette/routing.py", line 73, in app
    response = await f(request)
  File "/app/app/routers/invoice.py", line 30, in register_sale_endpoint
    resultado = register_sale(
  File "/app/app/services/register_sale.py", line 21, in register_sale
    session.commit()
  File "/usr/local/lib/python3.12/site-packages/sqlalchemy/orm/session.py", line 2017, in commit
    raise exc
sqlalchemy.exc.IntegrityError: (psycopg.errors.NotNullViolation) null value
"""

_TRAZA_EN_ROUTER = """Traceback (most recent call last):
  File "/app/app/routers/invoice.py", line 34, in register_sale_endpoint
    return RegisterSaleSalida(**resultado)
pydantic_core._pydantic_core.ValidationError: 1 validation error
"""


def _origenes() -> dict[str, str]:
    return {a["ruta"]: a["origen"] for a in code_valido()["archivos"]}


def test_un_fallo_en_un_cuerpo_del_modelo_se_atribuye_al_modelo() -> None:
    """El marco mas profundo del proyecto manda, no el de la biblioteca."""
    atribucion, archivo, excepcion = atribuir_fallo(_TRAZA_EN_SERVICIO, _origenes())

    assert atribucion is Atribucion.MODELO
    assert archivo == "app/services/register_sale.py"
    assert excepcion.startswith("sqlalchemy.exc.IntegrityError")


def test_un_fallo_en_un_archivo_de_plantilla_se_atribuye_a_la_plantilla() -> None:
    atribucion, archivo, _ = atribuir_fallo(_TRAZA_EN_ROUTER, _origenes())

    assert atribucion is Atribucion.PLANTILLA
    assert archivo == "app/routers/invoice.py"


def test_se_atribuye_la_ultima_traza_del_log() -> None:
    log = _TRAZA_EN_ROUTER + "\nINFO: otra peticion\n" + _TRAZA_EN_SERVICIO

    assert atribuir_fallo(log, _origenes())[0] is Atribucion.MODELO


def test_sin_traza_la_atribucion_es_indeterminada() -> None:
    assert atribuir_fallo("INFO: nada", _origenes()) == (Atribucion.INDETERMINADA, None, None)


def test_una_traza_ajena_al_proyecto_es_indeterminada() -> None:
    log = 'Traceback (most recent call last):\n  File "/usr/lib/x.py", line 1\nOSError: x\n'

    atribucion, archivo, excepcion = atribuir_fallo(log, _origenes())
    assert atribucion is Atribucion.INDETERMINADA
    assert archivo is None
    assert excepcion == "OSError: x"


# --------------------------------------------------------------------------
# Contrato del informe
# --------------------------------------------------------------------------


def _sonda(obtenido: int | None, clase: ClasificacionSonda, **extra: Any) -> ResultadoSonda:
    return ResultadoSonda(
        metodo="GET",
        ruta="/x",
        ruta_invocada="/x",
        origen_pim="OP-01",
        codigo_esperado=200,
        codigo_obtenido=obtenido,
        clasificacion=clase,
        segundos=0.1,
        **extra,
    )


def _informe(**campos: Any) -> dict[str, Any]:
    sondas = campos.get("sondas", [])
    base = {
        "veredicto": "evaluado",
        "nivel_alcanzado": 4,
        "motivo": "prueba",
        "metricas": metricas_de(sondas).model_dump(),
    }
    base.update(campos)
    base["sondas"] = [s.model_dump() for s in sondas]
    return base


def test_una_clasificacion_incoherente_con_los_codigos_se_rechaza() -> None:
    with pytest.raises(ValidationError, match="implican"):
        _sonda(500, ClasificacionSonda.CONFORME)


def test_solo_un_5xx_lleva_atribucion() -> None:
    with pytest.raises(ValidationError, match="atribucion"):
        _sonda(422, ClasificacionSonda.RECHAZO_4XX, atribucion=Atribucion.MODELO)


def test_las_metricas_derivan_de_las_sondas() -> None:
    sondas = [
        _sonda(200, ClasificacionSonda.CONFORME),
        _sonda(500, ClasificacionSonda.ERROR_5XX, atribucion=Atribucion.MODELO),
        _sonda(422, ClasificacionSonda.RECHAZO_4XX),
    ]
    metricas = metricas_de(sondas)

    assert (metricas.conformes, metricas.errores_5xx, metricas.rechazos_4xx) == (1, 1, 1)
    assert metricas.errores_5xx_del_modelo == 1
    assert metricas.tasa_conformidad == pytest.approx(1 / 3, abs=1e-4)


def test_el_nivel_4_exige_todas_las_rutas_conformes() -> None:
    sondas = [_sonda(200, ClasificacionSonda.CONFORME), _sonda(404, ClasificacionSonda.RECHAZO_4XX)]

    with pytest.raises(ValidationError, match="nivel 4"):
        DockerReport.model_validate(_informe(sondas=sondas, nivel_alcanzado=4))
    DockerReport.model_validate(_informe(sondas=sondas, nivel_alcanzado=3))


def test_el_nivel_es_funcion_del_veredicto() -> None:
    with pytest.raises(ValidationError, match="corresponde al nivel"):
        DockerReport.model_validate(_informe(veredicto="ddl_fallido", nivel_alcanzado=3))
    DockerReport.model_validate(_informe(veredicto="ddl_fallido", nivel_alcanzado=2))


def test_un_informe_sin_servicio_no_puede_tener_sondas() -> None:
    sondas = [_sonda(200, ClasificacionSonda.CONFORME)]

    with pytest.raises(ValidationError, match="no puede contener sondas"):
        DockerReport.model_validate(
            _informe(veredicto="arranque_fallido", nivel_alcanzado=1, sondas=sondas)
        )


def test_las_metricas_declaradas_aparte_se_rechazan() -> None:
    informe = _informe(sondas=[_sonda(200, ClasificacionSonda.CONFORME)])
    informe["metricas"]["conformes"] = 0
    informe["metricas"]["rechazos_4xx"] = 1

    with pytest.raises(ValidationError, match="no coinciden"):
        DockerReport.model_validate(informe)


# --------------------------------------------------------------------------
# Orquestador con dobles
# --------------------------------------------------------------------------


class EjecutorSimulado:
    """Doble de `docker`: responde por subcomando y registra lo invocado."""

    def __init__(self, fallos: dict[str, Any] | None = None, logs: str = "") -> None:
        self.fallos = fallos or {}
        self.logs = logs
        self.comandos: list[list[str]] = []
        self.entradas: list[str | None] = []

    def __call__(
        self, argumentos: list[str], directorio: Path | None, tiempo: float, entrada: str | None
    ) -> ResultadoComando:
        self.comandos.append(argumentos)
        self.entradas.append(entrada)
        if argumentos[:2] == ["docker", "info"]:
            return self.fallos.get("info", ResultadoComando(0, "28.5.1"))
        subcomando = argumentos[6] if argumentos[:2] == ["docker", "compose"] else ""
        clave = f"{subcomando}:{argumentos[-1]}" if subcomando == "up" else subcomando
        if clave in self.fallos:
            fallo = self.fallos[clave]
            if isinstance(fallo, BaseException):
                raise fallo
            return fallo
        if subcomando == "port":
            return ResultadoComando(0, "127.0.0.1:49999\n")
        if subcomando == "logs":
            return ResultadoComando(0, self.logs)
        return ResultadoComando(0, "ok")

    def subcomandos(self) -> list[str]:
        return [c[6] for c in self.comandos if c[:2] == ["docker", "compose"]]


def _transporte(respuestas: dict[str, tuple[int, Any]]) -> httpx.MockTransport:
    """Servicio HTTP simulado: (metodo, ruta) -> (codigo, json)."""

    def responder(peticion: httpx.Request) -> httpx.Response:
        clave = f"{peticion.method} {peticion.url.path}"
        codigo, cuerpo = respuestas.get(clave, (404, {"detail": "no existe"}))
        return httpx.Response(codigo, json=cuerpo)

    return httpx.MockTransport(responder)


_CONFORME = {
    "POST /sales": (201, {"invoice_number": "F-000001", "total_amount": "0.00"}),
    "GET /reports/daily": (200, {"total_amount": "0.00", "invoice_count": 1}),
    "DELETE /invoices/F-000001": (200, {"invoice_number": "F-000001", "status": "anulada"}),
}


def _estado(run_id: str = "run-prueba") -> dict[str, Any]:
    return {"run_id": run_id, "psm": psm_valido(), "pim": pim_valido(), "code": code_valido()}


def _correr(tmp_path: Path, ejecutor: EjecutorSimulado, respuestas=_CONFORME, **kw: Any):
    return ejecutar_macro_qa(
        _estado(),
        ejecutor=ejecutor,
        transporte=_transporte(respuestas),
        directorio_base=tmp_path,
        **kw,
    )


def test_sin_run_id_la_macro_qa_se_omite_sin_efectos(tmp_path: Path) -> None:
    ejecutor = EjecutorSimulado()
    informe = ejecutar_macro_qa(_estado(run_id=""), ejecutor=ejecutor, directorio_base=tmp_path)

    assert informe["veredicto"] == Veredicto.OMITIDO.value
    assert ejecutor.comandos == []
    assert not any(tmp_path.iterdir())


def test_sin_docker_el_veredicto_es_entorno_no_disponible(tmp_path: Path) -> None:
    ejecutor = EjecutorSimulado({"info": ResultadoComando(1, "", "Cannot connect")})
    informe = _correr(tmp_path, ejecutor)

    assert informe["veredicto"] == Veredicto.ENTORNO_NO_DISPONIBLE.value
    assert informe["nivel_alcanzado"] == 0
    assert "compose" not in {c[1] for c in ejecutor.comandos}


def test_un_servicio_conforme_alcanza_el_nivel_4(tmp_path: Path) -> None:
    informe = _correr(tmp_path, EjecutorSimulado())

    assert informe["veredicto"] == Veredicto.EVALUADO.value
    assert informe["nivel_alcanzado"] == 4
    assert informe["metricas"]["tasa_conformidad"] == 1.0
    DockerReport.model_validate(informe)


def test_las_etapas_siguen_la_escala_de_niveles(tmp_path: Path) -> None:
    ejecutor = EjecutorSimulado()
    informe = _correr(tmp_path, ejecutor)

    assert [e["nombre"] for e in informe["etapas"]] == [
        NombreEtapa.DISPONIBILIDAD.value,
        NombreEtapa.PLANTILLAS.value,
        NombreEtapa.CONSTRUCCION.value,
        NombreEtapa.BASE_DE_DATOS.value,
        NombreEtapa.ARRANQUE.value,
        NombreEtapa.DDL.value,
        NombreEtapa.PRUEBAS_INTERNAS.value,
        NombreEtapa.SONDAS.value,
        NombreEtapa.FRONTEND.value,
        NombreEtapa.LIMPIEZA.value,
    ]
    # El servicio arranca antes del DDL: su arranque no depende del esquema.
    assert ejecutor.subcomandos().index("exec") > ejecutor.subcomandos().index("up")


def test_el_ddl_se_envia_por_la_entrada_estandar(tmp_path: Path) -> None:
    ejecutor = EjecutorSimulado()
    _correr(tmp_path, ejecutor)

    ddl = next(e for c, e in zip(ejecutor.comandos, ejecutor.entradas) if "psql" in c)
    assert "CREATE TABLE" in ddl


def test_el_proyecto_y_la_contenedorizacion_se_escriben_en_disco(tmp_path: Path) -> None:
    _correr(tmp_path, EjecutorSimulado())
    proyecto = tmp_path / "run-prueba"

    for archivo in ("Dockerfile", "docker-compose.yml", "app/main.py", "sql/schema.sql"):
        assert (proyecto / archivo).is_file()


def test_una_imagen_que_no_construye_se_detiene_en_el_nivel_0(tmp_path: Path) -> None:
    ejecutor = EjecutorSimulado({"build": ResultadoComando(1, "", "pip: no matching dist")})
    informe = _correr(tmp_path, ejecutor)

    assert informe["veredicto"] == Veredicto.IMAGEN_FALLIDA.value
    assert informe["nivel_alcanzado"] == 0
    assert "up" not in ejecutor.subcomandos()


def test_un_arranque_fallido_se_atribuye_por_la_traza(tmp_path: Path) -> None:
    ejecutor = EjecutorSimulado(
        {"up:app": ResultadoComando(1, "", "container app is unhealthy")},
        logs=_TRAZA_EN_SERVICIO,
    )
    informe = _correr(tmp_path, ejecutor)

    assert informe["veredicto"] == Veredicto.ARRANQUE_FALLIDO.value
    assert informe["nivel_alcanzado"] == 1
    assert informe["atribucion_arranque"] == Atribucion.MODELO.value
    assert informe["archivo_del_fallo_arranque"] == "app/services/register_sale.py"


def test_un_ddl_rechazado_se_detiene_en_el_nivel_2(tmp_path: Path) -> None:
    ejecutor = EjecutorSimulado(
        {"exec": ResultadoComando(3, "", 'ERROR:  relation "customers" does not exist')}
    )
    informe = _correr(tmp_path, ejecutor)

    assert informe["veredicto"] == Veredicto.DDL_FALLIDO.value
    assert informe["nivel_alcanzado"] == 2
    assert "customers" in informe["etapas"][-2]["detalle"]
    assert informe["sondas"] == []


def test_una_ruta_con_error_5xx_queda_en_el_nivel_3(tmp_path: Path) -> None:
    respuestas = dict(_CONFORME)
    respuestas["GET /reports/daily"] = (500, {"detail": "Internal Server Error"})
    informe = _correr(tmp_path, EjecutorSimulado(logs=_TRAZA_EN_SERVICIO), respuestas)

    assert informe["veredicto"] == Veredicto.EVALUADO.value
    assert informe["nivel_alcanzado"] == 3
    assert informe["metricas"]["errores_5xx"] == 1
    assert informe["metricas"]["errores_5xx_del_modelo"] == 1
    fallida = next(s for s in informe["sondas"] if s["codigo_obtenido"] == 500)
    assert fallida["atribucion"] == Atribucion.MODELO.value


def test_una_ruta_sin_respuesta_no_interrumpe_las_demas(tmp_path: Path) -> None:
    def responder(peticion: httpx.Request) -> httpx.Response:
        if peticion.method == "GET":
            raise httpx.ReadTimeout("tiempo agotado", request=peticion)
        codigo, cuerpo = _CONFORME.get(f"{peticion.method} {peticion.url.path}", (404, {}))
        return httpx.Response(codigo, json=cuerpo)

    informe = ejecutar_macro_qa(
        _estado(),
        ejecutor=EjecutorSimulado(),
        transporte=httpx.MockTransport(responder),
        directorio_base=tmp_path,
    )

    clases = [s["clasificacion"] for s in informe["sondas"]]
    assert clases == ["conforme", "sin_respuesta", "conforme"]


def test_la_limpieza_ocurre_aunque_una_etapa_agote_el_tiempo(tmp_path: Path) -> None:
    """Garantia central de la Fase 6: nada queda corriendo tras la Macro-QA."""
    ejecutor = EjecutorSimulado(
        {"up:app": subprocess.TimeoutExpired(cmd="docker compose up", timeout=1)}
    )
    informe = _correr(tmp_path, ejecutor)

    assert informe["veredicto"] == Veredicto.ARRANQUE_FALLIDO.value
    assert ejecutor.subcomandos()[-1] == "down"
    limpieza = next(c for c in ejecutor.comandos if "down" in c)
    assert "-v" in limpieza  # tambien los volumenes


def test_la_limpieza_ocurre_aunque_la_macro_qa_lance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import agents.qa_agent as qa

    def explotar(*_: Any, **__: Any) -> None:
        raise RuntimeError("defecto inesperado")

    monkeypatch.setattr(qa, "_evaluar", explotar)
    ejecutor = EjecutorSimulado()

    with pytest.raises(RuntimeError):
        _correr(tmp_path, ejecutor)
    assert ejecutor.subcomandos()[-1] == "down"


def test_cada_etapa_se_notifica_en_cuanto_termina(tmp_path: Path) -> None:
    notificadas: list[str] = []
    informe = _correr(
        tmp_path, EjecutorSimulado(), notificar=lambda e: notificadas.append(e.nombre.value)
    )

    assert notificadas == [e["nombre"] for e in informe["etapas"]]


def test_sondear_captura_solo_de_respuestas_conformes() -> None:
    """Un valor de una respuesta de error no debe alimentar las sondas siguientes."""
    respuestas = dict(_CONFORME)
    respuestas["POST /sales"] = (422, {"invoice_number": "BASURA"})
    sondas = planificar_sondas(psm_valido(), pim_valido())

    resultados = sondear("http://prueba", sondas, 5, transporte=_transporte(respuestas))

    borrado = next(r for r in resultados if r.metodo.value == "DELETE")
    assert "BASURA" not in borrado.ruta_invocada


# --------------------------------------------------------------------------
# Medicion real (C1): traza, atribucion por cuerpo, dependientes y recalculo
# --------------------------------------------------------------------------

_PRECONDICION_OP01 = "Cada producto tiene existencia suficiente"


def test_sondear_verifica_solo_los_rechazos_trazables_al_pim() -> None:
    """F02: el texto de la precondicion de OP-01 es regla; otro mensaje, defecto."""
    sondas = [s for s in planificar_sondas(psm_valido(), pim_valido()) if s.ruta == "/sales"]
    for detalle, clase in (
        (_PRECONDICION_OP01, ClasificacionSonda.RECHAZO_REGLA),
        ("El producto None no existe.", ClasificacionSonda.RECHAZO_NO_TRAZABLE),
    ):
        respuestas = {"POST /sales": (422, {"detail": detalle, "tipo": "regla_negocio"})}
        [resultado] = sondear(
            "http://prueba", sondas, 5, transporte=_transporte(respuestas),
            pim=pim_valido(), psm=psm_valido(),
        )
        assert resultado.clasificacion is clase
        assert (resultado.traza_regla is not None) is (clase is ClasificacionSonda.RECHAZO_REGLA)


def test_sin_pim_ningun_rechazo_se_verifica() -> None:
    sondas = [s for s in planificar_sondas(psm_valido(), pim_valido()) if s.ruta == "/sales"]
    respuestas = {"POST /sales": (422, {"detail": _PRECONDICION_OP01, "tipo": "regla_negocio"})}
    [resultado] = sondear("http://prueba", sondas, 5, transporte=_transporte(respuestas))
    assert resultado.clasificacion is ClasificacionSonda.RECHAZO_NO_TRAZABLE


def test_las_dependientes_de_un_alta_fallida_no_se_envian_aunque_haya_siembra() -> None:
    """F15: la fila sembrada no reemplaza a la que debia crear el alta que fallo."""
    respuestas = {**_CONFORME, "POST /sales": (500, {"detail": "Internal Server Error"})}
    sondas = planificar_sondas(psm_valido(), pim_valido())
    resultados = sondear(
        "http://prueba", sondas, 5, transporte=_transporte(respuestas),
        capturados_iniciales={"invoice": {"invoice_number": "F-SEMBRADA"}, "customer": {"id": 1}},
    )
    por_ruta = {r.ruta: r for r in resultados}
    borrado = por_ruta["/invoices/{invoice_number}"]
    assert borrado.clasificacion is ClasificacionSonda.SIN_DEPENDENCIA
    assert borrado.dependencia_faltante == "invoice.invoice_number (su alta fallo)"
    assert borrado.codigo_obtenido is None
    # Una lectura sin referencias obligatorias si se envia.
    assert por_ruta["/reports/daily"].codigo_obtenido == 200


def test_con_un_alta_conforme_las_dependientes_se_envian() -> None:
    sondas = planificar_sondas(psm_valido(), pim_valido())
    resultados = sondear(
        "http://prueba", sondas, 5, transporte=_transporte(_CONFORME),
        capturados_iniciales={"customer": {"id": 1}},
    )
    assert all(r.clasificacion is ClasificacionSonda.CONFORME for r in resultados)


_CUERPOS = {
    "OP-01": ("register_sale", "llm"),
    "OP-02": ("void_invoice", "ocl"),
    "OP-03": ("summarize_daily_sales", "plantilla"),
}
_SALIDA_INVALIDA = "pydantic_core._pydantic_core.ValidationError: 1 validation error"


@pytest.mark.parametrize(
    ("archivo", "excepcion", "operacion", "esperada"),
    [
        # El marco es el archivo de un cuerpo: lo decide quien lo escribio.
        ("app/services/register_sale.py", "IntegrityError", "OP-01", Atribucion.MODELO),
        ("app/services/void_invoice.py", "IntegrityError", "OP-02", Atribucion.DERIVADO),
        ("app/services/summarize_daily_sales.py", "KeyError", "OP-03", Atribucion.DERIVADO),
        # La salida fuera de contrato en el router es del cuerpo de la operacion sondeada.
        ("app/routers/invoice.py", _SALIDA_INVALIDA, "OP-01", Atribucion.MODELO),
        ("app/routers/invoice.py", _SALIDA_INVALIDA, "OP-03", Atribucion.DERIVADO),
        (None, "fastapi.exceptions.ResponseValidationError: 1 validation error", "OP-01", Atribucion.MODELO),
        # Cualquier otro fallo del router sigue siendo de la plantilla.
        ("app/routers/invoice.py", "NameError: name is not defined", "OP-01", Atribucion.PLANTILLA),
    ],
)
def test_un_5xx_se_atribuye_por_el_cuerpo_de_la_operacion(
    archivo: str | None, excepcion: str, operacion: str, esperada: Atribucion
) -> None:
    from agents.qa_agent import atribuir_por_cuerpo

    ubicacion = Atribucion.PLANTILLA if archivo else Atribucion.INDETERMINADA
    assert atribuir_por_cuerpo(ubicacion, archivo, excepcion, operacion, _CUERPOS) is esperada


def test_sin_cuerpos_registrados_la_atribucion_no_cambia() -> None:
    from agents.qa_agent import atribuir_por_cuerpo

    archivo = "app/routers/invoice.py"
    assert atribuir_por_cuerpo(Atribucion.PLANTILLA, archivo, _SALIDA_INVALIDA, "OP-01", {}) is Atribucion.PLANTILLA


def test_las_metricas_separan_los_5xx_por_origen() -> None:
    sondas = [
        _sonda(500, ClasificacionSonda.ERROR_5XX, atribucion=Atribucion.MODELO),
        _sonda(500, ClasificacionSonda.ERROR_5XX, atribucion=Atribucion.DERIVADO),
        _sonda(500, ClasificacionSonda.ERROR_5XX, atribucion=Atribucion.PLANTILLA),
        _sonda(500, ClasificacionSonda.ERROR_5XX, atribucion=Atribucion.INDETERMINADA),
    ]
    m = metricas_de(sondas)
    assert (m.errores_5xx, m.errores_5xx_del_modelo, m.errores_5xx_derivados, m.errores_5xx_de_plantilla) == (4, 1, 1, 1)


def test_los_cuerpos_se_leen_del_artefacto_de_codigo() -> None:
    from agents.qa_agent import cuerpos_de

    code = {"cuerpos": [{"operacion": "OP-01", "nombre": "register_sale", "origen": "llm", "motivo": "x"}]}
    assert cuerpos_de(code) == {"OP-01": ("register_sale", "llm")}
    assert cuerpos_de(None) == {} and cuerpos_de({}) == {}


def _guardada(
    metodo: str, ruta: str, op: str, esperado: int, obtenido: int | None, clase: str, **extra: Any
) -> dict[str, Any]:
    return {
        "metodo": metodo, "ruta": ruta, "ruta_invocada": ruta, "origen_pim": op,
        "codigo_esperado": esperado, "codigo_obtenido": obtenido, "clasificacion": clase,
        "segundos": 0.1, **extra,
    }


def test_el_recalculo_aplica_la_medicion_de_c1_a_un_informe_guardado() -> None:
    """Sin volver a ejecutar: traza, atribucion y dependientes sobre lo ya medido."""
    from agents.qa_agent import reclasificar_sondas

    guardadas = [
        _guardada(
            "POST", "/sales", "OP-01", 201, 500, "error_5xx",
            extracto='{"detail":"Internal Server Error"}', atribucion="plantilla",
            archivo_del_fallo="app/routers/invoice.py",
            excepcion=_SALIDA_INVALIDA + " for RegisterSaleSalida",
        ),
        _guardada(
            "GET", "/reports/daily", "OP-03", 200, 422, "rechazo_regla",
            extracto='{"detail":"El dia solicitado no es futuro.","tipo":"regla_negocio"}',
            motivo_rechazo="regla_negocio",
        ),
        _guardada(
            "DELETE", "/invoices/{invoice_number}", "OP-02", 200, 422, "rechazo_regla",
            extracto='{"detail":"La factura no existe.","tipo":"regla_negocio"}',
            motivo_rechazo="regla_negocio",
        ),
    ]
    alta, informe_diario, borrado = reclasificar_sondas(guardadas, psm_valido(), pim_valido(), _CUERPOS)

    assert alta.atribucion is Atribucion.MODELO
    assert informe_diario.clasificacion is ClasificacionSonda.RECHAZO_REGLA
    assert informe_diario.traza_regla == "OP-03, precondicion 1"
    assert borrado.clasificacion is ClasificacionSonda.SIN_DEPENDENCIA
    assert borrado.codigo_obtenido is None and "obtuvo 422" in borrado.extracto
    m = metricas_de([alta, informe_diario, borrado])
    assert (m.tasa_real, m.rechazos_regla, m.sin_dependencia, m.errores_5xx_del_modelo) == (0.0, 1, 1, 1)


def test_el_recalculo_marca_como_defecto_un_rechazo_sin_traza() -> None:
    from agents.qa_agent import reclasificar_sondas

    guardadas = [
        _guardada("POST", "/sales", "OP-01", 201, 201, "conforme", extracto='{"invoice_number":"F-1"}'),
        _guardada(
            "DELETE", "/invoices/{invoice_number}", "OP-02", 200, 422, "rechazo_regla",
            extracto='{"detail":"Error inesperado.","tipo":"regla_negocio"}', motivo_rechazo="regla_negocio",
        ),
    ]
    _, borrado = reclasificar_sondas(guardadas, psm_valido(), pim_valido(), {})
    assert borrado.clasificacion is ClasificacionSonda.RECHAZO_NO_TRAZABLE


def test_la_excepcion_ignora_las_lineas_del_log_de_acceso() -> None:
    """C1: el log de uvicorn se intercala con la traza; no es la excepcion."""
    log = (
        "Traceback (most recent call last):\n"
        '  File "/app/app/routers/invoice.py", line 34, in register_sale_endpoint\n'
        "    return RegisterSaleSalida(**resultado)\n"
        'INFO:     172.27.0.1:33306 - "GET /sales HTTP/1.1" 500 Internal Server Error\n'
        "pydantic_core._pydantic_core.ValidationError: 1 validation error\n"
    )
    _, archivo, excepcion = atribuir_fallo(log, _origenes())
    assert archivo == "app/routers/invoice.py"
    assert excepcion.startswith("pydantic_core._pydantic_core.ValidationError")
