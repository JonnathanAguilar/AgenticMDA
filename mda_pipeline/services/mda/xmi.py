"""Exporta e importa modelos en XMI (M4b).

Un artefacto (`cim.json`, `pim.json` o `psm.json`) se escribe como instancia de su metamodelo Ecore
(`services/mda/ecore.py`) y se guarda en XMI, para abrirlo en herramientas MDA como Eclipse.
"""

from __future__ import annotations

from typing import Any

from lxml import etree
from pyecore.ecore import EAttribute, EClass, EEnum, EObject, EReference
from pyecore.resources import ResourceSet
from pyecore.resources.xmi import XMIOptions

from services.mda.ecore import (
    ANOTACION_ALIAS,
    ANOTACION_LITERALES,
    ANOTACION_REFERENCIA,
    CAPAS,
    ENTRADA_DE_MAPA,
    REFERENCIAS,
    URIEnMemoria,
    metamodelo,
    metamodelos,
    nombre_de_clase,
)

_XSI = "http://www.w3.org/2001/XMLSchema-instance"

# Las clases que otras referencian y el atributo que las identifica.
_IDENTIFICADAS: dict[str, str] = {destino: clave for destino, clave in REFERENCIAS.values()}


def _conjunto() -> ResourceSet:
    conjunto = ResourceSet()
    for paquete in metamodelos().values():
        conjunto.metamodel_registry[paquete.nsURI] = paquete
    return conjunto


def _raiz(capa: str) -> EClass:
    return metamodelo(capa).getEClassifier(nombre_de_clase(CAPAS[capa]))


def _es_mapa(propiedad: EReference) -> bool:
    return getattr(propiedad.eType, "instanceClassName", None) == ENTRADA_DE_MAPA


def _clave_de_referencia(propiedad: Any) -> str | None:
    anotacion = propiedad.getEAnnotation(ANOTACION_REFERENCIA)
    return anotacion.details["clave"] if anotacion is not None else None


def _renombrados(enumeracion: EEnum) -> dict[str, str]:
    """Literal de Ecore -> valor del JSON, para los que no son identificadores."""
    anotacion = enumeracion.getEAnnotation(ANOTACION_LITERALES)
    return dict(anotacion.details.items()) if anotacion is not None else {}


def _alias(enumeracion: EEnum) -> dict[str, str]:
    """Valor anterior -> literal vigente (p. ej. 'usabilidad' -> 'capacidad_de_interaccion')."""
    anotacion = enumeracion.getEAnnotation(ANOTACION_ALIAS)
    return dict(anotacion.details.items()) if anotacion is not None else {}


class _Exportador:
    """Arma las instancias dinamicas de un artefacto y resuelve sus referencias."""

    def __init__(self) -> None:
        self.identificados: dict[tuple[str, str], EObject] = {}
        self.pendientes: list[tuple[EObject, EReference, str]] = []

    def exportar(self, clase: EClass, datos: dict[str, Any]) -> EObject:
        raiz = self._objeto(clase, datos, clase.name)
        for objeto, propiedad, identificador in self.pendientes:
            destino = self.identificados.get((propiedad.eType.name, identificador))
            if destino is None:
                raise ValueError(
                    f"{objeto.eClass.name}.{propiedad.name} = '{identificador}' no es ningun "
                    f"{propiedad.eType.name} del modelo"
                )
            objeto.eSet(propiedad, destino)
        return raiz

    def _objeto(self, clase: EClass, datos: Any, donde: str) -> EObject:
        if not isinstance(datos, dict):
            raise ValueError(f"{donde}: se esperaba un {clase.name} y llego {type(datos).__name__}")
        propiedades = {p.name: p for p in clase.eAllStructuralFeatures()}
        ajenos = sorted(set(datos) - set(propiedades))
        if ajenos:
            raise ValueError(f"{donde}: {clase.name} no declara {ajenos}")
        objeto = clase()
        for nombre, propiedad in propiedades.items():
            valor = datos.get(nombre)
            lugar = f"{donde}.{nombre}"
            if valor is None or (isinstance(valor, (list, dict)) and not valor):
                if propiedad.lowerBound > 0:
                    raise ValueError(f"{lugar} es obligatorio")
                continue
            if propiedad.many and not isinstance(valor, (list, dict)):
                raise ValueError(f"{lugar}: se esperaba una lista")
            if isinstance(propiedad, EAttribute):
                if propiedad.many:
                    objeto.eGet(propiedad).extend(self._dato(propiedad, v, lugar) for v in valor)
                else:
                    objeto.eSet(propiedad, self._dato(propiedad, valor, lugar))
            elif _clave_de_referencia(propiedad):
                self.pendientes.append((objeto, propiedad, valor))
            elif _es_mapa(propiedad):
                objeto.eGet(propiedad).extend(
                    self._entrada(propiedad.eType, k, v, f"{lugar}[{k}]") for k, v in valor.items()
                )
            elif propiedad.many:
                objeto.eGet(propiedad).extend(
                    self._objeto(propiedad.eType, v, f"{lugar}[{i}]") for i, v in enumerate(valor)
                )
            else:
                objeto.eSet(propiedad, self._objeto(propiedad.eType, valor, lugar))
        if clase.name in _IDENTIFICADAS:
            self.identificados[(clase.name, datos[_IDENTIFICADAS[clase.name]])] = objeto
        return objeto

    def _entrada(self, clase: EClass, llave: str, valor: Any, donde: str) -> EObject:
        entrada = clase()
        entrada.key = llave
        propiedad = clase.findEStructuralFeature("value")
        if isinstance(propiedad, EReference):
            entrada.value = self._objeto(propiedad.eType, valor, donde)
        elif propiedad.many:
            entrada.value.extend(self._dato(propiedad, v, donde) for v in valor)
        else:
            entrada.value = self._dato(propiedad, valor, donde)
        return entrada

    @staticmethod
    def _dato(propiedad: EAttribute, valor: Any, donde: str) -> Any:
        tipo = propiedad.eType
        if isinstance(tipo, EEnum):
            inverso = {v: k for k, v in _renombrados(tipo).items()}
            valor = _alias(tipo).get(valor, valor)
            literal = next((l for l in tipo.eLiterals if l.name == inverso.get(valor, valor)), None)
            if literal is None:
                raise ValueError(f"{donde}: '{valor}' no es un literal de {tipo.name}")
            return literal
        # bool es subclase de int: un booleano no vale como entero ni al reves.
        if not isinstance(valor, tipo.eType) or isinstance(valor, bool) is not (tipo.eType is bool):
            raise ValueError(f"{donde}: '{valor}' no es de tipo {tipo.name}")
        return valor


def _con_ubicacion(xml: bytes, capa: str) -> str:
    """Agrega `xsi:schemaLocation` para que Eclipse encuentre el `.ecore` junto al XMI."""
    raiz = etree.fromstring(xml)
    nuevo = etree.Element(raiz.tag, nsmap={**raiz.nsmap, "xsi": _XSI})
    nuevo.attrib.update(raiz.attrib)
    nuevo.set(f"{{{_XSI}}}schemaLocation", f"{metamodelo(capa).nsURI} {capa}.ecore")
    nuevo.text = raiz.text
    nuevo[:] = raiz[:]
    return etree.tostring(nuevo, pretty_print=True, xml_declaration=True, encoding="UTF-8").decode("utf-8")


def a_xmi(capa: str, artefacto: dict[str, Any]) -> str:
    """El artefacto de la capa `cim`, `pim` o `psm` (el dict del JSON) en XMI."""
    raiz = _Exportador().exportar(_raiz(capa), artefacto)
    uri = URIEnMemoria(f"{capa}.xmi")
    recurso = _conjunto().create_resource(uri)
    recurso.append(raiz)
    # Con los valores por defecto explicitos, un atributo ausente del XMI es un None del
    # JSON y no un valor igual al defecto de Ecore (el primer literal de una enumeracion).
    recurso.save(options={XMIOptions.SERIALIZE_DEFAULT_VALUES: True})
    return _con_ubicacion(uri.salida.getvalue(), capa)


def _desde_objeto(objeto: EObject) -> dict[str, Any]:
    resultado: dict[str, Any] = {}
    for propiedad in objeto.eClass.eAllStructuralFeatures():
        nombre = propiedad.name
        valor = objeto.eGet(propiedad)
        if isinstance(propiedad, EAttribute):
            if propiedad.many:
                resultado[nombre] = [_desde_dato(propiedad, v) for v in valor]
            elif objeto.eIsSet(propiedad):
                resultado[nombre] = _desde_dato(propiedad, valor)
        elif (clave := _clave_de_referencia(propiedad)) is not None:
            if valor is not None:
                resultado[nombre] = getattr(valor, clave)
        elif _es_mapa(propiedad):
            resultado[nombre] = {e.key: _desde_entrada(e) for e in valor}
        elif propiedad.many:
            resultado[nombre] = [_desde_objeto(v) for v in valor]
        elif valor is not None:
            resultado[nombre] = _desde_objeto(valor)
    return resultado


def _desde_entrada(entrada: EObject) -> Any:
    propiedad = entrada.eClass.findEStructuralFeature("value")
    if isinstance(propiedad, EReference):
        return _desde_objeto(entrada.value)
    return [_desde_dato(propiedad, v) for v in entrada.value] if propiedad.many else entrada.value


def _desde_dato(propiedad: EAttribute, valor: Any) -> Any:
    if isinstance(propiedad.eType, EEnum) and valor is not None:
        return _renombrados(propiedad.eType).get(valor.name, valor.name)
    return valor


def desde_xmi(capa: str, texto: str) -> dict[str, Any]:
    """El artefacto (el dict del JSON) que guarda un XMI de la capa `cim`, `pim` o `psm`."""
    uri = URIEnMemoria(f"{capa}.xmi", texto.encode("utf-8"))
    recurso = _conjunto().get_resource(uri)
    raiz = recurso.contents[0]
    if raiz.eClass is not _raiz(capa):
        raise ValueError(f"El XMI no es un modelo {capa.upper()}: su raiz es {raiz.eClass.name}")
    return _desde_objeto(raiz)
