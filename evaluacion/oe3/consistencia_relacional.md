# Consistencia entre repeticiones: nombres, relaciones y reglas (oe3-v3)

| Agente | Modelo | Medida | Media | Min. | Mediana | Max. | Peor caso |
|---|---|---|---|---|---|---|---|
| CIM | deepseek-flash | glosario | 0.766 | 0.584 | 0.770 | 0.917 | tienda_mascotas (6 casos) |
| CIM | deepseek-flash | equivalente | 0.876 | 0.682 | 0.916 | 1.000 | tienda_mascotas (6 casos) |
| CIM | deepseek-v4-pro | glosario | 0.809 | 0.603 | 0.840 | 1.000 | simple_tienda_barrio (6 casos) |
| CIM | deepseek-v4-pro | equivalente | 0.869 | 0.603 | 0.895 | 1.000 | simple_tienda_barrio (6 casos) |
| CIM | gpt-6-luna | glosario | 0.509 | 0.426 | 0.519 | 0.603 | simple_tienda_barrio (6 casos) |
| CIM | gpt-6-luna | equivalente | 0.734 | 0.598 | 0.745 | 0.857 | farmacia (6 casos) |
| CIM | gpt-6.1-sol | glosario | 0.583 | 0.452 | 0.566 | 0.769 | tienda_mascotas (6 casos) |
| CIM | gpt-6.1-sol | equivalente | 0.858 | 0.722 | 0.820 | 1.000 | kardex_llantas (6 casos) |
| PIM | deepseek-flash | entidades | 1.000 | 1.000 | 1.000 | 1.000 | facturacion_tienda (6 casos) |
| PIM | deepseek-flash | relaciones | 0.941 | 0.818 | 0.979 | 1.000 | inventario_proveedores (6 casos) |
| PIM | deepseek-flash | cardinalidad | 1.000 | 1.000 | 1.000 | 1.000 | facturacion_tienda (6 casos) |
| PIM | deepseek-flash | reglas | 0.861 | 0.454 | 0.917 | 1.000 | inventario_proveedores (6 casos) |
| PIM | deepseek-v4-pro | entidades | 0.944 | 0.833 | 1.000 | 1.000 | simple_tienda_barrio (5 casos) |
| PIM | deepseek-v4-pro | relaciones | 0.862 | 0.733 | 0.852 | 1.000 | facturacion_tienda (5 casos) |
| PIM | deepseek-v4-pro | cardinalidad | 1.000 | 1.000 | 1.000 | 1.000 | facturacion_tienda (5 casos) |
| PIM | deepseek-v4-pro | reglas | 0.813 | 0.679 | 0.833 | 1.000 | farmacia (5 casos) |
| PIM | gpt-6-luna | entidades | 0.967 | 0.833 | 1.000 | 1.000 | simple_tienda_barrio (5 casos) |
| PIM | gpt-6-luna | relaciones | 0.822 | 0.733 | 0.778 | 1.000 | facturacion_tienda (5 casos) |
| PIM | gpt-6-luna | cardinalidad | 0.846 | 0.333 | 1.000 | 1.000 | simple_tienda_barrio (5 casos) |
| PIM | gpt-6-luna | reglas | 0.767 | 0.635 | 0.735 | 1.000 | tienda_mascotas (5 casos) |
| PIM | gpt-6.1-sol | entidades | 1.000 | 1.000 | 1.000 | 1.000 | facturacion_tienda (6 casos) |
| PIM | gpt-6.1-sol | relaciones | 0.896 | 0.733 | 0.933 | 1.000 | facturacion_tienda (6 casos) |
| PIM | gpt-6.1-sol | cardinalidad | 0.967 | 0.800 | 1.000 | 1.000 | inventario_proveedores (6 casos) |
| PIM | gpt-6.1-sol | reglas | 0.911 | 0.826 | 0.904 | 1.000 | kardex_llantas (6 casos) |
