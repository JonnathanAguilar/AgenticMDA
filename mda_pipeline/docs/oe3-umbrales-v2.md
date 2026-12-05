# OE3: umbrales de selección de modelos (propuesta v2)

> Redactada el 17‑oct‑2026, **antes** de conocer los resultados de la regresión M5, para que
> ningún umbral se calibre a la medida de un modelo. Se discute en la reunión del 24‑oct y se
> registra antes de la primera corrida del OE3 (2‑nov). Archivo:
> [`benchmarks/umbrales_v2.json`](../benchmarks/umbrales_v2.json).

## Qué se elige y cómo

Se elige un modelo para cada agente de la cadena de modelos MDA que usa un LLM: CIM, PIM y CODE. Los modelos se prueban
del más barato al más caro, y se queda el primero que alcanza **todos** los umbrales de su
agente ([ADR‑023](decisiones/ADR-023-seleccion-jerarquica-de-modelos.md)). Cada agente recibe la **misma
entrada congelada** para todos los modelos, tomada de una corrida aprobada de la regresión M5,
así que solo cambia el modelo. Son 6 casos × 3 repeticiones, es decir 18 ensayos por agente y
modelo.

Quedan fuera del OE3:
- REQUISITOS: su salida es el contrato que el dueño revisa, edita y aprueba en la inspección de
  requisitos. La valida una persona, no una métrica, y la cadena de modelos MDA empieza en el
  CIM. Queda con modelo fijo (`deepseek-flash`) y su validez se informa como dato, sin umbral;
- ARQ y PATRONES, porque están apagados en los experimentos;
- el chat, porque solo corre con un humano;
- el agente de aceptación de la Macro‑QA, que es el instrumento de medición: su modelo queda
  fijo (`deepseek-flash`) para no cambiar la regla con que se mide.

## Métricas y umbrales propuestos

Ninguna métrica usa referencias manuales (descartadas el 16‑oct): todas se calculan sin juicio
humano.

| Agente | Validez | Métricas (umbral) |
|---|---|---|
| CIM | 0,90 | **Consistencia del glosario** entre repeticiones, Jaccard de identificadores (0,60) |
| PIM | 0,90 | **Operaciones derivadas sin LLM** (0,60) · transformable a PSM (0,90) · consistencia de entidades (0,80) |
| CODE | 0,90 | **Tasa semántica** de la Macro‑QA (0,90) · criterios de aceptación congelados cumplidos (0,80) |

En negrita, la métrica principal (desempata si ningún modelo cumple). La justificación de cada
valor está en el JSON: sale de lo que el usuario necesita (por ejemplo, «nueve de cada diez»),
no de lo observado.

## Lo que tienen que decidir los tutores

1. **¿Las métricas miden lo que el OE3 promete?** Se propone dejar REQUISITOS fuera de la
   selección (decisión del autor del 17‑oct): sin una lista correcta contra la cual comparar, solo
   se podría medir su estabilidad, y su salida la aprueba el usuario.
2. **Los valores.** Una vez registrados no se tocan.
3. **Repeticiones contra presupuesto.** Con 2 USD por cuenta, si hay que llegar a los modelos más
   caros en PIM o CODE, ¿se baja a 2 repeticiones por caso para esos modelos?

## Calendario

| Fecha | Paso |
|---|---|
| 17‑oct | Propuesta en el repositorio, antes de los resultados de M5 |
| 24‑oct | Reunión: se discute |
| 25‑oct | El autor la registra (`estado: registrado`, `fecha_registro`) |
| hasta 31‑oct | El arnés calcula estas métricas y reemplaza `umbrales.json` |
| 2‑12‑nov | Corridas del OE3 y corrida final con la combinación elegida |
| 23‑nov | OE3 cerrado |
