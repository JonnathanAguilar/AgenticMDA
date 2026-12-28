"""Verificacion semantica del CIM frente a los requisitos aprobados (ADR-061).

El Micro-QA del CIM es determinista y comprueba la estructura: que cada historia cite requisitos
aprobados, que los actores y los terminos existan. No puede comprobar el significado de un texto en
espanol: una historia que cita «registrar ventas» pero cuya necesidad dice «registrar proveedores»
es estructuralmente valida. Esta verificacion es el unico punto del Micro-QA con un modelo, y se
limita a lenguaje natural: compara cada historia con los requisitos que cita y cada regla con su
tipo, y solo marca errores flagrantes. Su rechazo entra al mismo bucle de reparacion.

Medido antes de activarlo (diagnostico/cim_semantica/verificador.py, 21-nov, deepseek-flash): 36 de
37 historias intercambiadas y 32 de 37 reglas con el tipo cambiado detectadas; 0 de las historias
correctas marcadas, y 3 de 37 CIM correctos con una regla marcada (de tipo discutible), que solo
cuestan una ronda de reparacion.

Usa el mismo modelo que la capa CIM y sus tokens se suman al costo de esa capa.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

SISTEMA = """Eres un revisor de modelos de negocio. Recibes la LISTA DE REQUISITOS que el dueño aprobó y el CIM
(modelo del negocio) que otro analista escribió a partir de ella. Tu único trabajo es encontrar ERRORES
FLAGRANTES de significado, de dos clases:

1. HISTORIA INCOHERENTE: la 'necesidad' de una historia de usuario describe una acción distinta de la que
   piden los requisitos que esa historia cita en 'requisitos' y de la que comprueban sus propios
   'criterios_aceptacion'. Ejemplo flagrante: la historia cita «registrar ventas» y sus criterios hablan de
   ventas, pero su necesidad dice «registrar proveedores». NO es error que la necesidad resuma, generalice
   o use otras palabras para la misma acción.

2. REGLA MAL TIPADA: el 'tipo' de una regla de negocio contradice de forma evidente lo que dice su enunciado.
   Tipos: 'calculo' (cómo se obtiene un valor: una suma, un descuento, un aumento de la existencia);
   'restriccion' (algo que no puede ocurrir o un límite: valores admitidos, unicidad, no negativo);
   'validacion' (una comprobación que rechaza una operación); 'derivacion' (un dato o estado que se deduce
   de otro). Las fronteras entre restriccion, validacion y derivacion son difusas: NO las marques. Marca
   solo un 'calculo' cuyo enunciado no calcula nada, o una regla cuyo enunciado es claramente un cálculo
   (cómo se obtiene un monto o una cantidad) declarada como 'restriccion' o 'validacion'.

Ante la duda, NO marques: un falso positivo detiene la construcción del sistema. Lo normal es que no haya
ningún error.

Responde SOLO con un objeto JSON:
{"historias": [{"identificador": "HU-03", "motivo": "..."}], "reglas": [{"identificador": "RN-02", "motivo": "..."}]}
con listas vacías si no hay errores."""


def _entrada(cim: dict[str, Any], requisitos: dict[str, Any]) -> str:
    aprobados = [
        {"identificador": r.get("identificador"), "enunciado": r.get("enunciado"),
         "criterios_aceptacion": r.get("criterios_aceptacion", [])}
        for r in requisitos.get("requisitos_funcionales", [])
    ]
    revisar = {
        "historias_usuario": [
            {k: h.get(k) for k in ("identificador", "actor", "necesidad", "beneficio", "requisitos", "criterios_aceptacion")}
            for h in cim.get("historias_usuario", [])
        ],
        "reglas_negocio": [
            {k: r.get(k) for k in ("identificador", "tipo", "enunciado")} for r in cim.get("reglas_negocio", [])
        ],
    }
    return (
        "REQUISITOS APROBADOS:\n" + json.dumps(aprobados, ensure_ascii=False, indent=1)
        + "\n\nCIM:\n" + json.dumps(revisar, ensure_ascii=False, indent=1)
    )


def _modelo_de_la_capa() -> Any:
    from benchmarks.modelos import catalogo
    from config.settings import get_settings

    nombre = get_settings().modelos_por_capa.get("CIM") or get_settings().llm_model
    modelos = catalogo()
    if nombre in modelos:
        return modelos[nombre].construir()
    from config.llm_factory import get_llm

    return get_llm()


def verificar_cim(
    cim: dict[str, Any], requisitos: dict[str, Any], llm: Any = None
) -> tuple[str | None, dict[str, int]]:
    """(retroalimentacion o None, tokens). Un fallo del verificador nunca rechaza el CIM."""
    if not requisitos.get("requisitos_funcionales") or not cim.get("historias_usuario"):
        return None, {}
    try:
        motor = llm or _modelo_de_la_capa()
        respuesta = motor.invoke([("system", SISTEMA), ("human", _entrada(cim, requisitos))])
    except Exception as exc:  # noqa: BLE001
        logger.warning("La verificacion semantica del CIM no se pudo hacer: %s", exc)
        return None, {}
    uso = getattr(respuesta, "usage_metadata", None) or {}
    tokens = {
        "input": int(uso.get("input_tokens", 0)),
        "output": int(uso.get("output_tokens", 0)),
        "total": int(uso.get("total_tokens", 0)),
    }
    texto = respuesta.content if isinstance(respuesta.content, str) else str(respuesta.content)
    coincidencia = re.search(r"\{.*\}", texto, re.S)
    try:
        hallazgos = json.loads(coincidencia.group(0)) if coincidencia else {}
    except json.JSONDecodeError:
        return None, tokens
    historias = [h for h in hallazgos.get("historias", []) if h.get("identificador")]
    reglas = [r for r in hallazgos.get("reglas", []) if r.get("identificador")]
    if not historias and not reglas:
        return None, tokens
    lineas = [f"- {h['identificador']}: {h.get('motivo', '')}" for h in historias]
    lineas += [f"- {r['identificador']}: {r.get('motivo', '')}" for r in reglas]
    return (
        "La revision semantica del CIM frente a los requisitos aprobados encontro estos errores:\n"
        + "\n".join(lineas)
        + "\nUna historia describe en su 'necesidad' la accion de los requisitos que cita, y el 'tipo' de "
        "cada regla corresponde a su enunciado ('calculo' si dice como se obtiene un valor). Corrige solo "
        "esos elementos y deja el resto del CIM igual.",
        tokens,
    )
