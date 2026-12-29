# El subconjunto de OCL del pipeline

> M4b (A4). Parte de la [conformidad con MDA/OMG](conformidad-omg.md). Decisión: [ADR‑022](../decisiones/ADR-022-subconjunto-ocl.md) (el subconjunto de OCL) y [ADR‑043](../decisiones/ADR-043-conformidad-omg.md).

Las invariantes y las pre y postcondiciones del PIM se escriben en un **subconjunto de OCL 2.4** (OMG, formal/14‑02‑03).
No es un dialecto propio: toda expresión válida aquí es OCL, salvo las desviaciones listadas en [§3](#3-desviaciones-respecto-de-ocl-24).
El subconjunto es lo mínimo para las reglas de una PYME de comercio: unicidad, totales, existencias y estados.

Dónde vive:

| Pieza | Archivo | Qué hace |
|---|---|---|
| Gramática | `services/ocl/sintaxis.py` (`GRAMATICA`, Lark LALR) | Analiza la expresión y arma el árbol |
| Comprobador | `services/ocl/comprobador.py` | Verifica que la expresión nombre cosas que existen en el PIM y que esté bien tipada (Micro‑QA) |
| A SQL | `services/ocl/sql.py` (`a_check`) | Invariante de una fila → `CHECK` del PSM |
| A Python | `services/transformaciones/ocl_a_python.py` | Pre y postcondiciones → guardas y efectos del código |
| Oráculo | `services/oraculo.py` | Evalúa las postcondiciones en la base después de cada sonda |

## 1. Gramática (EBNF)

Transcrita de `GRAMATICA`. La precedencia va de menor a mayor, de arriba abajo. `tests/test_mda_documentos.py` comprueba
que cada símbolo terminal de la gramática aparece aquí.

```ebnf
expr      ::= expr "implies" disj | disj
disj      ::= disj "or" conj      | conj
conj      ::= conj "and" neg      | neg
neg       ::= "not" neg           | comp
comp      ::= arit COMP arit      | arit
arit      ::= arit SUMA term      | term
term      ::= term PROD factor    | factor
factor    ::= "-" factor          | postfijo

postfijo  ::= postfijo "." NOMBRE [ PRE ]                             (* navegación *)
            | postfijo "." NOMBRE "(" ")"                             (* llamada: solo allInstances *)
            | postfijo "->" NOMBRE "(" [ iterador ] [ expr ] ")"      (* operación de colección *)
            | atomo
iterador  ::= NOMBRE "|"
atomo     ::= NOMBRE | NUMERO | CADENA | "true" | "false" | "null" | "(" expr ")"

PRE       ::= "@pre"
COMP      ::= "<>" | "<=" | ">=" | "=" | "<" | ">"
SUMA      ::= "+" | "-"
PROD      ::= "*" | "/"
CADENA    ::= "'" { carácter distinto de "'" } "'"
NUMERO    ::= dígito { dígito } [ "." dígito { dígito } ]
NOMBRE    ::= ( letra | "_" ) { letra | dígito | "_" }
```

La gramática es más amplia de lo que se acepta: `x->cualquiera()` parsea. El comprobador restringe:
- las operaciones de colección (`->`) a `size`, `isEmpty`, `notEmpty`, `sum`, `includes`, `excludes`, `forAll`, `exists`,
  `select`, `reject`, `collect`, `isUnique` y `any`;
- las llamadas con `.` a `<Entidad>.allInstances()`.

Ejemplos reales del corpus:

```ocl
self.stock_quantity >= 0
self.total = self.subtotal - self.discount_amount + self.vat_amount
invoice.allInstances()->isUnique(i | i.invoice_number)
lines->forAll(l | l.quantity > 0)
self.product.stock_quantity = self.product.stock_quantity@pre - quantity
self.status = 'anulada' implies self.invoice_number <> ''
```

## 2. Cobertura respecto de OCL 2.4

| Construcción de OCL 2.4 | ¿Incluida? | Nota |
|---|---|---|
| Navegación a atributos y roles (`self.a`, `self.rol.a`) | Sí | Los roles salen de las relaciones del PIM |
| Navegación sobre colecciones (`lineas.cantidad`, collect implícito) | Sí | |
| `@pre` | Sí, acotado | Solo en postcondiciones y solo sobre una navegación (§3) |
| `result` | Sí | Solo en postcondiciones; su tipo no se comprueba |
| `T.allInstances()` | Sí | |
| `and`, `or`, `not`, `implies` | Sí | |
| `xor` | No | |
| `=`, `<>`, `<`, `<=`, `>`, `>=` | Sí | |
| `+`, `-`, `*`, `/`, `-` unario | Sí | |
| `div`, `mod`, `abs`, `max`, `min`, `round`, `floor` | No | |
| Literales enteros, reales, cadenas, `true`, `false`, `null` | Sí | |
| `invalid` | No | |
| `Tipo::literal` (literal de enumeración) | No | Se escribe como texto (§3) |
| `->size()`, `->isEmpty()`, `->notEmpty()`, `->sum()` | Sí | |
| `->includes(x)`, `->excludes(x)` | Sí | |
| `->forAll`, `->exists`, `->select`, `->reject`, `->collect`, `->isUnique`, `->any` | Sí | El iterador lleva nombre: `->forAll(l \| …)` |
| `->one`, `->sortedBy`, `->count`, `->closure` | No | |
| `->iterate(acc; …)` | No | |
| Operaciones de conjuntos (`union`, `intersection`, `including`, `excluding`, `asSet`, `first`, `at`) | No | |
| Operaciones de cadenas (`concat`, `size`, `substring`, `toUpper`) | No | |
| `let … in` | No | |
| `if … then … else … endif` | No | Una regla condicional se escribe con `implies` |
| Tuplas (`Tuple{…}`) y literales de colección (`Set{…}`) | No | |
| `oclIsKindOf`, `oclIsTypeOf`, `oclAsType` | No | El PIM no tiene herencia entre entidades |
| Definiciones (`def:`), `body:`, `derive:` | No | Una derivación se escribe como invariante de igualdad (`self.total = …`) |

## 3. Desviaciones respecto de OCL 2.4

1. **Literal de enumeración como texto.** Se escribe `self.status = 'anulada'` y no `Estado::anulada`. El PIM no declara
   tipos enumerados con nombre: cada atributo `enumeracion` trae sus `valores_admitidos`. Aun así, el comprobador
   rechaza un texto que no esté entre los valores admitidos (`_valor_admitido`), que es la garantía que da el literal tipado.
2. **Fechas y meses comparables (extensión).** OCL estándar no tiene tipos de fecha. Aquí `fecha`, `fecha_hora` y `mes`
   (M2) forman una categoría temporal: se comparan y se ordenan entre sí. Comparar una fecha con un mes significa «cae en
   ese mes».
3. **`@pre` solo sobre navegaciones**, como `self.stock@pre` o `self.product.stock@pre`, y solo en postcondiciones.
   OCL admite `@pre` sobre cualquier propiedad, incluidas las operaciones de consulta; aquí solo hace falta el valor
   previo de un atributo.
4. **Identidad por clave (extensión).** Una instancia se compara con una `referencia`: `p = patient_id` quiere decir
   «la instancia cuya clave es `patient_id`». Así se escribe, en el PIM, el «cargar por clave» que hace el código.
5. **`null` se compara con cualquier tipo** (`self.void_datetime = null`). En OCL, `null` pertenece a todos los tipos;
   aquí no se modela `invalid`.
6. **Las condiciones son booleanas.** No es una desviación, sino una regla de OCL que el comprobador aplica desde M2:
   una invariante o una pre o postcondición cuyo tipo no es booleano se rechaza (`errores_de`).

## 4. Reglas de tipado (`services/ocl/comprobador.py`)

El comprobador no evalúa la expresión. Comprueba que nombre cosas que existen y que sus operandos tengan el tipo que
pide cada operador. Es la parte de OCL que el Micro‑QA puede garantizar sin datos.

**Tipos internos**

| Tipo | Qué es | De dónde sale |
|---|---|---|
| `Objeto(entidad)` | Una instancia | `self`, un rol a uno, un elemento de una colección de entidades |
| `ColeccionDe(elemento)` | Varias instancias o valores | Un rol a muchos, una entrada `lista`, `allInstances()`, `select`, `collect` |
| `Valor(tipo, admitidos)` | Un escalar del PIM, con sus valores si es enumeración | Un atributo, una entrada, un literal |
| `Opaco` | Algo cuyo tipo el PIM describe en texto | `result` y lo que se navega desde él |

**Variables visibles**
- En una invariante, `self` es la entidad.
- En una precondición, `self` es la entidad propietaria y además están las entradas de la operación. Una entrada `lista`
  es una colección de su `tipo_elemento`.
- En una postcondición, lo mismo, más `result` y `@pre`.
- Un nombre de entidad solo se usa como origen de `allInstances()`.

**Roles.** Cada relación crea un rol en los dos extremos, con el identificador de la otra entidad. Que el rol sea un
objeto o una colección lo decide la cardinalidad:

| Cardinalidad | Rol en el origen (hacia el destino) | Rol en el destino (hacia el origen) |
|---|---|---|
| `uno_a_uno` | objeto | objeto |
| `muchos_a_uno` | objeto | colección |
| `uno_a_muchos` | colección | objeto |
| `muchos_a_muchos` | colección | colección |

**Categorías y operadores.** Los tipos lógicos se agrupan en categorías:
- *número*: `entero`, `decimal` y `referencia`;
- *texto*: `texto` y `enumeracion`;
- *booleano*: `booleano`;
- *temporal*: `fecha`, `fecha_hora` y `mes`;
- *instancia* y *colección*.

| Operador | Exige | Da |
|---|---|---|
| `and`, `or`, `implies`, `not` | booleanos | booleano |
| `+`, `-`, `*`, `/`, `-` unario | números | número |
| `<`, `<=`, `>`, `>=` | dos de la misma categoría: número, texto o temporal | booleano |
| `=`, `<>` | dos de la misma categoría; `null` con cualquiera; instancia con número (clave) | booleano |
| `->size()`, `->sum()` | colección | número |
| `->isEmpty()`, `->notEmpty()`, `->includes`, `->excludes`, `->forAll`, `->exists`, `->isUnique` | colección | booleano |
| `->select`, `->reject` | colección | la misma colección |
| `->collect(x \| e)` | colección | colección del tipo de `e` |
| `->any(x \| e)` | colección | su elemento |

Un error indica qué falta y qué sí está disponible: atributos, roles, variables visibles o valores admitidos. Ese texto
es el que recibe el LLM al reparar el PIM.

## 5. Pendiente: condiciones derivables del modelo

> Anotado el 23‑oct (congelamiento). Se implementa después del OE3 para no mover la línea base.

**Qué pasa hoy.** El agente del PIM escribe todo el OCL, también las condiciones que solo repiten lo que el modelo ya
declara. Ejemplo visto en revisión: la precondición `product_code <> '' and product_code <> null` sobre una entrada
con `obligatorio: true`. Esa condición no formaliza ninguna regla `RN-xx` del CIM: es la multiplicidad `[1]` del
parámetro escrita a mano.

**Por qué importa.** Contradice la regla del proyecto (el metamodelo es la fuente; el LLM, solo para lenguaje natural):
lo derivable del modelo no debe depender del LLM. Además, la misma condición puede salir distinta en cada corrida
(orden, si se incluye `<> ''` o no), lo que agrega variación ajena a lo que mide el OE3. No es un defecto de
ejecución: `ocl_a_python` la traduce a `x != '' and x is not None`, que rechaza `None` sin error.

**Cambio propuesto** (estimado: media jornada, con la regresión de 1 corrida por caso):

1. Un paso determinista después del agente del PIM que derive de cada entrada `obligatorio: true` la precondición
   `x <> null`, y además `x <> ''` si es de texto. Las entradas `lista` y las opcionales no se tocan.
2. Reemplazar por la derivada toda precondición del LLM que solo diga «obligatorio», para que no quede duplicada.
3. Ajustar el prompt del PIM (Atlas) para que el LLM escriba solo el OCL de las reglas `RN-xx`.
4. Pruebas en `tests/test_pim_schema.py` y regresión de 1 corrida por caso.

**Si no se implementa antes del manuscrito**, declararlo como amenaza a la validez interna: parte del OCL medido lo
produce el LLM aunque sea derivable del PIM.
