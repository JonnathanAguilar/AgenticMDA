# ¿El agente arquitecto distingue cuándo conviene la arquitectura hexagonal?

**Fecha:** 20 de octubre de 2026
**Responde a:** tarea de la reunión 02, «Probar arquitectura: incluir casos que justifiquen la arquitectura hexagonal
(requisitos de extensibilidad)», y a la pregunta de René de por qué el agente siempre elegía por capas.
**Script:** `diagnostico/arq/prueba_arq.py`, que corre solo el agente ARQ, sin
escribir en ninguna ejecución.

## Diseño

- **Agente:** ARQ, con el prompt v1 activo en Atlas y deepseek‑flash a temperatura 0. Es la misma configuración de la
  plataforma.
- **Entrada:** el CIM y el PIM aprobados de seis casos:
  - los seis de la regresión M5b5, que nunca pasaron por ARQ porque la regresión corre sin esa capa;
  - el Kárdex de llantas que el autor ejecutó desde la interfaz el 20‑oct.
- **Dos variantes de cada CIM:**
  - **base**, tal cual;
  - **extensible**, con dos requisitos no funcionales en palabras del dueño:
    - RNF‑90 (mantenibilidad): «Más adelante el negocio quiere conectar el sistema con la facturación electrónica del
      SRI y con una tienda en línea; esas conexiones deben poder agregarse sin modificar las reglas del inventario ni de
      las ventas».
    - RNF‑91 (flexibilidad): «El sistema debe poder cambiar de base de datos o de proveedor de alojamiento sin
      reescribir las reglas del negocio».
- **Repeticiones:** 2 por caso y variante, 24 llamadas en total.

## Resultados

| Caso | Tamaño del PIM | Base | Extensible | ¿Cita RNF‑90/91? |
|---|---|---|---|---|
| Tienda de barrio (simple) | 3 entidades, 6 operaciones | por capas 2/2 | **hexagonal 2/2** | sí |
| Tienda de mascotas | 4 entidades, 17 operaciones | por capas 2/2 | **hexagonal 2/2** | sí |
| Kárdex (ejecución de la UI) | 5 entidades, 7 operaciones | por capas 2/2 | **hexagonal 2/2** | sí |
| Kárdex (regresión M5b5) | 12 entidades, 13 operaciones | hexagonal 2/2 | hexagonal 2/2 | sí |
| Farmacia | 11 entidades, 18 operaciones | hexagonal 2/2 | hexagonal 2/2 | sí |
| Inventario con proveedores (complejo) | 6 entidades, 15 operaciones, 17 reglas | hexagonal 2/2 | hexagonal 2/2 | sí |

En las 24 llamadas, el agente respondió al primer intento y no cambió su recomendación entre repeticiones. Usó 178.766
tokens en total.

**Lectura.**

1. **El agente distingue.** En los sistemas pequeños con reglas de validación directas recomienda por capas: «Su sistema
   es pequeño y muy concreto… se resuelve bien con una capa de servicios». En los que concentran cálculos con peso
   propio recomienda hexagonal: el costo promedio ponderado, el descuento por el lote que caduca primero, 17 reglas
   cruzadas.
2. **Los requisitos de extensibilidad cambian la decisión donde deben.** En los tres casos que salían por capas,
   agregarlos invierte la recomendación a hexagonal y el agente cita los dos RNF. Esto confirma la explicación de la
   reunión 02: la arquitectura salía por capas porque las aplicaciones eran simples, no porque el agente no supiera
   elegir.
3. **Consecuencia para la evaluación.** Si ARQ estuviera activa, tres de los seis casos del corpus se generarían en
   hexagonal. La regresión y el OE3 corren sin ARQ, siempre por capas (ADR-011). Por eso hace falta comprobar de punta a
   punta el estilo hexagonal con el pipeline actual: la última ejecución hexagonal es del 11‑oct y ninguna llegó al
   nivel 4.

## Límites

- Mide la **recomendación**, no el sistema generado.
- Un solo modelo (el de la plataforma) y dos repeticiones por celda.
- Los dos RNF los redactó el investigador. Representan una necesidad realista de una PYME ecuatoriana (facturación
  electrónica del SRI y venta en línea), pero no vienen de un dueño real.
