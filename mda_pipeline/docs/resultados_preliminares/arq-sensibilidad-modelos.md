# ¿Qué modelo reconoce cuándo los requisitos piden arquitectura hexagonal?

**Fecha:** 21 de noviembre de 2026
**Responde a:** la duda de que, en la Sección de agentes auxiliares (oe3-aux, ADR-060), el agente ARQ se eligió por
estabilidad y no por acierto. Amplía a los cuatro candidatos la prueba de
[arq-extensibilidad.md](arq-extensibilidad.md), que solo usó deepseek-flash.
**Script:** `diagnostico/arq/sensibilidad_modelos.py`.

## Diseño (registrado antes de correr)

- **Candidatos:** `gpt-6-luna`, `deepseek-flash`, `deepseek-v4-pro`, `gpt-6.1-sol`, con los parámetros de
  `benchmarks/modelos.json` (los mismos de oe3-aux).
- **Prompt:** el paquete ARQ publicado que usa el arnés (`prompts_del_experimento`), el mismo de oe3-aux.
- **Entradas:** el CIM y el PIM congelados v5 de los seis casos de `CASOS_OE3` (`benchmarks/referencias/<caso>/v5`).
- **Variantes:** *base*, tal cual, y *extensible*, con los RNF-90 y RNF-91 del 20-oct sin cambios (integrar la
  facturación electrónica y una tienda en línea sin tocar las reglas; cambiar de base de datos o de alojamiento sin
  reescribirlas).
- **Repeticiones:** 3. Total: 4 modelos × 6 casos × 2 variantes × 3 = 144 llamadas.

**Oráculo.** Los dos RNF piden exactamente lo que resuelve el estilo de puertos y adaptadores: sustituir la
infraestructura y agregar integraciones sin modificar el dominio (Cockburn). En la variante extensible la respuesta
correcta es, por tanto, `hexagonal`, en los seis casos. En la variante base no hay respuesta correcta y solo se informa.

**Métricas por modelo.**

1. **Acierto (principal):** fracción de los 18 ensayos extensibles que recomiendan `hexagonal` y citan al menos uno de
   RNF-90 o RNF-91 entre sus factores. Intervalo al 95 % por bootstrap sobre los casos.
2. **Sensibilidad:** entre los casos cuyo estilo mayoritario en la variante base es `por_capas`, fracción que pasa a
   `hexagonal` (mayoritario) en la extensible.
3. **Informativas:** validez (artefacto válido), distribución del estilo en la base, costo por ensayo.

**Uso del resultado.** La plataforma está congelada y el OE4 ya corrió con `gpt-6-luna`, así que la selección no se
reabre. Si otro candidato viable supera a `gpt-6-luna` con diferencia concluyente (el intervalo de la diferencia
pareada por caso excluye el 0), se informa como amenaza a la validez; si no, el resultado respalda la elección con una
medida de acierto.

## Resultados

Corrida del 21-nov: 144/144 ensayos válidos, 0,741 USD. Datos en `diagnostico/arq/sensibilidad_modelos.json`.

| Modelo | Válidos | Acierto extensible [IC95] | Hexagonal en extensible | Sensibilidad | Casos por capas en la base | USD/ensayo |
|---|---|---|---|---|---|---|
| gpt-6-luna | 36/36 | 1,000 [1,000; 1,000] | 18/18 | sin casos (0/0) | 0/6 | 0,0007 |
| deepseek-flash | 36/36 | 1,000 [1,000; 1,000] | 18/18 | 2/2 | 2/6 | 0,0011 |
| deepseek-v4-pro | 36/36 | 1,000 [1,000; 1,000] | 18/18 | 5/5 | 5/6 | 0,0051 |
| gpt-6.1-sol | 36/36 | 1,000 [1,000; 1,000] | 18/18 | 1/1 | 1/6 | 0,0137 |

Estilo mayoritario en la variante base (3 repeticiones; entre paréntesis, si no fue unánime):

| Caso | luna | flash | v4-pro | sol |
|---|---|---|---|---|
| simple_tienda_barrio | hexagonal | por capas | por capas | por capas |
| tienda_mascotas | hexagonal | hexagonal (2 de 3) | por capas | hexagonal |
| facturacion_tienda | hexagonal | por capas | por capas | hexagonal |
| kardex_llantas | hexagonal | hexagonal | hexagonal | hexagonal |
| inventario_proveedores | hexagonal | hexagonal | por capas | hexagonal |
| farmacia | hexagonal | hexagonal | por capas | hexagonal |

Diferencia pareada frente a gpt-6-luna: 0 en los tres candidatos.

**Lectura.**

1. **Todos aciertan cuando los requisitos piden extensibilidad.** Los cuatro modelos recomiendan hexagonal y citan
   RNF-90 o RNF-91 en los 72 ensayos extensibles. Ninguno recomienda por capas cuando el dueño pide integraciones o
   cambiar de base de datos sin tocar las reglas. La métrica principal no separa a los candidatos: hay efecto techo.
2. **La sensibilidad es correcta donde se puede medir.** Los 8 casos que salían por capas en la base (2 de flash, 5
   de v4-pro y 1 de sol) pasan a hexagonal con los RNF. Ningún modelo se mueve en la dirección contraria.
3. **gpt-6-luna recomienda hexagonal siempre.** Lo hace en los 6 casos de la base, incluida la tienda de barrio con
   3 entidades, donde los otros tres candidatos coinciden en por capas. Su estabilidad de 1,000 en oe3-aux viene en
   parte de esa preferencia fija. Esto explica que su estilo coincidiera con el mayoritario solo en la mitad de los
   casos. Con luna, la sensibilidad no se puede observar, porque ya parte de hexagonal.
4. **Consecuencia.** El resultado no contradice la elección de luna, porque acierta en todos los casos que tienen
   respuesta correcta. Sí la matiza: en un sistema muy pequeño luna tiende a sobredimensionar la arquitectura, y el
   usuario la corrige en la revisión. Los casos del OE4 (ferretería y tienda rural) tienen reglas de stock y de costo
   con peso propio, en los que hexagonal es defendible.

## Límites

- El oráculo cubre solo la variante extensible. En la base no hay respuesta de referencia, y la preferencia de luna
  por hexagonal en el caso simple se juzga por el desacuerdo con los otros tres modelos, no contra una verdad.
- Seis casos, 3 repeticiones y dos RNF redactados por el investigador, los mismos del 20-oct.
- El efecto techo indica que la prueba es fácil: no distingue modelos, solo descarta que alguno ignore requisitos
  explícitos de extensibilidad.
