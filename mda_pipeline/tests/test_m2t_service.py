"""Pruebas del motor Model-to-Text, sin intervencion del modelo."""

from __future__ import annotations

import ast
import copy

import pytest

from schemas.layers.psm import EstiloArquitectonico, PilaTecnologica, TipoSQL
from services.m2t_filtros import (
    a_pascal,
    firma_operacion,
    importes_python,
    nombres_parametros,
    tipo_ddl,
    tipo_python_logico,
    tipo_python_sql,
    tipo_sqlalchemy,
)
from services.m2t_service import (
    MARCA_CUERPO,
    MARCA_DEFECTO_PLANTILLA,
    REGISTRO_PLANTILLAS,
    ErrorDePlantillas,
    directorio_de,
    ensamblar,
    escribir_en_disco,
    estilos_soportados,
    pilas_soportadas,
    puntos_de_extension,
    render_esqueleto,
    verificar_plataforma,
)
from tests.fixtures.artefactos import cuerpos_validos, pim_valido, psm_valido


# --------------------------------------------------------------------------
# Registro de plantillas
# --------------------------------------------------------------------------


def test_solo_las_pilas_con_plantillas_son_elegibles() -> None:
    """La disponibilidad la define el registro, no la enumeracion del esquema."""
    assert pilas_soportadas() == [PilaTecnologica.FASTAPI_POSTGRESQL]
    assert PilaTecnologica.EXPRESS_POSTGRESQL not in pilas_soportadas()


def test_el_registro_esta_indexado_por_pila_y_estilo() -> None:
    """Indexar por tupla es lo que permite anadir una variante arquitectonica."""
    for clave in REGISTRO_PLANTILLAS:
        assert isinstance(clave, tuple)
        pila, estilo = clave
        assert isinstance(pila, PilaTecnologica)
        assert isinstance(estilo, EstiloArquitectonico)


def test_los_dos_estilos_estan_disponibles_para_la_pila_del_prototipo() -> None:
    assert estilos_soportados(PilaTecnologica.FASTAPI_POSTGRESQL) == [
        EstiloArquitectonico.HEXAGONAL,
        EstiloArquitectonico.POR_CAPAS,
    ]


def test_una_pila_sin_plantillas_es_un_defecto_de_configuracion() -> None:
    """Y su mensaje debe decirlo, para no atribuirse al modelo."""
    with pytest.raises(ErrorDePlantillas) as exc:
        directorio_de(
            PilaTecnologica.EXPRESS_POSTGRESQL, EstiloArquitectonico.POR_CAPAS
        )

    mensaje = str(exc.value)
    assert MARCA_DEFECTO_PLANTILLA in mensaje
    assert "defecto de configuracion" in mensaje
    assert "TARGET_STACK" in mensaje


def test_la_plataforma_del_prototipo_es_generable() -> None:
    """Es la comprobacion que `run_pipeline` hace antes de gastar un solo token."""
    verificar_plataforma(
        PilaTecnologica.FASTAPI_POSTGRESQL, EstiloArquitectonico.POR_CAPAS
    )


# --------------------------------------------------------------------------
# Filtros y mapeo de tipos
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("invoice", "Invoice"),
        ("invoice_line", "InvoiceLine"),
        ("customer", "Customer"),
        ("purchase_order_item", "PurchaseOrderItem"),
    ],
)
def test_el_nombre_de_clase_sale_del_identificador_de_la_entidad(
    entrada: str, esperado: str
) -> None:
    """Y no de singularizar el nombre de la tabla, que seria heuristico."""
    assert a_pascal(entrada) == esperado


@pytest.mark.parametrize(
    ("columna", "esperado"),
    [
        ({"tipo_sql": "VARCHAR", "longitud": 20}, "String(20)"),
        ({"tipo_sql": "NUMERIC", "precision": "12,2"}, "Numeric(12, 2)"),
        ({"tipo_sql": "SERIAL"}, "Integer"),
        ({"tipo_sql": "UUID"}, "UUID(as_uuid=True)"),
        ({"tipo_sql": "TIMESTAMP"}, "DateTime"),
    ],
)
def test_el_tipo_sql_se_mapea_a_sqlalchemy_con_sus_parametros(
    columna: dict, esperado: str
) -> None:
    assert tipo_sqlalchemy(columna) == esperado


@pytest.mark.parametrize(
    ("columna", "esperado"),
    [
        ({"tipo_sql": "VARCHAR", "longitud": 13}, "VARCHAR(13)"),
        ({"tipo_sql": "NUMERIC", "precision": "12,2"}, "NUMERIC(12,2)"),
        ({"tipo_sql": "BOOLEAN"}, "BOOLEAN"),
    ],
)
def test_el_tipo_sql_se_escribe_en_ddl_con_sus_parametros(
    columna: dict, esperado: str
) -> None:
    assert tipo_ddl(columna) == esperado


def test_todo_tipo_sql_del_esquema_tiene_mapeo() -> None:
    """Un tipo sin mapeo fallaria en generacion y no en validacion."""
    for tipo in TipoSQL:
        columna = {"tipo_sql": tipo.value, "longitud": 10, "precision": "10,2"}
        assert tipo_sqlalchemy(columna)
        assert tipo_python_sql(tipo.value)
        assert tipo_ddl(columna)


def test_el_dinero_se_mapea_a_decimal_y_nunca_a_punto_flotante() -> None:
    assert tipo_python_sql("NUMERIC") == "Decimal"
    assert tipo_python_logico("decimal") == "Decimal"


def test_los_imports_de_python_se_agrupan_y_no_sobran() -> None:
    """Imports muertos ensuciarian la evidencia de la tesis."""
    lineas = importes_python(["Decimal", "date", "datetime", "str"])

    assert "from datetime import date, datetime" in lineas
    assert "from decimal import Decimal" in lineas
    assert not any("uuid" in linea for linea in lineas)


# --------------------------------------------------------------------------
# Firmas: el contrato que el modelo no puede cambiar
# --------------------------------------------------------------------------


def test_la_firma_la_construye_el_motor_desde_el_pim() -> None:
    """Es lo que permite que el Micro-QA compruebe la firma y no solo la presencia."""
    operacion = pim_valido()["operaciones"][1]  # OP-02 void_invoice

    assert (
        firma_operacion(operacion)
        == "def void_invoice(session: Session, invoice_number: str) -> dict:"
    )
    assert nombres_parametros(operacion) == ["session", "invoice_number"]


def test_un_parametro_opcional_recibe_valor_por_defecto() -> None:
    operacion = copy.deepcopy(pim_valido()["operaciones"][1])
    operacion["entradas"][0]["obligatorio"] = False

    assert "invoice_number: str | None = None" in firma_operacion(operacion)


# --------------------------------------------------------------------------
# Renderizado del esqueleto
# --------------------------------------------------------------------------


def test_el_esqueleto_produce_un_modelo_por_tabla() -> None:
    archivos = render_esqueleto(psm_valido(), pim_valido())

    for tabla in psm_valido()["tablas"]:
        ruta = f"app/models/{tabla['origen_pim']}.py"
        assert ruta in archivos
        clase = a_pascal(tabla["origen_pim"])
        assert f"class {clase}(Base):" in archivos[ruta]


def test_el_esqueleto_produce_un_servicio_por_operacion() -> None:
    archivos = render_esqueleto(psm_valido(), pim_valido())

    for operacion in pim_valido()["operaciones"]:
        assert f"app/services/{operacion['nombre']}.py" in archivos


def test_el_esqueleto_expone_cada_ruta_del_psm_con_su_ruta_literal() -> None:
    """La URL generada debe ser la que el PSM declara, sin prefijos anadidos."""
    archivos = render_esqueleto(psm_valido(), pim_valido())
    routers = "\n".join(c for r, c in archivos.items() if r.startswith("app/routers/"))

    for ruta in psm_valido()["rutas"]:
        assert f'"{ruta["ruta"]}"' in routers
        assert f"@router.{ruta['metodo'].lower()}(" in routers


def test_las_rutas_se_agrupan_por_la_entidad_propietaria_de_su_operacion() -> None:
    """La agrupacion se deriva del PIM y no es una eleccion arbitraria."""
    archivos = render_esqueleto(psm_valido(), pim_valido())

    # Las tres operaciones del fixture pertenecen a 'invoice'.
    assert "app/routers/invoice.py" in archivos
    assert "app/routers/product.py" not in archivos


def test_el_ddl_conserva_la_trazabilidad_hasta_la_regla_de_negocio() -> None:
    """El hilo mas valioso del pipeline: una politica del negocio en una linea de SQL."""
    ddl = render_esqueleto(psm_valido(), pim_valido())["sql/schema.sql"]

    assert "-- Entidad de origen (PIM): invoice" in ddl
    assert "-- Regla de negocio de origen (CIM): RN-01" in ddl
    assert "CONSTRAINT uq_invoice_number UNIQUE (invoice_number)" in ddl
    assert "ON DELETE RESTRICT" in ddl


def test_las_claves_foraneas_se_declaran_tras_crear_todas_las_tablas() -> None:
    """Regresion hallada por la Macro-QA de la Fase 6."""
    ddl = render_esqueleto(psm_valido(), pim_valido())["sql/schema.sql"]

    ultima_tabla = ddl.rindex("CREATE TABLE")
    primera_clave = ddl.index("FOREIGN KEY")
    assert primera_clave > ultima_tabla
    assert (
        "ALTER TABLE invoices\n    ADD CONSTRAINT fk_invoices_customer_id "
        "FOREIGN KEY (customer_id)"
    ) in ddl


def test_una_precondicion_incumplida_se_traduce_a_422() -> None:
    """Regresion hallada por la Macro-QA de la Fase 6."""
    main = render_esqueleto(psm_valido(), pim_valido())["app/main.py"]

    assert "@app.exception_handler(ValueError)" in main
    assert "status_code=422" in main
    assert "isinstance(exc, ValidationError)" in main
    ast.parse(main)


def test_todo_el_esqueleto_compila_antes_de_intervenir_el_modelo() -> None:
    """La mitad determinista de la capa es correcta por si sola."""
    archivos = render_esqueleto(psm_valido(), pim_valido())

    for ruta, contenido in archivos.items():
        if not ruta.endswith(".py"):
            continue
        # Los modulos de servicio llevan la marca del cuerpo aun sin sustituir, que
        # es un comentario y por tanto no impide el analisis sintactico.
        ast.parse(contenido)


def test_los_servicios_dejan_la_marca_del_cuerpo_pendiente() -> None:
    archivos = render_esqueleto(psm_valido(), pim_valido())

    assert MARCA_CUERPO in archivos["app/services/register_sale.py"]


TEXTOS_HOSTILES = [
    'contiene """triples comillas"""',
    "termina en comilla doble\"",
    "tiene un salto\nde linea",
    "acaba en contrabarra \\",
    "mezcla 'simples' y \"dobles\"",
    "con acentos y enes: facturacion del nino",
]


@pytest.mark.parametrize("texto", TEXTOS_HOSTILES)
def test_el_texto_libre_del_modelo_no_rompe_el_codigo_generado(texto: str) -> None:
    """Hallazgo de una ejecucion real, y el mas instructivo de la fase."""
    psm, pim = copy.deepcopy(psm_valido()), copy.deepcopy(pim_valido())

    pim["operaciones"][0]["descripcion"] = texto
    pim["operaciones"][0]["salida"] = texto
    pim["operaciones"][0]["precondiciones"] = [texto]
    pim["operaciones"][0]["postcondiciones"] = [texto]
    pim["entidades"][0]["descripcion"] = texto
    psm["rutas"][0]["descripcion"] = texto
    psm["tablas"][0]["columnas"][0]["descripcion"] = texto

    archivos = render_esqueleto(psm, pim)
    for ruta, contenido in archivos.items():
        if ruta.endswith(".py"):
            ast.parse(contenido)  # no debe lanzar SyntaxError


def test_el_saneado_descarta_los_caracteres_peligrosos_en_lugar_de_escaparlos() -> None:
    """Perder una comilla en un comentario es inocuo; emitir codigo roto no lo es."""
    from services.m2t_filtros import texto_docstring, una_linea

    assert texto_docstring('el """total"""') == "el '''total'''"
    assert texto_docstring('termina en comilla"') == "termina en comilla"
    assert texto_docstring("con \\ contrabarra") == "con contrabarra"
    assert una_linea("uno\n  dos   tres") == "uno dos tres"
    # Un texto que quede vacio tras el saneado no debe producir un docstring vacio.
    assert texto_docstring("   ") == "sin descripcion"
    # Las triples comillas se sustituyen por simples, que dentro de un docstring de
    # comillas dobles son inocuas.
    assert texto_docstring('"""') == "'''"


def test_un_psm_incompleto_falla_en_la_generacion_y_no_en_silencio() -> None:
    """`StrictUndefined`: una variable ausente debe romper, no omitirse."""
    psm = copy.deepcopy(psm_valido())
    del psm["tablas"][0]["columnas"][0]["tipo_sql"]

    with pytest.raises((ErrorDePlantillas, KeyError, ValueError)):
        render_esqueleto(psm, pim_valido())


def test_una_ruta_que_cita_una_operacion_inexistente_es_un_defecto_de_plantilla() -> None:
    """No deberia ocurrir: el Micro-QA del PSM lo habria rechazado antes."""
    psm = copy.deepcopy(psm_valido())
    psm["rutas"][0]["origen_pim"] = "OP-99"

    with pytest.raises(ErrorDePlantillas) as exc:
        render_esqueleto(psm, pim_valido())

    assert "OP-99" in str(exc.value)


# --------------------------------------------------------------------------
# Puntos de extension y ensamblaje
# --------------------------------------------------------------------------


def test_hay_un_punto_de_extension_por_operacion_del_pim() -> None:
    puntos = puntos_de_extension(psm_valido(), pim_valido())

    assert [p.identificador for p in puntos] == ["OP-01", "OP-02", "OP-03"]
    assert [p.archivo for p in puntos] == [
        "app/services/register_sale.py",
        "app/services/void_invoice.py",
        "app/services/summarize_daily_sales.py",
    ]


def test_el_punto_de_extension_lleva_el_contrato_completo() -> None:
    """Es el unico insumo del prompt: si algo falta aqui, el modelo no lo vera."""
    punto = puntos_de_extension(psm_valido(), pim_valido())[0]

    assert punto.firma.startswith("def register_sale(session: Session")
    assert punto.entidad == "invoice"
    assert punto.tabla == "invoices"
    assert punto.precondiciones
    assert punto.postcondiciones
    assert "invoice_number" in punto.columnas


def test_el_ensamblaje_inyecta_los_cuerpos_y_etiqueta_su_procedencia() -> None:
    psm, pim = psm_valido(), pim_valido()
    archivos = ensamblar(
        render_esqueleto(psm, pim),
        cuerpos_validos()["cuerpos"],
        puntos_de_extension(psm, pim),
    )
    por_ruta = {archivo["ruta"]: archivo for archivo in archivos}

    servicio = por_ruta["app/services/void_invoice.py"]
    assert "def void_invoice(session: Session, invoice_number: str) -> dict:" in servicio["contenido"]
    assert servicio["origen"] == "mixto"
    assert por_ruta["app/models/invoice.py"]["origen"] == "plantilla"
    # Ninguna marca debe sobrevivir al ensamblaje.
    assert all(MARCA_CUERPO not in a["contenido"] for a in archivos)


def test_el_ensamblaje_no_duplica_los_imports_que_la_plantilla_ya_puso() -> None:
    """Observado en una ejecucion real."""
    psm, pim = psm_valido(), pim_valido()
    cuerpos = copy.deepcopy(cuerpos_validos()["cuerpos"])
    cuerpos[1]["imports"] = [
        "from sqlalchemy.orm import Session",  # ya esta en la plantilla
        "from app.models.invoice import Invoice",  # ya esta en la plantilla
        "from datetime import datetime",  # este si es nuevo
    ]

    archivos = ensamblar(
        render_esqueleto(psm, pim), cuerpos, puntos_de_extension(psm, pim)
    )
    contenido = next(
        a["contenido"] for a in archivos if a["ruta"] == "app/services/void_invoice.py"
    )

    assert contenido.count("from sqlalchemy.orm import Session") == 1
    assert contenido.count("from app.models.invoice import Invoice") == 1
    assert contenido.count("from datetime import datetime") == 1


def test_una_operacion_sin_cuerpo_deja_el_modulo_sin_su_funcion() -> None:
    """Y no un archivo con una marca inerte que compilaria ocultando la ausencia."""
    psm, pim = psm_valido(), pim_valido()
    cuerpos = [c for c in cuerpos_validos()["cuerpos"] if c["origen_pim"] != "OP-02"]

    archivos = ensamblar(
        render_esqueleto(psm, pim), cuerpos, puntos_de_extension(psm, pim)
    )
    por_ruta = {archivo["ruta"]: archivo["contenido"] for archivo in archivos}

    assert "def void_invoice(" not in por_ruta["app/services/void_invoice.py"]
    assert MARCA_CUERPO not in por_ruta["app/services/void_invoice.py"]


# --------------------------------------------------------------------------
# Escritura en disco
# --------------------------------------------------------------------------


def test_el_codigo_se_escribe_bajo_el_directorio_de_la_ejecucion(tmp_path) -> None:
    archivos = [
        {"ruta": "app/main.py", "contenido": "x = 1\n"},
        {"ruta": "sql/schema.sql", "contenido": "-- vacio\n"},
    ]

    destino = escribir_en_disco(archivos, "run-de-prueba", directorio_base=tmp_path)

    assert destino == tmp_path.resolve() / "run-de-prueba"
    assert (destino / "app" / "main.py").read_text(encoding="utf-8") == "x = 1\n"
    assert (destino / "sql" / "schema.sql").exists()


def test_la_escritura_rechaza_una_ruta_que_escapa_del_directorio(tmp_path) -> None:
    """Defensa en profundidad: el esquema ya lo rechaza, pero escribir es irreversible."""
    with pytest.raises(ValueError, match="escapa"):
        escribir_en_disco(
            [{"ruta": "../fuera.py", "contenido": "x = 1"}],
            "run-de-prueba",
            directorio_base=tmp_path,
        )

    assert not (tmp_path.parent / "fuera.py").exists()


def test_una_reescritura_retira_los_archivos_obsoletos(tmp_path) -> None:
    """Un router de una entidad renombrada no debe quedar en la imagen (R2-F1)."""
    escribir_en_disco(
        [
            {"ruta": "app/routers/cliente.py", "contenido": "x = 1\n"},
            {"ruta": "app/main.py", "contenido": "x = 1\n"},
        ],
        "run-de-prueba",
        directorio_base=tmp_path,
    )
    otro = tmp_path / "otra-ejecucion" / "a.py"
    otro.parent.mkdir()
    otro.write_text("intacto", encoding="utf-8")

    destino = escribir_en_disco(
        [{"ruta": "app/main.py", "contenido": "x = 2\n"}], "run-de-prueba", directorio_base=tmp_path
    )

    assert not (destino / "app" / "routers").exists()
    assert (destino / "app" / "main.py").read_text(encoding="utf-8") == "x = 2\n"
    assert otro.read_text(encoding="utf-8") == "intacto"


@pytest.mark.parametrize("run_id", ["", ".", "..", "a/b"])
def test_la_escritura_exige_un_subdirectorio_propio(tmp_path, run_id: str) -> None:
    """Sin el, la retirada de obsoletos alcanzaria la raiz de salida."""
    with pytest.raises(ValueError, match="invalido"):
        escribir_en_disco([{"ruta": "x.py", "contenido": ""}], run_id, directorio_base=tmp_path)


# --------------------------------------------------------------------------
# Artefactos escritos a mano, con las claves opcionales ausentes
# --------------------------------------------------------------------------


def test_las_plantillas_toleran_un_pim_sin_las_claves_opcionales() -> None:
    """Un PIM valido puede omitir lo que el esquema declara opcional."""
    pim = copy.deepcopy(pim_valido())
    for operacion in pim["operaciones"]:
        operacion.pop("salida_es_coleccion", None)
        for entrada in operacion.get("entradas", []):
            entrada.pop("tipo_elemento", None)
    psm = copy.deepcopy(psm_valido())
    for tabla in psm["tablas"]:
        for columna in tabla["columnas"]:
            columna.pop("valor_por_defecto", None)

    archivos = render_esqueleto(psm, pim)

    for ruta, contenido in archivos.items():
        if ruta.endswith(".py"):
            ast.parse(contenido)
