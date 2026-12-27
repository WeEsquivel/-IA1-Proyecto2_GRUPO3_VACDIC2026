# Reporte de modelos de ML

Resume los dos modelos que se entrenan en la Fase 2 con los datos de práctica. Las cifras salen de `Proyecto_2/models/`.

## 1. Clasificador de abandono

### Etiqueta

Para una fecha de corte, entran los clientes con al menos una compra hasta ese día. Un cliente es abandono si no compra en los 90 días siguientes. El horizonte y los cortes son parámetros (`--horizonte-dias`, `--paso-dias`, `--corte-test`).

### Variables

Se calculan solo con ventas hasta la fecha de corte, y hay pruebas automáticas que lo revisan.

`recencia_dias`, `frecuencia`, `monto_total`, `ticket_promedio`, `unidades_totales`, `categorias_distintas`, `pct_receta`, `antiguedad_dias` y `afiliado_lealtad`.

### Validación temporal

Se entrena con cortes antiguos y se prueba con el más reciente. No hay partición aleatoria de clientes.

| Conjunto | Cortes | Filas | Abandonos | Tasa |
|---|---|---:|---:|---:|
| Entrenamiento | 10 cortes, del 2025-09-06 al 2026-06-03 | 1108 | 125 | 11.3 % |
| Prueba | 2026-09-01, ventana hasta el 2026-11-30 | 120 | 39 | 32.5 % |

### Comparación de modelos

Resultados en el conjunto de prueba con umbral 0.5. La clase positiva es abandono.

| Modelo | Precision | Recall | F1 | ROC-AUC | PR-AUC | TN | FP | FN | TP |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Siempre la clase mayoritaria | 0.000 | 0.000 | 0.000 | 0.500 | 0.325 | 81 | 0 | 39 | 0 |
| Regla de recencia mayor a 90 días | 0.963 | 0.667 | 0.788 | 0.827 | 0.750 | 80 | 1 | 13 | 26 |
| Regresión logística | 0.578 | 0.949 | 0.718 | 0.955 | 0.940 | 54 | 27 | 2 | 37 |
| Bosque aleatorio | 0.720 | 0.923 | 0.809 | 0.958 | 0.936 | 67 | 14 | 3 | 36 |
| Gradient boosting | 0.968 | 0.769 | 0.857 | 0.950 | 0.942 | 80 | 1 | 9 | 30 |

El desbalance se trata con pesos de clase en la regresión logística y en el bosque, y en gradient boosting con el ajuste del umbral.

Se eligió **gradient boosting** porque tiene el PR-AUC más alto en la prueba, además del mejor F1 y el menor error de probabilidad (Brier 0.067).

En la validación cruzada temporal de 7 cortes el resultado es bastante más bajo, con ROC-AUC de 0.69 y PR-AUC de 0.42, y la regresión logística queda arriba en PR-AUC con 0.46. La prueba tiene 27 clientes que ya llevaban más de 90 días sin comprar y son los casos fáciles. Entre los 93 clientes activos el modelo baja a ROC-AUC de 0.861.

### Umbral

Se eligió con las predicciones fuera de muestra de los cortes de entrenamiento (836 filas, 116 abandonos).

| Criterio | Umbral | Precision | Recall | F1 | FP | FN |
|---|---:|---:|---:|---:|---:|---:|
| F1 | 0.25 | 0.524 | 0.466 | 0.493 | 49 | 62 |
| Youden | 0.21 | 0.505 | 0.474 | 0.489 | 54 | 61 |
| F2 | 0.05 | 0.255 | 0.672 | 0.370 | 228 | 38 |

Se usa **0.25**. Con 0.05 se detectan 24 abandonos más, pero la campaña llega a 179 clientes más que no se iban a ir. En el conjunto de prueba, con 0.25 salen precision 0.795, recall 0.897, F1 0.843 y la matriz TN 72, FP 9, FN 4, TP 35.

### Interpretación

| Variable | Importancia |
|---|---:|
| `recencia_dias` | 0.754 |
| `ticket_promedio` | 0.069 |
| `pct_receta` | 0.054 |
| `unidades_totales` | 0.047 |
| `monto_total` | 0.036 |
| `frecuencia` | 0.026 |
| `antiguedad_dias` | 0.012 |
| `categorias_distintas` | 0.002 |
| `afiliado_lealtad` | 0.000 |

Dicho sin tecnicismos, lo que más pesa para marcar a un cliente en riesgo es el tiempo que lleva sin comprar. Cuánto gasta por visita y qué parte de sus compras lleva receta influyen mucho menos.

Las decisiones de retención están en [decisiones_retencion_combos.md](decisiones_retencion_combos.md).

## 2. Reglas de asociación

### Canastas y mínimos

Cada venta es una canasta de productos. Se usa FP-Growth con soporte mínimo 0.005, confianza mínima 0.2, hasta 3 productos por regla y solo reglas con lift mayor que 1. Con 6100 canastas salen 8 reglas.

El nivel es producto. Por categoría salen 6 reglas, pero recomendar las categorías más vendidas ya acierta el 93.4 %, así que no sirve para distinguir. Subir los mínimos a 0.02 y 0.5 deja 5 reglas y el acierto baja a 52.6 %.

### Reglas

| Si lleva | Se sugiere | Soporte | Confianza | Lift |
|---|---|---:|---:|---:|
| Multiversina | Suero oral | 0.030 | 0.758 | 8.04 |
| Suero oral | Multiversina | 0.030 | 0.317 | 8.04 |
| Vibranium-C | Vitamina C | 0.026 | 0.762 | 6.88 |
| Vitamina C | Vibranium-C | 0.026 | 0.237 | 6.88 |
| Pañuelos desechables | Antigripal | 0.128 | 0.946 | 4.26 |
| Antigripal | Pañuelos desechables | 0.128 | 0.578 | 4.26 |
| Jarabe para la tos | Antigripal | 0.090 | 0.909 | 4.09 |
| Antigripal | Jarabe para la tos | 0.090 | 0.405 | 4.09 |

### Evaluación contra la línea base

Se apartan las últimas 4 semanas, desde el 2026-11-02. Con un producto de cada canasta se intenta acertar otro en 5 sugerencias. Son 302 consultas sobre 138 canastas con dos o más productos.

| Método | Acierto en 5 |
|---|---:|
| Más vendidos, línea base | 74.5 % |
| Solo reglas | 65.9 % |
| Reglas y completar con los más vendidos | 80.1 % |

Las reglas solas no superan la línea base. Hay 19 productos y los 5 más vendidos ya cubren casi todos los pares frecuentes. La mezcla la supera en 7.6 % relativo.

### Decisiones

- Para recomendar conviene usar primero las reglas y completar con los más vendidos.
- El filtro de negocio en `fase2/reglas/negocio.py` no sugiere al cliente nada que requiera receta ni que no tenga existencias.
- Combos propuestos, ordenados por lift multiplicado por margen: Vibranium-C con Vitamina C, Multiversina con Suero oral y Jarabe para la tos con Antigripal.

## 3. Cómo repetirlo

Desde `Proyecto_2/fase2`, con la base encendida.

```bash
python -m abandono --exportar --horizonte-dias 90 --paso-dias 30 --modelo gradient_boosting --metodo-calibracion sin_calibrar --criterio-umbral f1 --salida-dir ../models/abandono
python -m reglas --soporte-min 0.005 --confianza-min 0.2
```
