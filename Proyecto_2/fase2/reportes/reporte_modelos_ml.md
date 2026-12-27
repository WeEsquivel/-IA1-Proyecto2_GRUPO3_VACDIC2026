# Reporte de modelos de ML

Resume los dos modelos que se entrenan en la Fase 2 con los datos de práctica. Las cifras salen de `Proyecto_2/models/`.

## 1. Clasificador de abandono

### Etiqueta

Para una fecha de corte, entran los clientes con al menos una compra hasta ese día. Un cliente es abandono si no compra en los 60 días siguientes. El horizonte y los cortes son parámetros (`--horizonte-dias`, `--paso-dias`, `--corte-test`).

### Variables

Se calculan solo con ventas hasta la fecha de corte, y hay pruebas automáticas que lo revisan. Son 13.

`recencia_dias`, `frecuencia`, `monto_total`, `ticket_promedio`, `unidades_totales`, `categorias_distintas`, `pct_receta`, `antiguedad_dias`, `afiliado_lealtad`, `tendencia_compras_90d`, `pct_uso_promocion`, `sucursal_habitual_id` y `segmento_kmeans`.

El segmento sale de un K-means con 3 grupos y silueta de 0.319.

### Validación temporal

Se entrena con cortes antiguos y se prueba con el más reciente. No hay partición aleatoria de clientes.

| Conjunto | Cortes | Filas | Abandonos | Tasa |
|---|---|---:|---:|---:|
| Entrenamiento | 12 cortes, del 2025-09-06 al 2026-08-02 | 1348 | 224 | 16.6 % |
| Prueba | 2026-10-01, ventana hasta el 2026-11-30 | 120 | 42 | 35.0 % |

### Comparación de modelos

Resultados en el conjunto de prueba con umbral 0.5. La clase positiva es abandono.

| Modelo | Precision | Recall | F1 | ROC-AUC | PR-AUC | TN | FP | FN | TP |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Siempre la clase mayoritaria | 0.000 | 0.000 | 0.000 | 0.500 | 0.350 | 78 | 0 | 42 | 0 |
| Regla de recencia mayor a 45 días | 0.974 | 0.881 | 0.925 | 0.934 | 0.899 | 77 | 1 | 5 | 37 |
| Regla de recencia mayor a 60 días | 0.973 | 0.857 | 0.911 | 0.922 | 0.884 | 77 | 1 | 6 | 36 |
| Regresión logística | 0.780 | 0.929 | 0.848 | 0.967 | 0.966 | 67 | 11 | 3 | 39 |
| Árbol de decisión | 0.750 | 0.929 | 0.830 | 0.944 | 0.914 | 65 | 13 | 3 | 39 |
| Bosque aleatorio | 0.884 | 0.905 | 0.894 | 0.947 | 0.929 | 73 | 5 | 4 | 38 |
| Gradient boosting | 0.974 | 0.881 | 0.925 | 0.954 | 0.953 | 77 | 1 | 5 | 37 |

El desbalance se trata con pesos de clase y con el ajuste del umbral.

El modelo exportado es **gradient boosting**. Tiene el PR-AUC medio más alto en la validación cruzada temporal de 10 cortes y, entre los cuatro clasificadores, el menor error de probabilidad en la prueba, con Brier 0.050. En la prueba la regresión logística lo supera en ROC-AUC y PR-AUC.

| Modelo | F1 | ROC-AUC | PR-AUC |
|---|---:|---:|---:|
| Regresión logística | 0.390 | 0.745 | 0.534 |
| Árbol de decisión | 0.409 | 0.704 | 0.416 |
| Bosque aleatorio | 0.477 | 0.780 | 0.534 |
| Gradient boosting | 0.464 | 0.761 | 0.547 |

Dos límites a tener presentes. La regla de 45 días empata en F1 con el modelo, que la supera en ROC-AUC y PR-AUC. Y la prueba tiene 37 clientes que ya llevaban más de 60 días sin comprar, que son los casos fáciles. Entre los 83 clientes activos hay 6 abandonos y el modelo detecta 1.

### Umbral

El criterio es el costo. Cada contacto de campaña cuesta Q25, un cliente perdido son Q200 de margen y se asume que la campaña recupera al 40 %. Se evalúa con las predicciones fuera de muestra de los cortes de entrenamiento (1188 filas, 217 abandonos).

| Umbral | Precision | Recall | F1 | FP | FN | Costo total | Ahorro frente a no actuar |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.12 | 0.477 | 0.700 | 0.567 | 167 | 65 | Q39 215 | Q4 185 |
| 0.28 | 0.683 | 0.567 | 0.620 | 57 | 94 | Q38 060 | Q5 340 |

Se usa **0.28**, el de menor costo. En el conjunto de prueba da precision 0.974, recall 0.881, F1 0.925 y la matriz TN 77, FP 1, FN 5, TP 37.

### Interpretación

La importancia por permutación mide cuánto baja el PR-AUC al desordenar una variable. `recencia_dias` lo baja 0.549 y ninguna otra llega a 0.01. En palabras simples, lo que marca a un cliente en riesgo es el tiempo que lleva sin comprar.

Un caso concreto es el cliente 90, con 53 % de riesgo. Lleva 58 días sin comprar, cuando la mitad de los clientes que siguen viniendo vuelven en 10 días o menos. Además bajó su ritmo de visitas y gasta Q55.96 por visita frente a Q70.66 de un cliente activo típico.

### Clientes en riesgo y decisión

Entre los clientes activos queda uno en riesgo con el umbral 0.28, el cliente 90, del segmento de actividad regular y alto valor. La campaña propuesta es un contacto directo con un cupón de reactivación de 10 a 15 % y un combo de sus productos habituales.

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
python -m abandono --exportar --horizonte-dias 60 --paso-dias 30 --modelo gradient_boosting --metodo-calibracion sin_calibrar --criterio-umbral costo --salida-dir ../models/abandono
python -m reglas --soporte-min 0.005 --confianza-min 0.2
```
