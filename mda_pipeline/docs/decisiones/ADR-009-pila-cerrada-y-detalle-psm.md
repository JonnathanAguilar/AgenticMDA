# ADR-009 — Pila tecnológica cerrada y nivel de detalle del PSM

**Estado:** Aceptado, parcialmente superseded
**Fecha:** 21 de septiembre de 2026
**Fase:** 4

> **Nota de reemplazo (R2-F2).** El [ADR-029](ADR-029-psm-determinista.md) retira el
> agente de la capa PSM: el PSM ya no lo escribe un modelo, se deriva del PIM de forma
> determinista. Lo que este documento decide sobre el nivel de detalle del PSM sigue vigente como contrato del
> artefacto; lo que supone un modelo que lo genera queda reemplazado.

> **Nota de reemplazo (Fase 5).** La decisión de este documento de que el **modelo
> elija** la pila dentro de una enumeración cerrada, y que `justificacion_pila`
> justifique esa elección, queda superseded por el
> [ADR-011](ADR-011-pila-y-estilo-como-parametros-de-entrada.md): la pila y el estilo
> arquitectónico pasan a ser parámetros de entrada fijados por configuración, porque
> siendo salidas del modelo harían incomparables las corridas de evaluación de los
> Objetivos 3 y 4.
>
> Lo que **se mantiene** de este registro es la enumeración cerrada como mecanismo
> —sigue viajando en el JSON Schema— y todo lo relativo al nivel de detalle del PSM y
> al DDL estructurado, que la Fase 5 confirmó suficiente para generar código sin que
> las plantillas tuvieran que inventar nada.
>
> Este documento no se modifica más allá de esta nota: los registros de decisión son
> inmutables y la trazabilidad del razonamiento es en sí misma evidencia para la tesis.

---

## Contexto

El PSM es la primera capa que toma decisiones tecnológicas y la última antes de la
generación de código. Su salida es la entrada directa del motor de plantillas, lo que
impone dos exigencias que no tenían las capas anteriores:

1. **Todo lo que el PSM decida debe poder implementarse.** El `README` atribuye a esta
   capa la elección de la pila, pero la Fase 5 solo tendrá plantillas para un conjunto
   finito de pilas. Una elección fuera de ese conjunto produce un fallo que no aparece
   en el PSM sino dos capas más adelante.
2. **El detalle debe ser suficiente para no inventar.** Si el PSM omite el tipo de una
   columna o el método de una ruta, la plantilla o el agente de código tendrá que
   decidirlo, reintroduciendo la alucinación estructural que el pipeline busca evitar
   justamente en el punto donde ya no hay más capas que la detecten.

## Decisión

### Primero: la pila es una enumeración cerrada

`PilaTecnologica` admite `fastapi_postgresql` y `express_postgresql`. No es texto
libre.

El fundamento es el costo del fallo tardío. Con texto libre, un PSM que eligiera
«Django + MySQL» sería un artefacto perfectamente válido que solo rompería al llegar
al M2T, cuando ya se consumieron tres inferencias (unas 50 000 fichas en las
ejecuciones observadas). Con enumeración, la restricción se declara en `Field` y por
tanto **viaja dentro del JSON Schema** que el proveedor recibe, de modo que este puede
satisfacerla por construcción.

Es la aplicación del criterio que el
[ADR-005](ADR-005-esquema-cim.md) ya estableció: lo que el proveedor puede evitar de
antemano no debe reservarse para el bucle de reparación.

Se conserva `justificacion_pila` como campo obligatorio. La elección sigue siendo del
PSM y debe argumentarse; lo que se acota es el conjunto de opciones, no la decisión.

### Segundo: el DDL es estructurado, no SQL literal

Las tablas se describen como estructuras (`Tabla`, `Columna`, `ClaveForanea`,
`Restriccion`) y no como cadenas `CREATE TABLE ...`.

La razón es que **una cadena SQL no es validable estructuralmente**. Con el esquema
estructurado se puede comprobar que:

- cada tabla tiene al menos una columna marcada como clave primaria;
- cada clave foránea apunta a una tabla y una columna **que existen en este mismo
  PSM**;
- `VARCHAR` declara longitud y `NUMERIC` declara precisión;
- no hay tablas ni columnas duplicadas.

Ninguna de esas comprobaciones es posible sobre texto libre sin escribir un analizador
de SQL, que sería infraestructura ajena al objeto de estudio. La comprobación de claves
foráneas es la más valiosa: detecta un esquema que simplemente no se puede crear, y es
la forma de incoherencia estructural más costosa si llega al contenedor.

La contrapartida es que la plantilla Jinja2 deberá ensamblar el SQL o el modelo del ORM
a partir de la estructura. Es trabajo adicional en la Fase 5, y es exactamente donde
debe estar: en las plantillas, que son deterministas, y no en el modelo, que no lo es.

### Tercero: los tipos SQL son un enum acotado

`TipoSQL` admite once tipos de PostgreSQL. Ambas pilas usan PostgreSQL, de modo que un
único enum sirve para las dos.

El propósito es que las plantillas puedan mapear cada tipo al ORM correspondiente sin
casos imprevistos. Un tipo exótico obligaría a la plantilla a un caso por defecto, que
es donde se cuela el código incorrecto.

El prompt del agente incluye el mapeo explícito de tipos lógicos del PIM a tipos SQL,
para que la transformación sea determinista y no una interpretación del modelo.

### Cuarto: `restriccion.origen_cim` conecta el negocio con el SQL

Cada restricción puede declarar la regla de negocio (`RN-nn`) que materializa:

```
RN-01 «El número de factura debe ser único»  ->  uq_invoice_number UNIQUE (invoice_number)
RN-02 «No se puede vender sin existencia»    ->  ck_stock_no_negativo CHECK (stock_quantity >= 0)
```

Es el hilo de trazabilidad más concreto de todo el pipeline: conecta una frase que dijo
el dueño del negocio con la línea de SQL que la hace cumplir. Para la tesis es evidencia
de primer orden sobre el valor del enfoque MDA.

El campo es **opcional** porque hay restricciones puramente técnicas —una clave
primaria, un índice de rendimiento— que no provienen de ninguna regla de negocio.
Hacerlo obligatorio forzaría al modelo a inventar procedencias.

### Quinto: el alcance del detalle se fija por lo que la Fase 5 necesita

Se incluyen tablas, columnas con tipos, claves, restricciones, rutas con método y
esquemas de entrada/salida, y estructura de directorios. Se **excluyen** índices de
rendimiento, estrategia de migraciones y datos semilla.

El criterio es el mismo que en el [ADR-005](ADR-005-esquema-cim.md): cada sección debe
tener un consumidor identificado. Los índices y las migraciones no los consume ninguna
plantilla de la Fase 5, de modo que serían superficie adicional donde el modelo puede
alucinar sin que nadie aproveche el resultado.

## Alternativas consideradas

| Alternativa | Motivo del descarte |
|---|---|
| **Elección libre de pila, justificada** | Más fiel a la idea de que el PSM decide la tecnología, pero el M2T fallaría de forma impredecible al no haber plantilla. El fallo aparecería dos capas después de originarse. |
| **Pila fija codificada en el prompt** | Cero riesgo, pero eliminaría del prototipo una decisión que el `README` atribuye explícitamente a esta capa, y haría imposible evaluar si el modelo elige bien. |
| **DDL como sentencias SQL literales** | Más directo de ejecutar, pero no validable: no se puede comprobar que una clave foránea resuelva. Volvería a abrir la puerta a la alucinación sintáctica que los esquemas Pydantic cierran. |
| **Tipos SQL como texto libre** | Más flexible, pero obliga a las plantillas a un caso por defecto para tipos imprevistos, que es donde se cuela el código incorrecto. |
| **`origen_cim` obligatorio en toda restricción** | Mejoraría la trazabilidad en apariencia, pero forzaría al modelo a inventar procedencias para restricciones técnicas. |
| **Incluir índices y migraciones** | Más completo para un sistema real, pero ninguna plantilla de la Fase 5 los consume. Reconsiderable cuando exista el M2T. |

## Consecuencias

**Favorables.**
- El M2T no puede recibir una pila sin plantilla, porque el esquema lo impide antes.
- Las claves foráneas se validan realmente, detectando esquemas que no se podrían crear.
- La trazabilidad regla de negocio → restricción SQL quedó verificada en ejecuciones
  reales (`RN-01` y `RN-02` aparecieron correctamente citadas).
- El mapeo de tipos lógicos a SQL es determinista y está en el prompt, no en la
  interpretación del modelo.

**Adversas y su mitigación.**
- *El enum contiene dos pilas y la Fase 5 tendrá plantillas para una.* Si el PSM
  eligiera `express_postgresql`, el M2T fallaría. Se resuelve en esa fase, restringiendo
  la elección o completando el segundo conjunto de plantillas. Hasta entonces es un
  riesgo abierto y conocido.
- *Las plantillas deben ensamblar el SQL* a partir de la estructura, lo que es trabajo
  adicional. Aceptado: ese trabajo es determinista y verificable, a diferencia de la
  generación libre.
- *El enum de tipos SQL puede resultar insuficiente* para un dominio inesperado. Se
  ampliará si algún caso lo requiere; ampliar un enum es una operación segura y
  localizada.
- *El PSM no cubre índices ni migraciones*, de modo que el código generado será un
  esqueleto funcional y no un sistema listo para producción. Es coherente con el alcance
  declarado del prototipo.

## Relación con los objetivos de la tesis

- **Objetivo 1** (contratos estrictos): el PSM es el contrato más exigente de los tres,
  y el primero cuyas violaciones impedirían que el sistema arranque.
- **Objetivo 2** (autocorrección): las restricciones del esquema físico producen fallos
  concretos y accionables, ideales para el bucle de reparación.
- **Objetivo 3** (comparativa de motores): la capacidad de respetar un enum cerrado y de
  producir claves foráneas que resuelvan es un discriminante claro entre modelos. El
  hallazgo de la Fase 4 —un proveedor violando un enum presente en el JSON Schema—
  sugiere que esta métrica será informativa.
- **Objetivo 4** (contraste con la línea base): la trazabilidad regla de negocio →
  restricción SQL es difícil de obtener con generación directa, y por tanto uno de los
  puntos de comparación más concretos.
