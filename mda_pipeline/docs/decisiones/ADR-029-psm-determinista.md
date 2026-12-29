# ADR-029 — El PSM se deriva del PIM sin modelo de lenguaje

**Estado:** Aceptado (implementado el 10 de octubre de 2026, fase R2-F2)
**Fecha:** 10 de octubre de 2026
**Origen:** reunión 02 con los tutores (3-oct): «limitar el uso de modelos de lenguaje
exclusivamente a los puntos de decisión necesarios, utilizando plantillas deterministas
para las transformaciones entre modelos».
**Sustituye en parte a:** ADR-009 (nivel de detalle del PSM, que generaba un agente),
ADR-011 y ADR-016 en lo que suponían un agente en esta capa.

---

## Contexto

Hasta R2-F1, el PSM lo escribía un LLM a partir del PIM. Antes de decidir si quitarlo,
se analizaron los 8 PSM reales que había en Atlas (71 tablas, 151 rutas) para ver qué
decidía el modelo que no se pudiera deducir:

| Decisión | Lo que hizo el LLM | ¿Requiere razonamiento? |
|---|---|---|
| Tipo de clave primaria | **5 de 8 PSM mezclaban SERIAL, UUID e INTEGER**: origen del error `cannot cast type smallint to uuid` de la demostración | No: convención de plataforma |
| Longitud de VARCHAR | 15 longitudes distintas, de 5 a 255 | No: valor por defecto y ajuste del usuario |
| Precisión de NUMERIC | 37 de 52 `12,2`; el resto `14,3`, `14,4`… | No: ídem |
| Claves foráneas y `al_borrar` | 48 RESTRICT, 17 CASCADE, 5 SET NULL | No: se deducen de la cardinalidad y de la composición |
| UNIQUE y CHECK técnicos | 35 UNIQUE (identificador natural) y 24 CHECK (`status IN (…)`) | No: salen del identificador natural y de las enumeraciones |
| Entradas de cada ruta | El contrato ya las obligaba a ser las entradas de la operación | No |
| **Qué devuelve cada ruta** | 46 de 151 rutas con campos calculados; 90 con un subconjunto de columnas | Sí, pero es semántico |
| **Valores por defecto** | 119: `CURRENT_TIMESTAMP`, `0`, `false`, y estados iniciales (`'emitida'`, `'agendada'`) | Sí, pero es semántico |
| **Método y ruta HTTP** | Elegidos por el modelo a partir del nombre de la operación | Se deduce de *qué hace* la operación, que es semántico |
| Tablas extra | 3 entidades partidas: una tabla de unión N:M y reportes guardados como tablas | No: la unión se deduce; los reportes guardados eran un error de modelado |

Ninguna decisión del PSM es *de plataforma y a la vez requiere razonamiento*. Las tres
que requieren entender el negocio —qué devuelve una operación, con qué valores nace una
fila y qué hace cada operación con su entidad— son independientes de la plataforma: en
UML son el tipo de retorno de una operación, el `defaultValue` de una propiedad y la
distinción consulta/comando (`isQuery`). En MDA pertenecen al PIM, cuyo agente ya razona
sobre las operaciones.

## Decisión

1. **El PSM es una transformación determinista** (`services/transformaciones/pim_a_psm.py`):
   PIM + estilo elegido en la ARQ + marcas del usuario → PSM. Es una función pura; su salida
   pasa por el mismo contrato `PSMArtifact`, con el PIM como contexto.
2. **Reglas de mapeo:** una tabla por entidad, en plural; `id SERIAL` siempre; texto →
   VARCHAR(255), decimal → NUMERIC(12,2), enumeración → VARCHAR con CHECK de sus valores;
   claves foráneas desde las relaciones (muchos_a_uno y uno_a_uno en el origen;
   uno_a_muchos en el destino, con CASCADE si el destino es el detalle de una operación del
   origen; muchos_a_muchos con tabla de unión); UNIQUE desde el identificador natural;
   CHECK desde las invariantes simples. Rutas por naturaleza:

   | naturaleza | ruta | código |
   |---|---|---|
   | creacion | `POST /recurso` | 201 |
   | listado | `GET /recurso` | 200 |
   | consulta | `GET /recurso/{clave}` o `/recurso/nombre` | 200 |
   | actualizacion | `PUT` (o `PATCH` si es parcial) `/recurso/{clave}` | 200 |
   | eliminacion | `DELETE /recurso/{clave}` | 200 |
   | accion | `POST /recurso/{clave}/nombre` o `/recurso/nombre` | 200 |

3. **El PIM declara lo semántico** (PIM v2 en Atlas): `naturaleza` y `resultado` en cada
   operación, y `valor_inicial` en los atributos. Son opcionales para que los PIM
   anteriores sigan validando: sin naturaleza se infiere del nombre; sin resultado, la
   operación devuelve la entidad. El PIM rechaza nombres que sean palabras reservadas de SQL
   o de Python, porque ningún agente posterior podría corregirlos.
4. **Marcas (en el sentido de MDA).** Lo único que el usuario decide en el PSM son detalles
   físicos: tipo compatible (VARCHAR/TEXT, INTEGER/BIGINT), longitud, precisión y
   `al_borrar`. Se guardan en `PSMArtifact.marcas`, indexadas por la identidad del PIM
   (`entidad.columna`), y sobreviven a cada nueva derivación. Una edición del PSM se traduce
   a marcas (`extraer_marcas`); un cambio de nombres o de estructura se rechaza con el aviso
   de editarlo en el PIM, para que el PSM nunca contradiga al modelo del que se deriva.
5. **En el grafo**, la capa PSM no tiene agente ni arista de reparación (repetir la
   transformación da lo mismo), pero sí revisión humana (`LayerSpec.revisable`,
   `transformar`, `aplicar_edicion`). Si el PIM no permite derivar el PSM, el aborto se
   clasifica como defecto de origen. Cuesta cero tokens.
6. **Se retiran** el agente `agents/psm_agent.py`, la capa PSM del registro de prompts
   (`AGENTES`) y del arnés de experimentos. El paquete PSM queda en Atlas como historia. Se
   conservan las mutaciones del Micro-QA del PSM: siguen protegiendo las ediciones y la
   propia transformación.

## Alternativas consideradas

- **Mantener el agente PSM y corregir su prompt.** No elimina la clase de errores: un
  modelo puede volver a mezclar tipos de clave, y cada corrida cuesta tokens y reparaciones.
- **Agente opcional para proponer marcas** (longitudes, índices). No es estrictamente
  necesario: los valores por defecto son correctos y el usuario ajusta lo que quiera. Se
  justificaría solo con varias plataformas destino de mapeo no trivial (p. ej. NoSQL), que
  el prototipo no tiene (pila cerrada, ADR-009/011).
- **Que el PSM siga editable en nombres y estructura.** Obliga a conciliar el PSM con el PIM
  en cada cambio; es exactamente lo que falló en la demostración de la reunión 02 al
  renombrar una columna.

## Consecuencias

- Desaparece el error de tipos entre claves primarias y foráneas, y el PSM es reproducible:
  la misma entrada da siempre el mismo PSM.
- El PIM es más exigente (debe declarar naturaleza, resultado y valor inicial). Se mitiga
  con el prompt PIM v2 y con valores inferidos para los PIM anteriores.
- **Experimentos:** el PSM deja de ser una capa medida en OE1/OE3 como agente; se reporta
  como transformación determinista. Los resultados anteriores del PSM con LLM se refieren a
  la versión previa del sistema.
- Las referencias v2 del corpus (R1-F10) se generan con la derivación determinista.

## Relación con los objetivos de la tesis

Concreta el principio acordado con los tutores: el LLM en los puntos de decisión
(requisitos, negocio, PIM, arquitectura, patrones, lógica de las operaciones) y
transformaciones deterministas entre modelos. Refuerza el OE1 (coherencia entre capas) y
reduce el costo del OE3.
