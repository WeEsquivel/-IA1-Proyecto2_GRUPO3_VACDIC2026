# Abandono de clientes

Modulo de preparacion de datos, linea base, clasificacion, calibracion y exportacion ONNX sin fuga temporal (Fase 2).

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

## Exportacion ONNX

- `exportacion.py`: entrena el modelo elegido (`gradient_boosting` `sin_calibrar`), lo exporta a `modelo.onnx` con entrada `float_input` (`float32`, `[None, 9]`) y `zipmap=False` (`probabilities` denso `[N, 2]`), verifica paridad contra `onnxruntime` (lote y fila individual) y escribe `metrics.json` con `generado`, `fecha_corte`, `umbral`, `modelo`, `variables`, metricas e importancia de variables.
- Dependencias de exportacion en `requirements-export.txt` (probado en `python:3.12-slim`).

## Uso

Desde `Proyecto_2/fase2`:

```bash
python -m abandono --explorar
python -m abandono --entrenar --horizonte-dias 90 --paso-dias 30
python -m abandono --calibrar --horizonte-dias 90 --paso-dias 30 --modelo gradient_boosting --criterio-umbral f1 --solo-resumen
python -m abandono --exportar --horizonte-dias 90 --paso-dias 30 --modelo gradient_boosting --metodo-calibracion sin_calibrar --criterio-umbral f1 --salida-dir ../models/abandono
python -m pytest abandono/tests
```
