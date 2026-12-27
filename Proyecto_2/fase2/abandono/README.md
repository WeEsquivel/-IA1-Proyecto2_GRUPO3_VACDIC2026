# Abandono de clientes

Modulo de preparacion de datos, linea base, clasificacion, calibracion y ajuste de umbral sin fuga temporal (Fase 2).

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

## Clasificadores, calibracion y umbral

- `entrenamiento.py`: particion temporal con embargo estricto (`fin_ventana_train <= fecha_corte_test`), `linea_base` (`DummyClassifier`), `linea_base_recencia` (`recencia_dias > horizonte_dias`), `regresion_logistica`, `bosque_aleatorio` y `gradient_boosting`.
- `calibracion.py`: genera predicciones OOF temporales con embargo, compara `sin_calibrar`, `sigmoid` (Platt scaling sobre `logit(p)`) e `isotonic` mediante leave-one-cutoff-out (`Brier`, `log_loss`, `ECE`) y ajusta el umbral con `f1`, `f2` o `youden` sin tocar el holdout.

## Uso

Desde `Proyecto_2/fase2`:

```bash
python -m abandono --explorar
python -m abandono --entrenar --horizonte-dias 90 --paso-dias 30
python -m abandono --calibrar --horizonte-dias 90 --paso-dias 30 --modelo gradient_boosting --criterio-umbral f2 --solo-resumen
python -m pytest abandono/tests
```
