# ADR-039 — MDA estricto: el código se genera solo desde el PSM

**Estado:** Aceptado (implementado el 15 de octubre de 2026, fase M1)
**Fecha:** 15 de octubre de 2026
**Origen:** plan de mejora M0–M6 del 14‑oct, defectos D5–D8 encontrados en la revisión del código. Modifica
[ADR-020](ADR-020-arquitectura-y-patrones-recomendados.md) (orden de PATRONES), [ADR-029](ADR-029-psm-determinista.md) (contenido
del PSM) y [ADR-036](ADR-036-roles-por-plantilla.md) (de dónde salen los permisos).

---

## Contexto

En MDA cada transformación consume solo el modelo anterior: CIM → PIM → PSM → código. La revisión del código mostró
que la cadena se saltaba capas:

- **D5. El CODE leía el CIM.**
  - La matriz de permisos se derivaba de los actores y las historias del CIM, en `m2t_service.render_esqueleto` y
    en `modelo_frontend.construir_modelo`.
  - El frontend tomaba del CIM el dominio y el glosario.
  - El PSM no tenía modelo de seguridad.
- **D6. El CODE necesitaba el PIM además del PSM.** Las firmas, las pre y postcondiciones en OCL, los atributos y las
  relaciones salían del PIM (`derivar_cuerpos`, `puntos_de_extension`, las plantillas y el contexto del Micro‑QA del
  código).
- **D7. PATRONES corría después del PSM.** Leía el CIM y el PIM y alimentaba al CODE sin pasar por el PSM.
- **D8. Había validadores que modificaban el modelo.**
  - El del PSM agregaba los CHECK de las invariantes.
  - El de ARQ completaba `estilo_elegido`.
  - El de PATRONES copiaba el `enunciado` de cada regla y los patrones del estilo.

## Decisión

1. **ARQ y PATRONES son marcas sobre el PIM**, como prevé la MDA Guide, y corren antes del PSM:
   REQUISITOS → CIM → PIM → [ARQ] → [PATRONES] → PSM → CODE → [DOCKER]. `pim_a_psm` recibe el estilo (ARQ), las
   políticas Strategy (PATRONES) y los detalles físicos del usuario, y aplica las tres clases de marcas.
2. **El PIM guardado es el completo** (`PIMCompleto`). El LLM escribe el `PIMArtifact` de siempre, y al aprobarse se
   ensambla, sin LLM, con lo que el CIM ya decidió (`services/transformaciones/cim_a_pim.py`):
   - `dominio` y `resumen_negocio`;
   - `terminos`: el término del glosario de cada entidad;
   - `acceso`: los actores humanos como roles y las operaciones que ejecuta cada uno.

   Se mantiene la decisión de C5: el LLM no modela roles; el dato se deriva. Una edición humana del PIM se valida
   como la escribe el modelo y se vuelve a ensamblar (`editar_pim`), así los permisos de una operación agregada salen
   de su historia.
3. **El PSM es autosuficiente para el M2T.** `pim_a_psm` le agrega cuatro secciones:

   | Sección | Qué lleva |
   |---|---|
   | `modelo_logico` | Los contratos del PIM refinados para la plataforma: entidades con sus atributos e invariantes, relaciones, y operaciones con entradas, resultado y pre y postcondiciones en OCL. |
   | `seguridad` | El acceso del PIM sobre el mecanismo de la plataforma (`token_hmac`: login, 401, 403). |
   | `presentacion` | Dominio, resumen y etiquetas del glosario. |
   | `politicas` | Las estrategias Strategy activas. |

   El validador del PSM comprueba que `modelo_logico` tenga exactamente las entidades, relaciones y operaciones del
   PIM.
4. **El CODE solo recibe el PSM.**
   - `generar_candidato`, `generate_code`, `build_user_prompt` y `puntos_para_el_modelo` ya no tienen parámetros
     `pim`, `cim` ni `patrones`.
   - El nodo del grafo pasa solo `psm`, y `contexto_code` se construye desde el PSM.
   - El M2T (`render_esqueleto`, `render_frontend`, `construir_modelo`, `derivar_cuerpos`, `puntos_de_extension`)
     lee todo con `services/vista_psm.py`.
   - Sus parámetros `pim`, `patrones` y `cim` quedan solo para las pruebas de plantillas y para PSM anteriores a M1.
     `psm_con_contratos` completa un PSM viejo (arnés del OE3, mutaciones, scripts de diagnóstico).
5. **Los validadores solo validan (D8):**
   - los CHECK los agrega `pim_a_psm.checks_de_invariantes`, y el validador del PSM rechaza un PSM al que le falten;
   - `estilo_elegido` lo completa `ensamblar_arquitectura`;
   - el enunciado y los patrones del estilo, `ensamblar_patrones`.
6. **La Macro‑QA sondea los permisos con la seguridad del PSM**, la misma que aplica el código. Puede seguir leyendo
   el CIM, porque validar contra los requisitos es verificación externa, no transformación.
7. **`tests/test_mda_estricto.py` fija la arquitectura:**
   - el orden de las capas;
   - que las entradas del CODE no acepten otra capa;
   - que el nodo del código no lea nada del estado salvo el PSM;
   - que el PSM traiga contratos, acceso, etiquetas y políticas;
   - que los CHECK los agregue la transformación.

## Por qué el PSM lleva los contratos del PIM

Hay dos formas de que el código dependa solo del PSM:

- **Reescribir el M2T sobre un metamodelo propio del PSM** (servicios, DTO, guardas ya traducidas). Son unas 1 400
  líneas entre `cuerpos.py`, `m2t_service.py`, `detalle.py` y `modelo_frontend.py`, y unas 140 llamadas de prueba, a
  dos semanas del congelamiento.
- **Que el PSM lleve los elementos del PIM que materializa**, junto a las tablas y rutas que los implementan. Es la
  forma de MDA con perfiles UML: el PSM es el PIM marcado y refinado para la plataforma.

Se eligió la segunda. Lo que la tesis puede afirmar es que el M2T depende de un único modelo de entrada, producido por
la transformación PIM → PSM, y que una prueba lo verifica.

## Consecuencias

- La cadena MDA es lineal y verificable: ninguna transformación lee una capa que no sea la anterior.
- El PSM crece aproximadamente el tamaño del PIM. Lo que el usuario revisa en el PSM sigue siendo físico (tipos,
  longitudes, `al_borrar`); las secciones nuevas se derivan y no se editan ahí.
- Los PSM guardados antes de M1 no generan código por sí solos (`PSMSinContratos`). Las herramientas que releen
  ejecuciones viejas los completan con `psm_con_contratos`.
- La revisión humana muestra PATRONES antes que el PSM, y el PSM ya incluye las políticas elegidas.
