# Las transformaciones del pipeline como relaciones QVT

> M4b (A5). Parte de la [conformidad con MDA/OMG](conformidad-omg.md). Decisiones: [ADR‑029](../decisiones/ADR-029-psm-determinista.md)
> (PSM determinista), [ADR‑039](../decisiones/ADR-039-mda-estricto.md) (MDA estricto) y [ADR‑043](../decisiones/ADR-043-conformidad-omg.md).

Las transformaciones modelo a modelo (M2M) del pipeline están escritas en Python, no en un motor QVT. Este documento las
**especifica** en la sintaxis de QVT‑Relations (OMG MOF 2.0 QVT 1.3, formal/16‑06‑03), una relación por regla de mapeo.
Así se puede leer la transformación con la notación del estándar y comprobar, regla a regla, que el código hace lo que dice.

- Los dominios usan los metamodelos de [`metamodelos/`](../../metamodelos): `pim.ecore` y `psm.ecore`, derivados de los
  esquemas (`services/mda/ecore.py`).
- Cada relación termina con su línea **Implementa:**, que nombra la función de Python. `tests/test_mda_documentos.py`
  comprueba que cada función nombrada existe.
- Las transformaciones son de un solo sentido: `checkonly` en el modelo fuente y `enforce` en el destino. El pipeline es
  unidireccional ([ADR‑008](../decisiones/ADR-008-unidireccionalidad-y-trazabilidad.md)).

## 1. PIM → PSM

```qvt
transformation PimAPsm(pim : pim, marcas : psm, psm : psm) {
  key psm::Tabla { nombre };
  key psm::RutaAPI { metodo, ruta };

  -- El PSM es el PIM marcado (MDA Guide 2.0): el estilo (ARQ), las politicas (PATRONES)
  -- y los ajustes fisicos (MarcasPSM) son las marcas.
  top relation ModeloAPsm {
    checkonly domain pim p : PIMCompleto {};
    enforce domain psm s : PSMArtifact {
      pila = PilaTecnologica::fastapi_postgresql,
      estilo_arquitectonico = estiloElegido(),
      estructura_directorios = disposicion(estiloElegido(), p)
    };
  }
```
**Implementa:** `services.transformaciones.pim_a_psm.pim_a_psm`, `services.disposicion.disposicion_de`

```qvt
  -- Una tabla por entidad, en plural, con clave primaria id SERIAL.
  top relation EntidadATabla {
    id : String;
    checkonly domain pim e : EntidadLogica { identificador = id };
    enforce domain psm t : Tabla {
      nombre = plural(id), origen_pim = id,
      columnas = pk : Columna { nombre = 'id', tipo_sql = TipoSQL::SERIAL,
                                clave_primaria = true, nulable = false }
    };
    where { AtributoAColumna(e, t); IdentificadorNaturalAUnica(e, t); }
  }
```
**Implementa:** `services.transformaciones.pim_a_psm._tablas`, `services.transformaciones.pim_a_psm.pluralizar`

```qvt
  -- texto -> VARCHAR(255), entero -> INTEGER, decimal -> NUMERIC(12,2), booleano -> BOOLEAN,
  -- fecha -> DATE, fecha_hora -> TIMESTAMP, mes -> DATE (primer dia), enumeracion -> VARCHAR,
  -- referencia -> INTEGER. El valor inicial es el DEFAULT ('ahora' -> CURRENT_DATE/TIMESTAMP).
  relation AtributoAColumna {
    n : String; tl : TipoLogico; ob : Boolean; vi : String;
    checkonly domain pim a : Atributo { nombre = n, tipo_logico = tl, obligatorio = ob, valor_inicial = vi };
    enforce domain psm t : Tabla {
      columnas = c : Columna { nombre = n, tipo_sql = tipoSql(tl), longitud = longitud(tl, a),
                               nulable = not ob, valor_por_defecto = defecto(vi, tl) }
    };
    where { tl = TipoLogico::enumeracion implies EnumeracionACheck(a, t); }
  }
```
**Implementa:** `services.transformaciones.pim_a_psm._columna_de_atributo`, `services.transformaciones.pim_a_psm._defecto`

```qvt
  relation EnumeracionACheck {
    n : String; vs : Sequence(String);
    checkonly domain pim a : Atributo { nombre = n, valores_admitidos = vs };
    enforce domain psm t : Tabla {
      restricciones = r : Restriccion { tipo = TipoRestriccion::verificacion, expresion = n + ' IN (' + lista(vs) + ')' }
    };
  }
```
**Implementa:** `services.transformaciones.pim_a_psm._check_de_valores`

```qvt
  relation IdentificadorNaturalAUnica {
    ns : Sequence(String);
    checkonly domain pim e : EntidadLogica { identificador_natural = ns };
    enforce domain psm t : Tabla {
      restricciones = r : Restriccion { tipo = TipoRestriccion::unica, expresion = ns->join(', ') }
    };
    when { ns->notEmpty(); }
  }
```
**Implementa:** `services.transformaciones.pim_a_psm._tablas`

```qvt
  -- muchos_a_uno y uno_a_uno: la clave va en el origen (UNIQUE si es uno_a_uno), nula si la
  -- relacion no es obligatoria. uno_a_muchos: la clave va en el destino; si el destino llega
  -- como lista en una operacion del origen (cabecera-detalle), es una composicion: NOT NULL y
  -- CASCADE. El diagrama UML lo dibuja con el rombo (services/mda/diagramas.py).
  top relation RelacionAClaveForanea {
    o, d : String; card : Cardinalidad; obl : Boolean;
    checkonly domain pim r : Relacion { origen = eo : EntidadLogica { identificador = o },
                                        destino = ed : EntidadLogica { identificador = d },
                                        cardinalidad = card, obligatoria = obl };
    enforce domain psm s : PSMArtifact {
      tablas = t : Tabla { nombre = plural(duena(card, o, d)),
        claves_foraneas = fk : ClaveForanea {
          columna = otra(card, o, d) + '_id', tabla_referenciada = plural(otra(card, o, d)),
          columna_referenciada = 'id', al_borrar = alBorrar(card, obl, compuesta(o, d)) } }
    };
    when { card <> Cardinalidad::muchos_a_muchos; }
  }
```
**Implementa:** `services.transformaciones.pim_a_psm._claves_por_entidad`, `services.transformaciones.pim_a_psm.composiciones`

```qvt
  -- muchos_a_muchos: una tabla de union con las dos claves como clave primaria, en CASCADE.
  top relation RelacionNaNATablaDeUnion {
    o, d : String;
    checkonly domain pim r : Relacion { origen = eo : EntidadLogica { identificador = o },
                                        destino = ed : EntidadLogica { identificador = d },
                                        cardinalidad = Cardinalidad::muchos_a_muchos };
    enforce domain psm t : Tabla { nombre = o + '_' + plural(d), origen_pim = o };
  }
```
**Implementa:** `services.transformaciones.pim_a_psm._tablas`

```qvt
  -- Una invariante OCL que compara atributos de la propia fila tiene una sola traduccion:
  -- un CHECK. Las demas (allInstances, roles) quedan para el codigo y el oraculo.
  top relation InvarianteACheck {
    ocl : String; rn : String;
    checkonly domain pim i : Invariante { ocl = ocl, origen_cim = rn };
    enforce domain psm t : Tabla {
      restricciones = r : Restriccion { tipo = TipoRestriccion::verificacion,
                                        expresion = aCheck(ocl), origen_cim = rn }
    };
    when { aCheck(ocl) <> null; }
  }
```
**Implementa:** `services.transformaciones.pim_a_psm.checks_de_invariantes`, `services.ocl.sql.a_check`

```qvt
  -- Cada operacion se expone en una ruta, segun su naturaleza:
  --   creacion POST /recurso (201) . listado GET /recurso . consulta GET /recurso/{clave}
  --   actualizacion PUT o PATCH /recurso/{clave} . eliminacion DELETE /recurso/{clave}
  --   accion POST /recurso/{clave}/nombre
  top relation OperacionARuta {
    id : String; nat : Naturaleza;
    checkonly domain pim op : OperacionDominio { identificador = id, naturaleza = nat,
                                                 entidad_propietaria = e : EntidadLogica {} };
    enforce domain psm ruta : RutaAPI {
      origen_pim = id, metodo = metodo(nat, op), ruta = ruta(nat, op, e), codigo_exito = codigo(nat),
      esquema_entrada = op.entradas.nombre, esquema_salida = salida(op, e)
    };
  }
```
**Implementa:** `services.transformaciones.pim_a_psm._rutas`, `services.transformaciones.pim_a_psm.ruta_de`, `services.transformaciones.pim_a_psm.naturaleza_de`

```qvt
  -- Los contratos de las operaciones viajan al PSM tal cual: el CODE solo lee el PSM (M1).
  top relation ContratosAModeloLogico {
    checkonly domain pim p : PIMCompleto {};
    enforce domain psm s : PSMArtifact {
      modelo_logico = m : ModeloLogicoPSM { resumen = p.resumen, entidades = p.entidades,
                                            relaciones = p.relaciones, operaciones = p.operaciones }
    };
  }
```
**Implementa:** `services.transformaciones.pim_a_psm._modelo_logico`

```qvt
  -- El acceso independiente de la plataforma (roles y permisos) sobre el mecanismo de la
  -- plataforma: inicio de sesion, token HMAC, 401 y 403.
  top relation AccesoASeguridad {
    checkonly domain pim a : AccesoPIM {};
    enforce domain psm s : SeguridadPSM { mecanismo = 'token_hmac', roles = a.roles, permisos = a.permisos };
  }
```
**Implementa:** `services.transformaciones.pim_a_psm._seguridad`

```qvt
  -- Las etiquetas del negocio que la interfaz muestra.
  top relation TerminosAPresentacion {
    checkonly domain pim p : PIMCompleto {};
    enforce domain psm s : PresentacionPSM { dominio = p.dominio, resumen = p.resumen_negocio, etiquetas = p.terminos };
  }
```
**Implementa:** `services.transformaciones.pim_a_psm.pim_a_psm`

```qvt
  -- Marca de la capa PATRONES: una regla de calculo intercambiable (Strategy) sobre las
  -- operaciones que la usan.
  top relation PoliticaStrategy {
    rn : String; ops : Sequence(String);
    checkonly domain marcas e : EstrategiaAplicada { regla = rn, operaciones = ops };
    enforce domain psm p : PoliticaPSM { regla = rn, operaciones = ops };
  }
```
**Implementa:** `services.transformaciones.pim_a_psm._politicas`

```qvt
  -- Marcas fisicas del usuario: tipo, longitud y precision de una columna y al_borrar de una
  -- clave. Se aplican despues de las demas relaciones y sobreviven a cada derivacion; la clave
  -- es la identidad del PIM (entidad.atributo), no el nombre de la tabla.
  top relation MarcaDeColumna {
    k : String;
    checkonly domain marcas m : ColumnasEntrada { key = k, value = mc : MarcaColumna {} };
    enforce domain psm c : Columna { tipo_sql = mc.tipo_sql, longitud = mc.longitud, precision = mc.precision };
    when { admitida(k, mc); }
  }
}
```
**Implementa:** `services.transformaciones.pim_a_psm._aplicar_marcas`

La relación inversa, de una edición humana del PSM a las marcas, no es QVT: compara el PSM editado con el derivado y
acepta solo cambios físicos.
**Implementa:** `services.transformaciones.pim_a_psm.extraer_marcas`

## 2. CIM → PIM

El paso de CIM a PIM **no** es una transformación: es un punto de decisión, y lo escribe el LLM (`agents/pim_agent.py`).
Su resultado se valida contra el CIM (Micro‑QA: trazabilidad y totalidad, `schemas/layers/pim.py`). Después, al aprobarse,
se le añade lo que el CIM ya decidió. Esa parte sí es determinista:

```qvt
transformation CimAPim(cim : cim, pim : pim) {
  top relation DominioYResumen {
    checkonly domain cim c : CIMArtifact {};
    enforce domain pim p : PIMCompleto { dominio = c.dominio, resumen_negocio = c.resumen };
  }
  top relation TerminoAEtiqueta {
    id, t : String;
    checkonly domain cim g : TerminoGlosario { identificador = id, termino = t };
    enforce domain pim p : PIMCompleto { terminos = e : TerminosEntrada { key = id, value = t } };
    when { p.entidades->exists(x | x.identificador = id); }
  }
}
```
**Implementa:** `services.transformaciones.cim_a_pim.ensamblar_pim`

```qvt
  -- Cada actor humano es un rol. Una operacion la ejecuta el actor de su historia (y sus
  -- otros_actores), sumando las historias de otras_historias.
  top relation ActorARol {
    checkonly domain cim a : Actor { identificador = id, nombre = n };
    enforce domain pim r : RolAcceso { identificador = id, nombre = n };
    when { not esSistema(a); }
  }
```
**Implementa:** `services.transformaciones.permisos.permisos_de`

## 3. PSM → código: MOFM2T y Jinja

El modelo a texto (M2T) usa plantillas Jinja2 y no MOFM2T (OMG formal/08‑01‑16), pero con la misma estructura:

| MOFM2T | En el pipeline | Dónde |
|---|---|---|
| `[module]` con su metamodelo | Un directorio de plantillas por pila y estilo | `templates/python_fastapi`, `templates/python_fastapi_hexagonal` |
| `[template public t(e : Tabla)]` | Una plantilla por papel: modelo, esquema, router, servicio, DDL | `app/models/modelo.py.jinja2`, `sql/schema.sql.jinja2`… |
| `[file (ruta)]` | `render(plantilla, ruta)`: un archivo de salida por elemento | `services.m2t_service.render_esqueleto` |
| `[for (x \| c)]`, `[if (cond)]` | `{% for %}`, `{% if %}` | las plantillas |
| `[query]` | Filtros de Jinja | `services/m2t_filtros.py` (`tipo_ddl`, `firma_operacion`…) |
| Redefinición de plantillas (`overrides`) | El estilo hexagonal hereda de por capas y sustituye las que cambian | `HERENCIA_PLANTILLAS` en `services/m2t_service.py` |
| `[protected (id)]`, área protegida | Marcas `# <<<CUERPO>>>` donde va el cuerpo de cada operación | `services.m2t_service.puntos_de_extension` y `ensamblar` |

Las áreas protegidas se rellenan, en este orden:
1. con el cuerpo **derivado del contrato OCL**, cuando tiene una única traducción: `services/transformaciones/cuerpos.py`
   y `ocl_a_python.py`, sin LLM ([ADR‑030](../decisiones/ADR-030-cuerpos-derivados-del-pim.md));
2. si no, con el que escribe el agente de código (`agents/code_agent.py`).

Cada cuerpo registra su origen: `plantilla`, `ocl` o `llm`.
