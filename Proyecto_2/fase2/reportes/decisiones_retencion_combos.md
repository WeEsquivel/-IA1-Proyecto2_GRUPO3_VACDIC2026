# Decisiones de retencion y 3 combos o acomodos

Documento de soporte para el **Issue 63** (Milestone 4), construido a partir de los artefactos vigentes en `Proyecto_2/models/`:

- Modelo de abandono: `Proyecto_2/models/abandono/metrics.json` (`gradient_boosting`, `sin_calibrar`, fecha de corte `2026-09-01`, umbral `0.25` por criterio `f1`).
- Reglas de asociacion: `Proyecto_2/models/reglas/reglas.json` y `metrics.json` (`fpgrowth`, 8 reglas, `6100` canastas, fecha de corte `2026-11-02`).

## 1. Diagnostico de abandono y prioridades de retencion

En el holdout completo (`n = 120`, `39` positivos, tasa `0.325`) el modelo alcanza `ROC-AUC = 0.9495`, `PR-AUC = 0.9417`, `Brier = 0.0674`, `F1 = 0.8434` (`recall = 0.8974`, `precision = 0.7955`). En clientes activos (`recencia_dias <= 90`, `n = 93`, `13` positivos, tasa `0.1398`) alcanza `ROC-AUC = 0.8611`, `PR-AUC = 0.7028`, `Brier = 0.0745`, `F1 = 0.6000` (`recall = 0.6923`, `precision = 0.5294`).

Variables con mayor peso en el arbol (`importancia_variables`):

1. `recencia_dias` (`0.7542`) — señal dominante de enfriamiento.
2. `ticket_promedio` (`0.0693`) — sensibilidad al valor por compra.
3. `pct_receta` (`0.0540`) — recurrencia asociada a tratamientos recetados.
4. `unidades_totales` (`0.0466`) y `monto_total` (`0.0357`) — volumen acumulado.
5. `frecuencia` (`0.0261`) — habito de reposicion.

`afiliado_lealtad` aporta `0.0` en la division del arbol, por lo que afiliar sin activar reposicion o valor de canasta no basta para retener.

### Decisiones operativas de retencion

- **Cohorte de intervencion inmediata (probabilidad `>= 0.25` en activos):** priorizar los `17` clientes marcados en el holdout activo (`9 TP`, `8 FP`), aceptando `4 FN` en este corte frente a saturar campañas con `umbral = 0.05` (`26 FP`).
- **Disparador por recencia y receta:** activar recordatorio de reposicion antes de cruzar el umbral de `recencia_dias` en clientes con `pct_receta` alto; validar en `servidores/citas` o `servidores/medicina` si corresponde seguimiento clínico sin exponer datos sensibles.
- **Defensa de ticket y volumen:** combinar cupones escalonados o reposicion programada en clientes con `ticket_promedio` o `unidades_totales` en caida, en lugar de descuentos planos.
- **Limites del artefacto actual:** `reglas/metrics.json` reporta `supera_linea_base: false` (`acierto_reglas = 0.6589` vs `acierto_mas_vendidos = 0.7450`, aunque con relleno sube a `0.8013`), por lo que las reglas deben usarse como apoyo de acomodo/combo y no como único motor de recomendación.

## 2. Tres combos o acomodos propuestos

| # | Regla base (`reglas.json`) | Soporte | Confianza | Lift | Tipo de accion | Acomodo / combo en sucursal y campaña |
| --- | --- | ---: | ---: | ---: | --- | --- |
| 1 | `{18} -> {9}` (reciproca `{9} -> {18}`, lift `0.32`) | `0.03` | `0.76` | `8.04` | **Acomodo cruzado + combo dirigido** | Exhibir producto `9` en cabecera o anaquel contiguo a `18` y ofrecer bundle de reposición a clientes en riesgo (`prob >= 0.25`) que ya compraron `18`. |
| 2 | `{17} -> {8}` (reciproca `{8} -> {17}`, lift `0.24`) | `0.03` | `0.76` | `6.88` | **Acomodo de pasillo complementario** | Colocar `8` junto a `17` en mostrador/autoservicio con etiqueta de complemento frecuente; verificar restricción de receta antes de promocionar. |
| 3 | `{7} -> {5}` y `{6} -> {5}` | `0.13` / `0.09` | `0.95` / `0.91` | `4.26` / `4.09` | **Combo ancla de alto volumen** | Armar combo base `5 + 7` (y variante `5 + 6`) como relleno de canasta y gancho de reactivación para clientes con `recencia_dias` creciente. |

## 3. Verificacion y siguiente paso

- Verificar en `servidores/marketing` (Issue 64) que los IDs de producto `5`, `6`, `7`, `8`, `9`, `17` y `18` se resuelvan con catalogo vigente y que el rol `cliente` no reciba precios de costo ni reglas restringidas.
- Medir en la siguiente corrida de corte temporal si la cohorte intervenida reduce `tasa_positivos` en `recencia_dias <= 90` sin degradar `precision` (`0.5294` de referencia).

---

## Cierre modelos regenerados y paridad ONNX (horizonte 60d, 13 variables)

- **Clasificador seleccionado:** `gradient_boosting` (sin calibración externa; criterio de umbral `costo`, `umbral = 0.28`).
- **Variables (13):** `recencia_dias`, `frecuencia`, `monto_total`, `ticket_promedio`, `unidades_totales`, `categorias_distintas`, `pct_receta`, `antiguedad_dias`, `afiliado_lealtad`, `tendencia_compras_90d`, `pct_uso_promocion`, `sucursal_habitual_id`, `segmento_kmeans` (`K = 3`, silueta `0.3186`).
- **Holdout completo (`n = 120`, corte `2026-10-01`):** `F1 = 0.9250`, `ROC-AUC = 0.9538`, `PR-AUC = 0.9526`, `Brier = 0.0504`, `ECE = 0.0370` (`TP = 37, FP = 1, FN = 5, TN = 77`).
- **Holdout activos (`n = 83`, `6` positivos):** `TP = 1, FP = 0, FN = 5, TN = 77`, `Brier = 0.0574`, `ECE = 0.0256`, ahorro `Q55.00` (cliente ejemplo `#90`, `58` días sin compra en `Zona 1`).
- **Artefacto ONNX:** `modelo.onnx` (`26,497` bytes, `sha256: 6b696ba0f5a217c9d93af23a32e95113d0be25068c6e747dff44254eea5b958c`, `zipmap = false`, paridad `max_abs_diff = 8e-08`, `0` diferencias en `120` filas).
- **Integración MCP Marketing:** `clienteBd.ts` y `abandono.ts` alineados a las 13 variables + asignación K-means desde `metrics.json`; `onnxruntime-node` instalado; `npm run build` y `vitest run` en verde (`58/58`).