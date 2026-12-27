# Corrida de la Fase 2

Un solo comando corre toda la Fase 2: compara los modelos de pronóstico, entrena y exporta el clasificador de abandono, mina las reglas de asociación y ejecuta el reporte de BI.

    pip install -r corrida/requirements.txt
    python -m ipykernel install --user --name python3     # una vez, para que papermill encuentre el kernel

    export ROBOTIN_GERENTE_PASSWORD=...                   # la clave solo viaja por el entorno
    python -m corrida                                     # desde fase2/

En PowerShell: `$env:ROBOTIN_GERENTE_PASSWORD = "..."` y `python -m corrida`.

## Qué cambia entre una corrida y otra

Solo la conexión y las fechas de corte. Los parámetros se toman, de menor a mayor prioridad, del archivo JSON (`--config`), de las variables de entorno `PIPELINE_*` y de los argumentos.

| Parámetro | Argumento | Variable de entorno | Defecto |
|---|---|---|---|
| Servidor | `--host` | `FARMACIA_DB_HOST` | `localhost` |
| Puerto | `--puerto` | `FARMACIA_DB_PUERTO` | `5432` |
| Base | `--base` | `FARMACIA_DB_NOMBRE` | `farmacia` |
| Usuario | `--usuario` | `FARMACIA_DB_USUARIO` | `robotin_gerente` |
| Clave | no tiene argumento ni archivo | `ROBOTIN_GERENTE_PASSWORD` (o dentro de `FARMACIA_DB_URL`) | obligatoria |
| Último día de ventas que se usa | `--fecha-corte` | `PIPELINE_FECHA_CORTE` (o `FECHA_CORTE`) | todas las ventas |
| Inicio del holdout del clasificador | `--corte-test` | `PIPELINE_CORTE_TEST` | última ventana completa |
| Regresión de pronóstico | `--regresion` `auto, ridge, bosque, boosting, poisson` | `PIPELINE_REGRESION` (o `MODELO`) | `auto` (la de menor MAE) |
| Clasificador de abandono | `--clasificador` `auto, regresion_logistica, bosque_aleatorio, gradient_boosting` | `PIPELINE_CLASIFICADOR` | `gradient_boosting` |
| Umbral de probabilidad | `--umbral 0.4` o `auto` | `PIPELINE_UMBRAL` | `auto` |
| Criterio del umbral automático | `--criterio-umbral f1, f2, youden` | `PIPELINE_CRITERIO_UMBRAL` | `f1` |
| Horizonte, paso e historia mínima (días) | `--horizonte-dias`, `--paso-dias`, `--min-historia-dias` | `PIPELINE_HORIZONTE_DIAS`, … | 90, 30, 90 |
| Semilla | `--semilla` | `PIPELINE_SEMILLA` | 42 |
| Pasar por la limpieza | `--limpiar si/no` | `PIPELINE_LIMPIAR` | `si` |
| Pasos | `--pasos pronostico,abandono,reglas,reporte` | `PIPELINE_PASOS` | todos |
| Carpetas de salida | `--salida-modelos`, `--salida-reportes` | `PIPELINE_SALIDA_MODELOS`, `PIPELINE_SALIDA_REPORTES` | `models/` y `fase2/reportes/` |

`corrida.ejemplo.json` tiene todos los parámetros con sus valores por defecto. La fecha de corte recorta las ventas (y el detalle y el inventario que dependen de ellas) en los cuatro pasos; así otra base o otro corte se analiza sin tocar código.

Ejemplos:

    python -m corrida --host 100.114.0.38 --fecha-corte 2026-09-30
    python -m corrida --config mi_corrida.json --regresion ridge --clasificador bosque_aleatorio --umbral 0.4
    python -m corrida --pasos abandono --criterio-umbral f2

## Qué produce

Carpeta `models/` (en `Proyecto_2/`, o la de `--salida-modelos`):

- `pronostico/comparacion_regresion.csv` y `metrics.json`: MAE, RMSE y mejora frente a la mejor línea base de las dos líneas base y de los cuatro modelos de regresión, por ventana y promediado. Indica el modelo elegido y si alcanza la meta de 15 %.
- `pronostico/pronostico_4_semanas.csv`: el pronóstico del modelo elegido.
- `abandono/comparacion_clasificadores.csv`: línea base, regresión logística, bosque aleatorio y gradient boosting en el holdout, con el umbral de la corrida (0.5 si es automático).
- `abandono/modelo.onnx` y `abandono/metrics.json`: el clasificador elegido, su umbral y la paridad con ONNX. Con `--umbral` indicado, `umbral` es ese valor, `criterio_umbral` queda en `manual`, `umbral_ajustado` conserva el que habría calculado el criterio y `holdout_umbral_manual` trae las métricas del holdout con él.
- `reglas/reglas.json` y `metrics.json`: reglas de asociación y su evaluación.
- `corrida.json`: parámetros usados (sin la clave), estado y duración de cada paso, y archivos generados.

Reporte (en `fase2/reportes/`, o la de `--salida-reportes`): `reporte_bi.ipynb` ejecutado con papermill y `reporte_bi.html`. La regresión elegida en el primer paso es la que usa el notebook, así que las cifras del reporte y las de `models/pronostico` coinciden. La conexión no se pasa como parámetro del notebook: el kernel la hereda del entorno, por lo que la clave no queda escrita en ningún archivo.

Si un paso falla, la corrida se detiene, deja el error en `corrida.json` y termina con código 1. Un parámetro inválido termina con código 2 sin tocar la base.

## Pruebas

    python -m pytest corrida

Las pruebas usan tablas sintéticas. La prueba de la corrida completa solo corre si hay una base `farmacia` accesible con `ROBOTIN_GERENTE_PASSWORD`; si no, se salta.
