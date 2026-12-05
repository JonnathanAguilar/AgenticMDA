# OE3 con la regla de la reunión 04 (análisis posterior, sin tope de costo aún)

## CIM

| Modelo | Válidos | Exactitud | IC95 | Mín. caso | USD/válido | × más barato | Latencia (s) |
|---|---|---|---|---|---|---|---|
| gpt-6-luna | 18/18 | 0.8983 | [0.8869, 0.9121] | 0.879 | 0.00252 | 1.0 | 36.6 |
| deepseek-flash | 18/18 | 0.9187 | [0.8977, 0.9411] | 0.8889 | 0.00352 | 1.4 | 21.4 |
| deepseek-v4-pro | 18/18 | 0.8941 | [0.8768, 0.916] | 0.8622 | 0.00883 | 3.5 | 21.9 |
| gpt-6.1-sol | 18/18 | 0.9436 | [0.9253, 0.9647] | 0.9091 | 0.05121 | 20.32 | 54.0 |

Mayor exactitud: **gpt-6.1-sol**. Empatados con él: ['gpt-6.1-sol']. Elegido sin tope: **gpt-6.1-sol**.

- gpt-6.1-sol - gpt-6-luna: diferencia 0.0453, IC95 [0.0275, 0.0639], empate=False
- gpt-6.1-sol - deepseek-flash: diferencia 0.0248, IC95 [0.0095, 0.0365], empate=False
- gpt-6.1-sol - deepseek-v4-pro: diferencia 0.0494, IC95 [0.0218, 0.0832], empate=False

## CIM_RF

| Modelo | Válidos | Exactitud | IC95 | Mín. caso | USD/válido | × más barato | Latencia (s) |
|---|---|---|---|---|---|---|---|
| gpt-6-luna | 18/18 | 0.998 | [0.9956, 1.0] | 0.9929 | 0.00252 | 1.0 | 36.6 |
| deepseek-flash | 18/18 | 1.0 | [1.0, 1.0] | 1.0 | 0.00352 | 1.4 | 21.4 |
| deepseek-v4-pro | 18/18 | 0.9981 | [0.9943, 1.0] | 0.9887 | 0.00883 | 3.5 | 21.9 |
| gpt-6.1-sol | 18/18 | 0.9992 | [0.9975, 1.0] | 0.995 | 0.05121 | 20.32 | 54.0 |

Mayor exactitud: **deepseek-flash**. Empatados con él: ['deepseek-flash', 'gpt-6-luna', 'deepseek-v4-pro', 'gpt-6.1-sol']. Elegido sin tope: **gpt-6-luna**.

- deepseek-flash - gpt-6-luna: diferencia 0.002, IC95 [0.0, 0.0045], empate=True
- deepseek-flash - deepseek-v4-pro: diferencia 0.0019, IC95 [0.0, 0.0057], empate=True
- deepseek-flash - gpt-6.1-sol: diferencia 0.0008, IC95 [0.0, 0.0025], empate=True

## PIM

| Modelo | Válidos | Exactitud | IC95 | Mín. caso | USD/válido | × más barato | Latencia (s) |
|---|---|---|---|---|---|---|---|
| gpt-6-luna | 15/18 | 0.9117 | [0.8882, 0.9417] | 0.8841 | 0.04431 | 1.0 | 157.9 |
| deepseek-flash | 18/18 | 0.9092 | [0.8861, 0.9374] | 0.8678 | 0.08699 | 1.96 | 66.7 |
| deepseek-v4-pro | 15/18 | 0.8809 | [0.8461, 0.9157] | 0.8347 | 0.32101 | 7.24 | 154.5 |
| gpt-6.1-sol | 18/18 | 0.9536 | [0.9414, 0.9668] | 0.9351 | 0.85188 | 19.23 | 250.2 |

Mayor exactitud: **gpt-6.1-sol**. Empatados con él: ['gpt-6.1-sol']. Elegido sin tope: **gpt-6.1-sol**.

- gpt-6.1-sol - deepseek-flash: diferencia 0.0445, IC95 [0.0263, 0.0615], empate=False

## CODE

| Modelo | Válidos | Exactitud | IC95 | Mín. caso | USD/válido | × más barato | Latencia (s) |
|---|---|---|---|---|---|---|---|
| gpt-6-luna | 18/18 | 0.9893 | [0.968, 1.0] | 0.9359 | 0.00199 | 1.42 | 24.5 |
| deepseek-flash | 18/18 | 1.0 | [1.0, 1.0] | 1.0 | 0.0014 | 1.0 | 8.8 |
| deepseek-v4-pro | 18/18 | 0.9209 | [0.8269, 1.0] | 0.7179 | 0.00399 | 2.85 | 9.7 |
| gpt-6.1-sol | 18/18 | 1.0 | [1.0, 1.0] | 1.0 | 0.02461 | 17.58 | 27.9 |

Mayor exactitud: **deepseek-flash**. Empatados con él: ['deepseek-flash', 'gpt-6-luna', 'deepseek-v4-pro', 'gpt-6.1-sol']. Elegido sin tope: **deepseek-flash**.

- deepseek-flash - gpt-6-luna: diferencia 0.0107, IC95 [0.0, 0.032], empate=True
- deepseek-flash - deepseek-v4-pro: diferencia 0.0791, IC95 [0.0, 0.1731], empate=True
- deepseek-flash - gpt-6.1-sol: diferencia 0.0, IC95 [0.0, 0.0], empate=True
