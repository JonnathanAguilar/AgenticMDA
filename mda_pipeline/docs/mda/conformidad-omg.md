# Conformidad con MDA y la pila de la OMG

> M4b (A6). Decisión: [ADR‑043](../decisiones/ADR-043-conformidad-omg.md). Documentos de detalle:
> [el subconjunto de OCL](ocl.md) y [las transformaciones como relaciones QVT](qvt-pim-psm.md).

El pipeline aplica MDA (OMG, *MDA Guide* rev. 2.0, ormsc/14‑06‑01) con una cadena CIM → PIM → PSM → código. Cada paso lee
**solo** el modelo anterior ([ADR‑039](../decisiones/ADR-039-mda-estricto.md)). El núcleo describe sus metamodelos con
Pydantic y guarda los modelos en JSON, porque es lo que los LLM generan y lo que el Micro‑QA verifica. Sobre ese núcleo, una
capa aditiva (`services/mda/`) deriva de los mismos esquemas los artefactos de la pila de la OMG: metamodelos en Ecore (EMOF),
modelos en XMI y diagramas en UML. Con eso la conformidad se puede comprobar con herramientas del estándar, como Eclipse EMF.

## Correspondencias

| Concepto MDA/OMG | Implementación | Por qué así | Evidencia |
|---|---|---|---|
| **CIM** (modelo independiente de la computación) | `CIMArtifact`: requisitos aprobados, glosario, actores, historias y reglas de negocio | El negocio en sus términos, sin decisiones técnicas; lo produce el LLM en dos pasos que el usuario aprueba (ADR‑027) | `schemas/layers/cim.py`, `metamodelos/cim.ecore`, `cim.xmi` de cada corrida |
| **PIM** (modelo independiente de la plataforma) | `PIMCompleto`: entidades, relaciones, operaciones con contrato OCL, acceso y términos | Lógico y sin tipos SQL ni rutas. El LLM escribe la parte que exige decidir; lo demás se deriva del CIM | `schemas/layers/pim.py`, `metamodelos/pim.ecore`, `tests/test_mda_estricto.py` |
| **PSM** (modelo específico de la plataforma) | `PSMArtifact`: tablas, claves, CHECK, rutas, seguridad y el `modelo_logico` | El PIM marcado y refinado para FastAPI + PostgreSQL; se deriva sin LLM (ADR‑029) | `schemas/layers/psm.py`, `metamodelos/psm.ecore`, `tests/test_pim_a_psm.py` |
| **MOF / EMOF** (metamodelos) | Esquemas Pydantic como fuente; Ecore derivado de ellos | Pydantic da el JSON Schema que el proveedor del LLM respeta por construcción. Ecore es EMOF, de modo que el `.ecore` se abre en Eclipse | `services/mda/ecore.py`, `metamodelos/*.ecore`, `tests/test_mda_ecore.py` (sincronía y cobertura de cada campo) |
| Referencias MOF | `Relacion.origen` y `destino`, `OperacionDominio.entidad_propietaria` y `ClaveForanea.tabla_referenciada` son `EReference` sin contención | El JSON guarda identificadores; en el modelo MOF son referencias a objetos | `ecore.REFERENCIAS`; en el XMI, `origen="//@entidades.0"` |
| **XMI** (intercambio) | `a_xmi` y `desde_xmi`, sobre los metamodelos Ecore | Formato de intercambio de la OMG; el viaje JSON → XMI → JSON no pierde nada | `services/mda/xmi.py`, `tests/test_mda_xmi.py` (fixtures y las corridas de M4) |
| **UML** (notación) | Diagrama de clases del PIM y diagrama E‑R del PSM (Mermaid); la UI dibuja ambos en UML | Notación estándar para leer los modelos; Mermaid se ve en GitHub, VS Code y Notion | `services/mda/diagramas.py`, `mda_ui/src/lib/modelo-visual.ts`, `tests/test_mda_diagramas.py` |
| **OCL** (restricciones) | Subconjunto de OCL 2.4 en invariantes, precondiciones y postcondiciones | Lo que el texto libre no permitía verificar: que una regla hable de cosas que existen, con tipos coherentes | [ocl.md](ocl.md), `services/ocl/`, `tests/test_ocl.py` |
| **QVT** (M2M) | PIM → PSM en Python, especificado como relaciones QVT‑Relations | Una función pura por regla, probada; la especificación permite leerla con la notación del estándar | [qvt-pim-psm.md](qvt-pim-psm.md), `services/transformaciones/pim_a_psm.py`, `tests/test_mda_documentos.py` |
| **MOFM2T** (M2T) | Plantillas Jinja2 con áreas protegidas para los cuerpos | La misma estructura que MOFM2T (módulo, plantilla, archivo, área protegida) con un motor maduro | `templates/`, `services/m2t_service.py`, [qvt-pim-psm.md §3](qvt-pim-psm.md#3-psm--código-mofm2t-y-jinja) |
| **Marcas** (MDA Guide) | El estilo (capa ARQ), las políticas Strategy (capa PATRONES) y los ajustes físicos (`MarcasPSM`) | Lo que el usuario decide sobre el PIM para obtener el PSM; las marcas sobreviven a cada nueva derivación | `pim_a_psm(estilo, marcas, patrones)`, `extraer_marcas`, `tests/test_pim_a_psm.py` |
| **Un PIM, varios PSM** | El mismo PIM da un PSM por capas y uno hexagonal | Es la promesa de MDA: la independencia de la plataforma se demuestra cambiando la marca | `templates/python_fastapi_hexagonal`, `tests/test_hexagonal.py` |
| **Trazabilidad** entre modelos | `origen_cim` (operación → historia, invariante → regla) y `origen_pim` (tabla → entidad, ruta → operación), con totalidad comprobada | Ninguna historia se pierde y nada se inventa: lo verifica el Micro‑QA de cada capa. En Ecore son atributos anotados como traza | `schemas/layers/pim.py` y `psm.py` (validadores de trazabilidad), `ecore.TRAZAS`, `tests/test_trazabilidad.py` |

## Ejemplo: el PIM del caso simple (regresión de M4, c6)

El diagrama lo genera `diagrama_pim` desde `diagnostico/regresion/M4/simple/c6/pim.json`, sin editarlo a mano.

```mermaid
classDiagram
  direction LR
  class category {
    <<entity>>
    +name: texto [1]
    +register_category(name: texto) category
  }
  class product {
    <<entity>>
    +product_code: texto [1]
    +name: texto [1]
    +sale_price: decimal [1]
    +stock: entero [1] = 0
    +register_product(category_id: referencia, product_code: texto, name: texto, sale_price: decimal, stock: entero) product
    +list_products_by_category(category_id: referencia) lista~resultado~
  }
  class stock_movement {
    <<entity>>
    +movement_type: enumeracion [1]
    +movement_quantity: entero [1]
    +movement_date: fecha [1]
    +register_stock_entry(product_id: referencia, movement_quantity: entero, movement_date: fecha) stock_movement
    +register_stock_exit(product_id: referencia, movement_quantity: entero, movement_date: fecha) stock_movement
    +list_movements_by_product(product_id: referencia) lista~resultado~
  }
  product "*" --> "1" category : REL-01
  stock_movement "*" --> "1" product : REL-02
  note for category "inv RN-01: category.allInstances()->isUnique(c | c.name)"
  note for product "inv RN-02: product.allInstances()->isUnique(p | p.product_code)\ninv RN-07: self.stock >= 0"
  note for stock_movement "inv RN-04: self.movement_quantity > 0"
```

## Dónde están los artefactos de cada ejecución

| Salida | Qué trae |
|---|---|
| `diagnostico/<raiz>/<nivel>/<corrida>/` (`diagnostico/comun.volcar`) | `cim.xmi`, `pim.xmi`, `psm.xmi`, `pim.mmd` y `psm.mmd`, junto a los JSON |
| `mda_proyectos/<proyecto>/modelos/` (`services/proyectos.guardar_proyecto`) | Lo mismo, más `cim.ecore`, `pim.ecore` y `psm.ecore`: la carpeta se abre en Eclipse sin nada más |
| API | `GET /runs/{id}/artifacts/{CIM\|PIM\|PSM}/xmi`, `GET /runs/{id}/artifacts/{PIM\|PSM}/mmd` y `GET /metamodelos/{capa}.ecore` |
| UI | En las vistas del PIM y del PSM de una ejecución: descargar `.xmi`, `.ecore` y `.mmd` |

Los `.ecore` de `metamodelos/` no se editan a mano. Si cambia un esquema, se regeneran con
`python scripts/generar_ecore.py`; `tests/test_mda_ecore.py` falla mientras no coincidan.

## Comprobación manual en Eclipse EMF (opcional)

1. Instalar **Eclipse Modeling Tools** (incluye EMF y el *Sample Reflective Ecore Model Editor*).
2. Crear un proyecto general (*File → New → Project → General → Project*) y copiar en él la carpeta `modelos/` de un
   proyecto generado, o `metamodelos/*.ecore` junto con los `.xmi` de una corrida.
3. Abrir `pim.ecore` con el *Sample Ecore Model Editor*. Se ven el paquete `pim`, sus clases, enumeraciones y referencias.
   *Validate* sobre el paquete comprueba que el metamodelo esté bien formado.
4. Sobre `pim.ecore`, *clic derecho → Register EPackages* (o registrar el `nsURI`, `http://ucuenca.edu.ec/agenticmda/pim`).
   En el PSM, registrar también `pim.ecore`, porque `psm.ecore` usa sus clases.
5. Abrir `pim.xmi` con *Open With → Sample Reflective Ecore Model Editor*. El árbol muestra el modelo, y la vista
   *Properties* muestra que `Relacion.origen` apunta a la entidad, no a un texto. *Validate* comprueba las multiplicidades
   contra el metamodelo.
