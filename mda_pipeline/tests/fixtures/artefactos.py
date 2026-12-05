"""Artefactos CIM, PIM y PSM validos y coherentes entre si."""

from __future__ import annotations

import copy
from typing import Any


def cim_valido() -> dict[str, Any]:
    """CIM de referencia: tienda de abarrotes con facturacion."""
    return {
        "dominio": "facturacion para tienda minorista",
        "resumen": (
            "Sistema para registrar ventas, emitir facturas con impuestos y "
            "controlar las existencias de productos de una tienda de abarrotes."
        ),
        "glosario": [
            {
                "termino": "Factura",
                "identificador": "invoice",
                "definicion": "Comprobante de venta emitido al cliente con el detalle de productos.",
                "sinonimos": ["comprobante"],
            },
            {
                "termino": "Producto",
                "identificador": "product",
                "definicion": "Articulo que la tienda ofrece para la venta al publico.",
                "sinonimos": [],
            },
            {
                "termino": "Cliente",
                "identificador": "customer",
                "definicion": "Persona que adquiere productos en la tienda.",
                "sinonimos": ["comprador"],
            },
        ],
        "actores": [
            {
                "identificador": "store_owner",
                "nombre": "Dueno de la tienda",
                "descripcion": "Administra la tienda y es el unico que puede anular facturas.",
                "responsabilidades": ["Anular facturas", "Modificar precios"],
                "registrado_como": None,
            },
            {
                "identificador": "store_clerk",
                "nombre": "Cajero",
                "descripcion": "Atiende la caja durante la tarde y registra las ventas.",
                "responsabilidades": ["Registrar ventas"],
                "registrado_como": None,
            },
        ],
        "historias_usuario": [
            {
                "identificador": "HU-01",
                "actor": "store_clerk",
                "otros_actores": [],
                "necesidad": "Quiero registrar una venta con los productos que lleva el cliente",
                "beneficio": "Para no anotar las ventas a mano en un cuaderno",
                "criterios_aceptacion": ["El total se calcula con el impuesto incluido"],
            },
            {
                "identificador": "HU-02",
                "actor": "store_owner",
                "otros_actores": [],
                "necesidad": "Quiero anular una factura emitida por error",
                "beneficio": "Para mantener la contabilidad correcta",
                "criterios_aceptacion": ["La factura anulada se conserva registrada"],
            },
            {
                "identificador": "HU-03",
                "actor": "store_owner",
                "otros_actores": [],
                "necesidad": "Quiero ver el total vendido al final del dia",
                "beneficio": "Para saber que productos reponer",
                "criterios_aceptacion": ["El reporte muestra el monto y el numero de facturas"],
            },
        ],
        "reglas_negocio": [
            {
                "identificador": "RN-01",
                "enunciado": "El numero de factura debe ser unico y no puede reutilizarse nunca.",
                "tipo": "restriccion",
                "terminos_glosario": ["invoice"],
            },
            {
                "identificador": "RN-02",
                "enunciado": "No se puede vender un producto cuya existencia disponible sea cero.",
                "tipo": "validacion",
                "terminos_glosario": ["product"],
            },
        ],
        "requisitos_funcionales": [
            {
                "identificador": "RF-01",
                "enunciado": "El sistema debe registrar ventas y emitir su factura.",
                "criterios_aceptacion": [
                    "Al registrar una venta se emite una factura con el total e impuesto",
                    "No se puede vender un producto sin existencias",
                ],
                "historias": ["HU-01"],
            },
            {
                "identificador": "RF-02",
                "enunciado": "El sistema debe permitir anular facturas y resumir las ventas del dia.",
                "criterios_aceptacion": [
                    "Una factura anulada sigue consultable y figura como anulada",
                    "El resumen del dia muestra el monto vendido y el numero de facturas",
                ],
                "historias": ["HU-02", "HU-03"],
            },
        ],
        "requisitos_no_funcionales": [
            {
                "identificador": "RNF-01",
                "categoria": "seguridad",
                "enunciado": "Solo el dueno de la tienda puede anular facturas.",
                "criterio_medible": None,
            },
        ],
        "fuera_de_alcance": [],
    }


def requisitos_validos() -> dict[str, Any]:
    """Lista aprobada en el primer paso del CIM (ADR-027): la de `cim_valido()`."""
    from schemas.layers.cim import requisitos_de_cim

    return {
        **requisitos_de_cim(cim_valido()),
        "alcance_del_negocio": {"en_alcance": True, "actividad": "tienda de barrio", "motivo": None},
    }


def negocio_valido() -> dict[str, Any]:
    """Modelo del negocio que genera el segundo paso: ensamblado con
    `requisitos_validos()` da exactamente `cim_valido()`."""
    cim = cim_valido()
    realiza: dict[str, list[str]] = {}
    for rf in cim["requisitos_funcionales"]:
        for hu in rf["historias"]:
            realiza.setdefault(hu, []).append(rf["identificador"])
    for historia in cim["historias_usuario"]:
        historia["requisitos"] = realiza[historia["identificador"]]
    del cim["requisitos_funcionales"], cim["requisitos_no_funcionales"], cim["fuera_de_alcance"]
    return cim


def pim_valido() -> dict[str, Any]:
    """PIM de referencia, trazable al CIM de `cim_valido()`."""
    return {
        "resumen": (
            "Modelo logico de facturacion: facturas asociadas a clientes, con "
            "productos cuyas existencias se descuentan al registrar la venta."
        ),
        "entidades": [
            {
                "identificador": "invoice",
                "descripcion": "Comprobante de venta con su detalle y total calculado.",
                "atributos": [
                    {
                        "nombre": "invoice_number",
                        "tipo_logico": "texto",
                        "obligatorio": True,
                        "descripcion": "Numero secuencial unico del comprobante.",
                        "valores_admitidos": [],
                    },
                    {
                        "nombre": "issue_date",
                        "tipo_logico": "fecha_hora",
                        "obligatorio": True,
                        "descripcion": "Momento en que se emitio la factura.",
                        "valores_admitidos": [],
                        "valor_inicial": "ahora",
                    },
                    {
                        "nombre": "total_amount",
                        "tipo_logico": "decimal",
                        "obligatorio": True,
                        "descripcion": "Monto total con impuesto incluido.",
                        "valores_admitidos": [],
                    },
                    {
                        "nombre": "status",
                        "tipo_logico": "enumeracion",
                        "obligatorio": True,
                        "descripcion": "Situacion del comprobante.",
                        "valores_admitidos": ["emitida", "anulada"],
                        "valor_inicial": "emitida",
                    },
                ],
                "identificador_natural": ["invoice_number"],
            },
            {
                "identificador": "product",
                "descripcion": "Articulo disponible para la venta con su existencia actual.",
                "atributos": [
                    {
                        "nombre": "name",
                        "tipo_logico": "texto",
                        "obligatorio": True,
                        "descripcion": "Nombre comercial del articulo.",
                        "valores_admitidos": [],
                    },
                    {
                        "nombre": "unit_price",
                        "tipo_logico": "decimal",
                        "obligatorio": True,
                        "descripcion": "Precio de venta por unidad.",
                        "valores_admitidos": [],
                    },
                    {
                        "nombre": "stock_quantity",
                        "tipo_logico": "entero",
                        "obligatorio": True,
                        "descripcion": "Unidades disponibles en la tienda.",
                        "valores_admitidos": [],
                    },
                ],
                "identificador_natural": [],
            },
            {
                "identificador": "customer",
                "descripcion": "Persona que adquiere productos y puede solicitar factura.",
                "atributos": [
                    {
                        "nombre": "full_name",
                        "tipo_logico": "texto",
                        "obligatorio": True,
                        "descripcion": "Nombre completo del cliente.",
                        "valores_admitidos": [],
                    },
                    {
                        "nombre": "tax_id",
                        "tipo_logico": "texto",
                        "obligatorio": True,
                        "descripcion": "Cedula o registro tributario del cliente.",
                        "valores_admitidos": [],
                    },
                ],
                "identificador_natural": ["tax_id"],
            },
        ],
        "relaciones": [
            {
                "identificador": "REL-01",
                "origen": "invoice",
                "destino": "customer",
                "cardinalidad": "uno_a_uno",
                "obligatoria": False,
                "descripcion": "Una factura puede identificar al cliente que la solicito.",
            },
            {
                "identificador": "REL-02",
                "origen": "invoice",
                "destino": "product",
                "cardinalidad": "muchos_a_muchos",
                "obligatoria": True,
                "descripcion": "Una factura detalla los productos vendidos.",
            },
        ],
        "operaciones": [
            {
                "identificador": "OP-01",
                "nombre": "register_sale",
                "origen_cim": "HU-01",
                "entidad_propietaria": "invoice",
                "descripcion": "Registra una venta y emite el comprobante correspondiente.",
                "entradas": [
                    {
                        "nombre": "product_lines",
                        "tipo_logico": "lista",
                        "tipo_elemento": "product",
                        "obligatorio": True,
                        "descripcion": "Productos y cantidades vendidas.",
                    },
                    {
                        "nombre": "customer_id",
                        "tipo_logico": "referencia",
                        "tipo_elemento": None,
                        "obligatorio": False,
                        "descripcion": "Cliente que solicita factura, si la pide.",
                    },
                ],
                "salida": "La factura emitida con su total calculado",
                "salida_es_coleccion": False,
                "naturaleza": "creacion",
                "resultado": [
                    {"nombre": "invoice_number", "tipo_logico": "texto", "descripcion": "Numero de la factura emitida."},
                    {"nombre": "total_amount", "tipo_logico": "decimal", "descripcion": "Total de la venta."},
                ],
                "precondiciones": ["Cada producto tiene existencia suficiente"],
                "postcondiciones": [
                    "La existencia de cada producto se reduce en la cantidad vendida"
                ],
            },
            {
                "identificador": "OP-02",
                "nombre": "void_invoice",
                "origen_cim": "HU-02",
                "entidad_propietaria": "invoice",
                "descripcion": "Anula una factura emitida por error conservando el registro.",
                "entradas": [
                    {
                        "nombre": "invoice_number",
                        "tipo_logico": "texto",
                        "tipo_elemento": None,
                        "obligatorio": True,
                        "descripcion": "Numero de la factura a anular.",
                    }
                ],
                "salida": "La factura con estado anulada",
                "salida_es_coleccion": False,
                "naturaleza": "eliminacion",
                "resultado": [
                    {"nombre": "invoice_number", "tipo_logico": "texto", "descripcion": "Numero de la factura anulada."},
                    {"nombre": "status", "tipo_logico": "enumeracion", "descripcion": "Estado final: anulada."},
                ],
                "precondiciones": ["La factura existe y no esta anulada"],
                "postcondiciones": ["La factura queda con estado anulada y se conserva"],
            },
            {
                "identificador": "OP-03",
                "nombre": "summarize_daily_sales",
                "origen_cim": "HU-03",
                "entidad_propietaria": "invoice",
                "descripcion": "Resume el total vendido y las facturas emitidas en un dia.",
                "entradas": [
                    {
                        "nombre": "report_date",
                        "tipo_logico": "fecha",
                        "tipo_elemento": None,
                        "obligatorio": True,
                        "descripcion": "Dia a resumir.",
                    }
                ],
                "salida": "Monto total vendido y numero de facturas emitidas",
                "salida_es_coleccion": False,
                "naturaleza": "consulta",
                "resultado": [
                    {"nombre": "total_amount", "tipo_logico": "decimal", "descripcion": "Total vendido en el dia."},
                    {"nombre": "invoice_count", "tipo_logico": "entero", "descripcion": "Facturas emitidas en el dia."},
                ],
                "precondiciones": ["El dia solicitado no es futuro"],
                "postcondiciones": ["No se modifica ningun dato del sistema"],
            },
        ],
    }


def psm_valido() -> dict[str, Any]:
    """PSM de referencia, trazable al PIM de `pim_valido()`."""
    return {
        "pila": "fastapi_postgresql",
        "justificacion_pila": (
            "FastAPI con PostgreSQL ofrece validacion por esquemas y garantias "
            "transaccionales, necesarias para la integridad de la facturacion."
        ),
        "tablas": [
            {
                "nombre": "invoices",
                "origen_pim": "invoice",
                "columnas": [
                    {
                        "nombre": "id",
                        "tipo_sql": "SERIAL",
                        "longitud": None,
                        "precision": None,
                        "nulable": False,
                        "clave_primaria": True,
                        "valor_por_defecto": None,
                        "descripcion": "Identificador interno de la factura.",
                    },
                    {
                        "nombre": "invoice_number",
                        "tipo_sql": "VARCHAR",
                        "longitud": 20,
                        "precision": None,
                        "nulable": False,
                        "clave_primaria": False,
                        "valor_por_defecto": None,
                        "descripcion": "Numero secuencial unico del comprobante.",
                    },
                    {
                        "nombre": "customer_id",
                        "tipo_sql": "INTEGER",
                        "longitud": None,
                        "precision": None,
                        "nulable": True,
                        "clave_primaria": False,
                        "valor_por_defecto": None,
                        "descripcion": "Cliente asociado, si solicito factura.",
                    },
                    {
                        "nombre": "total_amount",
                        "tipo_sql": "NUMERIC",
                        "longitud": None,
                        "precision": "12,2",
                        "nulable": False,
                        "clave_primaria": False,
                        "valor_por_defecto": None,
                        "descripcion": "Monto total con impuesto incluido.",
                    },
                    {
                        "nombre": "status",
                        "tipo_sql": "VARCHAR",
                        "longitud": 10,
                        "precision": None,
                        "nulable": False,
                        "clave_primaria": False,
                        "valor_por_defecto": {"clase": "literal", "valor": "emitida"},
                        "descripcion": "Situacion del comprobante: emitida o anulada.",
                    },
                ],
                "claves_foraneas": [
                    {
                        "columna": "customer_id",
                        "tabla_referenciada": "customers",
                        "columna_referenciada": "id",
                        "al_borrar": "RESTRICT",
                    }
                ],
                "restricciones": [
                    {
                        "nombre": "uq_invoice_number",
                        "tipo": "unica",
                        "expresion": "invoice_number",
                        "origen_cim": "RN-01",
                    }
                ],
            },
            {
                "nombre": "products",
                "origen_pim": "product",
                "columnas": [
                    {
                        "nombre": "id",
                        "tipo_sql": "SERIAL",
                        "longitud": None,
                        "precision": None,
                        "nulable": False,
                        "clave_primaria": True,
                        "valor_por_defecto": None,
                        "descripcion": "Identificador interno del producto.",
                    },
                    {
                        "nombre": "stock_quantity",
                        "tipo_sql": "INTEGER",
                        "longitud": None,
                        "precision": None,
                        "nulable": False,
                        "clave_primaria": False,
                        "valor_por_defecto": {"clase": "literal", "valor": "0"},
                        "descripcion": "Unidades disponibles en la tienda.",
                    },
                ],
                "claves_foraneas": [],
                "restricciones": [
                    {
                        "nombre": "ck_stock_no_negativo",
                        "tipo": "verificacion",
                        "expresion": "stock_quantity >= 0",
                        "origen_cim": "RN-02",
                    }
                ],
            },
            {
                "nombre": "customers",
                "origen_pim": "customer",
                "columnas": [
                    {
                        "nombre": "id",
                        "tipo_sql": "SERIAL",
                        "longitud": None,
                        "precision": None,
                        "nulable": False,
                        "clave_primaria": True,
                        "valor_por_defecto": None,
                        "descripcion": "Identificador interno del cliente.",
                    },
                    {
                        "nombre": "tax_id",
                        "tipo_sql": "VARCHAR",
                        "longitud": 13,
                        "precision": None,
                        "nulable": False,
                        "clave_primaria": False,
                        "valor_por_defecto": None,
                        "descripcion": "Cedula o registro tributario.",
                    },
                ],
                "claves_foraneas": [],
                "restricciones": [],
            },
        ],
        "rutas": [
            {
                "metodo": "POST",
                "ruta": "/sales",
                "origen_pim": "OP-01",
                "descripcion": "Registra una venta y emite la factura correspondiente.",
                "esquema_entrada": ["product_lines", "customer_id"],
                "esquema_salida": ["invoice_number", "total_amount"],
                "campos_derivados": [],
                "codigo_exito": 201,
            },
            {
                "metodo": "DELETE",
                "ruta": "/invoices/{invoice_number}",
                "origen_pim": "OP-02",
                "descripcion": "Anula una factura conservando su registro historico.",
                "esquema_entrada": ["invoice_number"],
                "esquema_salida": ["invoice_number", "status"],
                "campos_derivados": [],
                "codigo_exito": 200,
            },
            {
                "metodo": "GET",
                "ruta": "/reports/daily",
                "origen_pim": "OP-03",
                "descripcion": "Resume el total vendido y las facturas de un dia.",
                "esquema_entrada": ["report_date"],
                "esquema_salida": ["total_amount", "invoice_count"],
                "campos_derivados": [
                    {
                        "nombre": "invoice_count",
                        "tipo_logico": "entero",
                        "descripcion": "Numero de facturas emitidas en el dia.",
                    }
                ],
                "codigo_exito": 200,
            },
        ],
        "estructura_directorios": [
            "app/main.py",
            "app/models/invoice.py",
            "app/routers/sales.py",
        ],
    }


def cuerpos_validos() -> dict[str, Any]:
    """Cuerpos de operacion tal como el modelo debe devolverlos."""
    return {
        "cuerpos": [
            {
                "origen_pim": "OP-01",
                "codigo": (
                    "def register_sale(\n"
                    "    session: Session,\n"
                    "    product_lines: list[dict],\n"
                    "    customer_id: int | None = None,\n"
                    ") -> dict:\n"
                    '    """Registra una venta y emite su factura."""\n'
                    "    if not product_lines:\n"
                    '        raise ValueError("La venta debe tener al menos una linea.")\n'
                    "    total = sum(\n"
                    '        (Decimal(str(linea.get("unit_price", "0"))) for linea in product_lines),\n'
                    '        Decimal("0.00"),\n'
                    "    )\n"
                    "    numero = session.query(Invoice).count() + 1\n"
                    "    factura = Invoice(\n"
                    '        invoice_number=f"F-{numero:06d}",\n'
                    "        total_amount=total,\n"
                    "    )\n"
                    "    session.add(factura)\n"
                    "    session.commit()\n"
                    '    return {"id": factura.id, "invoice_number": factura.invoice_number,\n'
                    '            "issue_date": factura.issue_date, "status": factura.status,\n'
                    '            "total_amount": factura.total_amount}\n'
                ),
                "imports": ["from decimal import Decimal"],
            },
            {
                "origen_pim": "OP-02",
                "codigo": (
                    "def void_invoice(session: Session, invoice_number: str) -> dict:\n"
                    '    """Anula una factura conservando su registro."""\n'
                    "    factura = (\n"
                    "        session.query(Invoice)\n"
                    "        .filter(Invoice.invoice_number == invoice_number)\n"
                    "        .one_or_none()\n"
                    "    )\n"
                    "    if factura is None:\n"
                    '        raise ValueError("La factura no existe.")\n'
                    '    factura.status = "anulada"\n'
                    "    session.commit()\n"
                    '    return {"invoice_number": invoice_number, "status": "anulada"}\n'
                ),
                "imports": [],
            },
            {
                "origen_pim": "OP-03",
                "codigo": (
                    "def summarize_daily_sales(session: Session, report_date: date) -> dict:\n"
                    '    """Resume el total vendido en un dia."""\n'
                    "    if report_date is None:\n"
                    '        raise ValueError("La fecha del reporte es obligatoria.")\n'
                    "    facturas = session.query(Invoice).all()\n"
                    '    total = sum((f.total_amount for f in facturas), Decimal("0.00"))\n'
                    '    return {"total_amount": total, "invoice_count": len(facturas)}\n'
                ),
                "imports": ["from datetime import date", "from decimal import Decimal"],
            },
        ]
    }


def psm_hexagonal() -> dict[str, Any]:
    """El mismo PSM, generado con la arquitectura hexagonal que eligio el usuario."""
    psm = psm_valido()
    psm["estilo_arquitectonico"] = "hexagonal"
    return psm


def cuerpos_hexagonales() -> dict[str, Any]:
    """Casos de uso como el modelo debe escribirlos en la arquitectura hexagonal."""
    return {
        "cuerpos": [
            {
                "origen_pim": "OP-01",
                "codigo": (
                    "def register_sale(\n"
                    "    uow: UnidadDeTrabajo,\n"
                    "    product_lines: list[dict],\n"
                    "    customer_id: int | None = None,\n"
                    ") -> dict:\n"
                    '    """Registra una venta y emite su factura."""\n'
                    "    if not product_lines:\n"
                    '        raise ValueError("La venta debe tener al menos una linea.")\n'
                    "    total = sum(\n"
                    '        (Decimal(str(linea.get("unit_price", "0"))) for linea in product_lines),\n'
                    '        Decimal("0.00"),\n'
                    "    )\n"
                    "    numero = len(uow.invoices.listar()) + 1\n"
                    "    factura = uow.invoices.agregar(\n"
                    '        Invoice(invoice_number=f"F-{numero:06d}", total_amount=total, customer_id=customer_id)\n'
                    "    )\n"
                    "    uow.commit()\n"
                    '    return {"id": factura.id, "invoice_number": factura.invoice_number, "customer_id": factura.customer_id, "status": factura.status, "total_amount": factura.total_amount}\n'
                ),
                "imports": ["from decimal import Decimal"],
            },
            {
                "origen_pim": "OP-02",
                "codigo": (
                    "def void_invoice(uow: UnidadDeTrabajo, invoice_number: str) -> dict:\n"
                    '    """Anula una factura conservando su registro."""\n'
                    "    encontradas = uow.invoices.listar(invoice_number=invoice_number)\n"
                    "    if not encontradas:\n"
                    '        raise ValueError("La factura no existe.")\n'
                    "    factura = encontradas[0]\n"
                    '    factura.status = "anulada"\n'
                    "    uow.invoices.actualizar(factura)\n"
                    "    uow.commit()\n"
                    '    return {"invoice_number": invoice_number, "status": "anulada"}\n'
                ),
                "imports": [],
            },
            {
                "origen_pim": "OP-03",
                "codigo": (
                    "def summarize_daily_sales(uow: UnidadDeTrabajo, report_date: date) -> dict:\n"
                    '    """Resume el total vendido en un dia."""\n'
                    "    if report_date is None:\n"
                    '        raise ValueError("La fecha del reporte es obligatoria.")\n'
                    "    facturas = uow.invoices.listar()\n"
                    '    total = sum((f.total_amount or Decimal("0") for f in facturas), Decimal("0.00"))\n'
                    '    return {"total_amount": total, "invoice_count": len(facturas)}\n'
                ),
                "imports": ["from decimal import Decimal"],
            },
        ]
    }


def code_hexagonal() -> dict[str, Any]:
    """Artefacto de codigo hexagonal, ensamblado con el motor real como `code_valido`."""
    from services.m2t_service import ensamblar, puntos_de_extension, render_esqueleto

    psm = psm_hexagonal()
    pim = pim_valido()
    archivos = ensamblar(
        render_esqueleto(psm, pim), cuerpos_hexagonales()["cuerpos"], puntos_de_extension(psm, pim)
    )
    return {"pila": psm["pila"], "estilo_arquitectonico": "hexagonal", "archivos": archivos}


def patrones_valido() -> dict[str, Any]:
    """Decision de patrones coherente con `cim_valido()`, que no tiene reglas de calculo."""
    return {
        "resumen": (
            "Su sistema no tiene reglas de calculo que convenga volver intercambiables: "
            "las reglas son restricciones y validaciones, que se comprueban en cada operacion."
        ),
        "estrategias": [],
        "descartadas": [],
    }


def cim_con_calculo() -> dict[str, Any]:
    """`cim_valido()` con una regla de calculo: el IVA del total de la venta."""
    cim = cim_valido()
    cim["reglas_negocio"].append(
        {
            "identificador": "RN-03",
            "enunciado": "El total de la factura incluye el IVA del 15% sobre el subtotal.",
            "tipo": "calculo",
            "terminos_glosario": ["invoice"],
        }
    )
    # El negocio dice, fuera de la regla, que la tasa cambia: lo que justifica Strategy (R2-F3b).
    cim.setdefault("requisitos_no_funcionales", []).append(
        {
            "identificador": "RNF-02",
            "categoria": "mantenibilidad",
            "enunciado": "La tasa del IVA cambia cuando lo dispone la ley y algunos productos estan exentos.",
            "criterio_medible": None,
        }
    )
    return cim


def patrones_con_estrategia() -> dict[str, Any]:
    """Strategy sobre la regla del IVA, que aplica el registro de la venta (OP-01)."""
    return {
        "resumen": (
            "Conviene que el calculo del IVA sea una politica intercambiable: si la tasa "
            "cambia, se sustituye la politica sin tocar el registro de ventas."
        ),
        "estrategias": [
            {
                "regla": "RN-03",
                "operaciones": ["OP-01"],
                "justificacion": "La tasa del IVA la fija la ley y puede cambiar; el registro de ventas no deberia cambiar con ella.",
                "variantes": ["IVA general del 15 %", "Productos exentos de IVA"],
                "evidencia": "La tasa del IVA cambia cuando lo dispone la ley",
            }
        ],
        "descartadas": [],
    }


def cuerpos_con_politica(estilo: str = "por_capas") -> dict[str, Any]:
    """Los cuerpos del estilo, con OP-01 aplicando el IVA por su politica y la politica escrita."""
    cuerpos = copy.deepcopy(
        cuerpos_hexagonales() if estilo == "hexagonal" else cuerpos_validos()
    )
    paquete = "app.domain.politicas" if estilo == "hexagonal" else "app.politicas"
    registro = cuerpos["cuerpos"][0]
    registro["codigo"] = registro["codigo"].replace(
        "    numero =", "    total = politica_vigente(subtotal=total)\n    numero =", 1
    )
    registro["imports"].append(f"from {paquete}.rn_03 import politica_vigente")
    cuerpos["politicas"] = [
        {
            "origen_cim": "RN-03",
            "codigo": (
                "def rn_03_estandar(subtotal: Decimal) -> Decimal:\n"
                '    """IVA del 15% sobre el subtotal."""\n'
                '    return (subtotal * Decimal("1.15")).quantize(Decimal("0.01"))\n'
            ),
            "imports": ["from decimal import Decimal"],
        }
    ]
    return cuerpos


def code_con_politica(estilo: str = "por_capas") -> dict[str, Any]:
    """Artefacto de codigo con la politica del IVA, ensamblado con el motor real."""
    from services.m2t_service import ensamblar, puntos_de_extension, render_esqueleto

    psm = psm_hexagonal() if estilo == "hexagonal" else psm_valido()
    pim = pim_valido()
    patrones = patrones_con_estrategia()
    for estrategia in patrones["estrategias"]:
        estrategia["enunciado"] = "El total de la factura incluye el IVA del 15% sobre el subtotal."
    cuerpos = cuerpos_con_politica(estilo)
    archivos = ensamblar(
        render_esqueleto(psm, pim, patrones),
        cuerpos["cuerpos"] + cuerpos["politicas"],
        puntos_de_extension(psm, pim, patrones),
    )
    return {"pila": psm["pila"], "estilo_arquitectonico": estilo, "archivos": archivos}


def arq_valido() -> dict[str, Any]:
    """Decision arquitectonica coherente con `cim_valido()` y `pim_valido()`."""
    return {
        "estilo_recomendado": "por_capas",
        "justificacion": (
            "La tienda necesita registrar ventas, anular facturas y ver el resumen del "
            "dia: pocas entidades y operaciones directas sobre ellas. Una arquitectura "
            "por capas lo resuelve con menos archivos y es mas facil de mantener; la "
            "hexagonal anadiria puertos y adaptadores que hoy no aportan valor."
        ),
        "factores": [
            {
                "referencia": "HU-01",
                "observacion": "Registrar una venta es una operacion directa de alta.",
                "favorece": "por_capas",
            },
            {
                "referencia": "RN-01",
                "observacion": "El calculo del impuesto es una regla con peso propio.",
                "favorece": "hexagonal",
            },
            {
                "referencia": "invoice",
                "observacion": "Solo tres entidades con relaciones sencillas entre ellas.",
                "favorece": "por_capas",
            },
            {
                "referencia": "RNF-01",
                "observacion": "Restringir la anulacion al dueno no exige aislar el dominio.",
                "favorece": "por_capas",
            },
        ],
        "evaluaciones": [
            {
                "estilo": "por_capas",
                "adecuacion": "alta",
                "ventajas": ["Menos archivos y menos indirecciones"],
                "desventajas": ["Las reglas quedan cerca del acceso a datos"],
            },
            {
                "estilo": "hexagonal",
                "adecuacion": "media",
                "ventajas": ["Reglas de impuestos aisladas y faciles de probar"],
                "desventajas": ["Mas estructura de la que un sistema de tres entidades necesita"],
            },
        ],
    }


def code_valido() -> dict[str, Any]:
    """Artefacto de codigo completo, ensamblado como lo hace el pipeline."""
    from services.m2t_service import ensamblar, puntos_de_extension, render_esqueleto

    psm = psm_valido()
    pim = pim_valido()
    esqueleto = render_esqueleto(psm, pim)
    archivos = ensamblar(
        esqueleto, cuerpos_validos()["cuerpos"], puntos_de_extension(psm, pim)
    )
    return {
        "pila": psm["pila"],
        "estilo_arquitectonico": "por_capas",
        "archivos": archivos,
    }


def con_cambio(artefacto: dict[str, Any], **_: Any) -> dict[str, Any]:
    """Copia profunda de un artefacto, para mutarlo sin afectar a las demas pruebas."""
    return copy.deepcopy(artefacto)
