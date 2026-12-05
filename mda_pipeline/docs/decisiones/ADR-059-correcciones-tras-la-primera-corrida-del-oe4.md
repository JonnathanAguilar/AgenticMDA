# ADR-059: Correcciones de la plataforma tras la primera corrida del OE4

**Estado:** Aceptado (9 de noviembre de 2026)
**Fecha:** 9 de noviembre de 2026
**Origen:** primera corrida del OE4 desde la interfaz (`run-20261109-135623-3500cd`, caso «Reina del Cisne»,
revisión humana de REQUISITOS, CIM y PIM con deepseek-flash, CODE con gpt-6-luna, estilo hexagonal). Informe de
pruebas en Notion «Pruebas Primera corrida OE4 — FE». La corrida se conserva intacta como evidencia.
**Relacionado:** [ADR-029](ADR-029-psm-determinista.md), [ADR-030](ADR-030-cuerpos-derivados-del-pim.md),
[ADR-058](ADR-058-glosario-sin-palabras-reservadas.md).

---

## Contexto

La aplicación arrancó (nivel 3, 40 de 42 criterios, tasa real 0,73), pero las pruebas manuales de la dueña encontraron
defectos que la Macro-QA no veía: la venta aceptaba un precio rebajado, un costo inventado, un número de venta escrito a
mano y un producto dado de baja; las devoluciones no tenían tope acumulado; la ganancia restaba el reintegro y no el
margen de lo devuelto; la ropa no podía repetirse en otra talla; la nota de una venta sin cliente daba 500; la consulta
de una venta no traía sus líneas, y la pantalla hablaba en inglés. La regla de la tesis es que el código generado no se
corrige a mano: cada defecto se corrigió en la capa que lo originó.

La revisión mostró además que dos diagnósticos del informe eran incorrectos: el 5.60 de HU-12 lo escribió el agente de
aceptación (el CIM no tiene cifras) y la nota de venta sin cliente no era una precondición ausente del PIM (estaba
declarada) sino la traducción del OCL, que navegaba un rol opcional sin protegerse del nulo.

## Decisión

| Hallazgo | Capa | Cambio |
|---|---|---|
| F5 número manual | Metamodelo PIM, PSM | `valor_inicial: 'consecutivo'` para enteros; el PSM lo deriva en una secuencia de PostgreSQL (`DEFAULT nextval`). Micro-QA: lo que el sistema asigna no es entrada. |
| F2/F3 precio y costo | Metamodelo (OCL), transformación | `lines->forAll(l \| l.unit_price = l.product.sale_price)` define un valor copiado de la fila referenciada: deja de ser entrada y el cuerpo lo copia. |
| — | Transformación | La cabecera–detalle se deriva también en el estilo hexagonal (antes la escribía el LLM). |
| F7 producto dado de baja | Refinamiento PIM→PIM (`crud.py`) | Toda alta que usa una fila con baja lógica exige que siga activa. |
| N1 baja de un producto vendido | Refinamiento PIM→PIM | Las guardas «ningún registro lo usa» quedan solo en las bajas físicas. |
| F8 talla y color | Micro-QA PIM, PSM | Una unicidad de varios atributos es el identificador natural; el PSM la deriva con `NULLS NOT DISTINCT`. |
| F9 nota sin cliente | Traducción OCL → Python | Navegar un rol opcional exige que exista: la guarda rechaza con 422. |
| F10 consultas incompletas | PSM, plantillas, UI | La consulta y el alta de una cabecera devuelven sus líneas; cada documento tiene su listado; la devolución elige la línea desde la venta. |
| F1, F4, F6, N2 | Prompt del PIM v13 | Reglas generales de las transacciones comerciales: margen de lo devuelto, tope acumulado, precios positivos, dato de la persona como atributo de la transacción. |
| F11 cuenta mal hecha | Plan de aceptación, diagnóstico | El esquema del plan recalcula las cuentas explícitas del texto; el informe marca «criterio inconsistente» cuando el sistema dio el resultado correcto de la cuenta. |
| F12 RUC inválido de la sonda | Generador de sondas | Un texto de longitud fija se sondea con dígitos; la línea de la venta se captura de la respuesta. |
| F13 usabilidad | PSM, plantillas, UI | Etiquetas del glosario y de las descripciones del PIM; mensajes de rechazo en el idioma del negocio; las opciones aceptan la palabra con o sin tilde. |
| Sondas negativas | Macro-QA | Peticiones aceptadas, alteradas como el negocio prohíbe (valor negativo, fila dada de baja o vencida, tope acumulado, valor que pone el sistema); se informan aparte de la tasa real. |

## Consecuencias

- Son cambios posteriores al tag `plataforma-oe4` y se declaran en el Cap. 7. La corrida 1 se reporta tal cual; la
  corrida 2 mide la plataforma corregida.
- Amenaza a la validez: la plataforma se corrigió después de ver una corrida del caso de evaluación. Para acotarla, las
  reglas se escribieron en términos del dominio comercial y del metamodelo (ninguna nombra el caso), y la generación
  directa no recibe ajustes, de modo que la comparación favorece al pipeline solo en lo que su arquitectura permite
  corregir de forma persistente.
- Las sondas negativas no cambian la tasa real ni el nivel; son un indicador nuevo.
- Los `.ecore` del PIM y del PSM se regeneraron.

## Adenda (11 de noviembre de 2026): oráculo y campos que asigna el sistema

El humo con la configuración final (`run-20261111-050505-8c7570`, 22/22 en la hoja congelada) mostró dos
postcondiciones «no cumple» en OP-09 y OP-11 («cada línea guarda su importe…», «…copia del precio vigente»). El código
generado sí calcula y guarda esos valores; el oráculo los evaluaba sobre las líneas **enviadas** en la petición, que no
traen `line_amount` ni `unit_price` porque los asigna el sistema, y comparaba `None` con el valor esperado. Desde ahora,
cuando una postcondición pide un campo que la línea enviada no trae, el oráculo la marca **no evaluable desde la
petición** (con el campo en el detalle) en lugar de incumplida (`services/oraculo.py`, `_LineaEnviada`). Remedición de la
misma corrida sin regenerar: nivel 4, 24/24, postcondiciones 33/33 evaluadas, 0 incumplidas. Trabajo futuro: verificar
esas postcondiciones contra las líneas guardadas en la base.
