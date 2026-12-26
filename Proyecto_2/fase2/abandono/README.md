# Abandono de clientes

Modulo de preparacion de datos, linea base y clasificacion de abandono sin fuga temporal (Fase 2).

## Definicion de etiqueta

Dada una `fecha_corte` y un `horizonte_dias` (90 dias por defecto):

- Cohorte: clientes con al menos una venta identificada con `fecha <= fecha_corte`.
- Ventana futura: `(fecha_corte, fecha_corte + horizonte_dias]`.
- `abandono = 1` si el cliente no registra ninguna compra en la ventana futura; `0` en caso contrario.

El modulo rechaza ventanas futuras incompletas (`fecha_corte + horizonte_dias > ultima_venta`).

## Variables

Las 9 variables coinciden con `Proyecto_2/servidores/marketing/src/clienteBd.ts` y `src/abandono.ts`:

- `recencia_dias`
- `frecuencia`
- `monto_total`
- `ticket_promedio`
- `unidades_totales`
- `categorias_distintas`
- `pct_receta`
- `antiguedad_dias`
- `afiliado_lealtad`

Todas se calculan exclusivamente con registros cuya fecha es menor o igual a `fecha_corte`.

## Clasificadores y particion temporal

En `entrenamiento.py` se entrenan y comparan con embargo temporal estricto (`fin_ventana_train <= fecha_corte_test`):

- `linea_base`: `DummyClassifier(strategy="most_frequent")`
- `linea_base_recencia`: regla heuristica `recencia_dias > horizonte_dias`
- `regresion_logistica`: `StandardScaler` + `LogisticRegression(class_weight="balanced")`
- `bosque_aleatorio`: `RandomForestClassifier` balanceado
- `gradient_boosting`: `GradientBoostingClassifier`

Se reportan `accuracy`, `precision`, `recall`, `f1`, `roc_auc`, `pr_auc`, `brier` y matriz de confusion en holdout completo, subconjunto de clientes activos (`recencia_dias <= horizonte_dias`) y validacion cruzada expansiva temporal. El criterio de seleccion del mejor clasificador real es `pr_auc` (desempate: `roc_auc`, `f1` y menor `brier`).

## Uso

Desde `Proyecto_2/fase2`:

```bash
python -m abandono --explorar
python -m abandono --entrenar --horizonte-dias 90 --paso-dias 30
python -m abandono --entrenar --horizonte-dias 90 --solo-activos
python -m pytest abandono/tests
```
