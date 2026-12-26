# Abandono de clientes

Modulo de preparacion de etiquetas y variables para el modelo de abandono (Fase 2).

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

## Uso

Desde `Proyecto_2/fase2`:

```bash
python -m abandono --explorar
python -m abandono --fecha-corte YYYY-MM-DD --horizonte-dias 90
python -m pytest abandono/tests
```
