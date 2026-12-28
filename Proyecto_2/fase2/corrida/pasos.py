"""Los cuatro pasos de la corrida. Cada uno devuelve un resumen y deja sus archivos en la salida."""
import json
import os
from pathlib import Path

import pandas as pd

from abandono import datos as abandono_datos
from abandono.entrenamiento import evaluar_clasificadores, particion_temporal
from abandono.exportacion import exportar_modelo_onnx
from pipeline import datos as pipeline_datos
from pipeline.pronostico import BASES, comparar, pronosticar, resumen
from pipeline.variables import construir
from reglas import datos as reglas_datos
from reglas.__main__ import ejecutar as ejecutar_reglas, leer_argumentos as argumentos_reglas

META_MEJORA_PCT = 15.0
NOTEBOOK_REPORTE = "reporte_bi.ipynb"


def escribir_json(ruta: Path, contenido: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(contenido, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def aplicar_conexion(parametros, clave: str) -> None:
    """Deja la conexión en el entorno del proceso: la leen los módulos y el kernel del reporte."""
    os.environ.pop("FARMACIA_DB_URL", None)
    os.environ.update(parametros.conexion.entorno())
    os.environ["ROBOTIN_GERENTE_PASSWORD"] = clave


def recortar(tablas: dict[str, pd.DataFrame], fecha_corte: str | None, ventas="venta") -> dict[str, pd.DataFrame]:
    """Quita lo posterior a la fecha de corte; las tablas de detalle siguen a su venta."""
    if not fecha_corte:
        return tablas
    limite = pd.Timestamp(fecha_corte) + pd.Timedelta(days=1)
    salida = dict(tablas)
    fechas = pd.to_datetime(salida[ventas]["fecha"], errors="coerce", format="mixed")
    if getattr(fechas.dt, "tz", None) is not None:
        fechas = fechas.dt.tz_localize(None)
    vigentes = salida[ventas][fechas < limite]
    salida[ventas] = vigentes
    for detalle in ("detalle_venta", "detalle"):
        if detalle in salida:
            salida[detalle] = salida[detalle][salida[detalle]["venta_id"].isin(vigentes["venta_id"])]
    if "inventario" in salida:
        inv = pd.to_datetime(salida["inventario"]["fecha"], errors="coerce", format="mixed")
        salida["inventario"] = salida["inventario"][inv < limite]
    return salida


def paso_pronostico(parametros, tablas: dict[str, pd.DataFrame] | None = None) -> dict:
    """Compara líneas base y los cuatro modelos de regresión, y pronostica con el elegido."""
    t = tablas if tablas is not None else pipeline_datos.cargar_tablas()
    if parametros.limpiar:
        from limpieza import CONFIG_FARMACIA, limpiar_base
        limpias, _ = limpiar_base({k: v for k, v in t.items() if k in CONFIG_FARMACIA.tablas},
                                  CONFIG_FARMACIA, "PostgreSQL")
        t = {**t, **limpias}
    ventas = pipeline_datos.armar_ventas(t)
    if parametros.fecha_corte:
        ventas = ventas[ventas.fecha < pd.Timestamp(parametros.fecha_corte) + pd.Timedelta(days=1)]
    X = construir(ventas, t)

    detalle = comparar(X)
    tabla = resumen(detalle)
    elegido = parametros.regresion if parametros.regresion != "auto" else tabla.drop(index=list(BASES)).index[0]
    mejora = float(tabla.loc[elegido, "mejora_MAE_pct"])
    futuro = pronosticar(X, elegido)

    carpeta = Path(parametros.salida_modelos) / "pronostico"
    carpeta.mkdir(parents=True, exist_ok=True)
    tabla.round(4).rename_axis("modelo").to_csv(carpeta / "comparacion_regresion.csv")
    futuro.assign(pronostico=futuro.pronostico.round(3)).to_csv(carpeta / "pronostico_4_semanas.csv", index=False)
    resultado = {
        "modelo": elegido,
        "elegido_por": "parametro" if parametros.regresion != "auto" else "menor_MAE",
        "fecha_corte": parametros.fecha_corte or str(ventas.fecha.max().date()),
        "limpieza": parametros.limpiar,
        "meta_mejora_pct": META_MEJORA_PCT,
        "mejora_MAE_pct": round(mejora, 2),
        "cumple_meta": bool(mejora >= META_MEJORA_PCT),
        "comparacion": {m: {k: round(float(v), 4) for k, v in fila.items()} for m, fila in tabla.iterrows()},
        "por_ventana": [{**{k: (str(v.date()) if hasattr(v, "date") else v) for k, v in f.items()
                            if k in ("prueba_desde", "prueba_hasta", "modelo")},
                         "MAE": round(float(f["MAE"]), 4), "RMSE": round(float(f["RMSE"]), 4)}
                        for f in detalle.to_dict("records")],
    }
    escribir_json(carpeta / "metrics.json", resultado)
    return {k: resultado[k] for k in ("modelo", "elegido_por", "fecha_corte", "mejora_MAE_pct", "cumple_meta")} | {
        "archivos": ["pronostico/comparacion_regresion.csv", "pronostico/pronostico_4_semanas.csv",
                     "pronostico/metrics.json"]}


def paso_abandono(parametros, tablas: dict[str, pd.DataFrame] | None = None) -> dict:
    """Compara los clasificadores en el holdout y exporta el elegido a ONNX con su umbral."""
    if tablas is None:
        with abandono_datos.conectar() as conexion:
            tablas = abandono_datos.cargar(conexion)
    tablas = recortar(tablas, parametros.fecha_corte)
    df_train, df_test, meta = particion_temporal(
        tablas, fecha_corte_test=parametros.corte_test, horizonte_dias=parametros.horizonte_dias,
        paso_dias=parametros.paso_dias, min_historia_dias=parametros.min_historia_dias)

    umbral_comparacion = parametros.umbral if parametros.umbral is not None else 0.5
    comparacion = evaluar_clasificadores(df_train, df_test, horizonte_dias=parametros.horizonte_dias,
                                         semilla=parametros.semilla, umbral=umbral_comparacion, incluir_cv=True)
    carpeta = Path(parametros.salida_modelos) / "abandono"
    carpeta.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(comparacion["holdout"]).T.rename_axis("modelo").round(4).to_csv(
        carpeta / "comparacion_clasificadores.csv")

    metricas = exportar_modelo_onnx(
        df_train, df_test, salida_dir=carpeta, meta_particion=meta, nombre_modelo=parametros.clasificador,
        metodo_calibracion="sin_calibrar", criterio_umbral=parametros.criterio_umbral,
        horizonte_dias=parametros.horizonte_dias, semilla=parametros.semilla)

    if parametros.umbral is not None:
        # El umbral indicado manda: se guarda con su resultado en el holdout; el ajustado queda de referencia.
        metricas["umbral_ajustado"] = metricas["umbral"]
        metricas["umbral"] = float(parametros.umbral)
        metricas["criterio_umbral"] = "manual"
        metricas["holdout_umbral_manual"] = comparacion["holdout"][metricas["modelo"]]
        escribir_json(carpeta / "metrics.json", metricas)
    return {"modelo": metricas["modelo"], "umbral": metricas["umbral"], "criterio_umbral": metricas["criterio_umbral"],
            "fecha_corte": metricas["fecha_corte"], "mejor_por_holdout": comparacion["mejor_modelo"],
            "archivos": ["abandono/modelo.onnx", "abandono/metrics.json", "abandono/comparacion_clasificadores.csv"]}


def paso_reglas(parametros, tablas: dict[str, pd.DataFrame] | None = None) -> dict:
    """Mina las reglas de asociación con los parámetros por defecto del módulo y las exporta."""
    if tablas is None:
        with reglas_datos.conectar() as conexion:
            tablas = reglas_datos.cargar(conexion)
    tablas = recortar(tablas, parametros.fecha_corte, ventas="ventas")
    carpeta = Path(parametros.salida_modelos) / "reglas"
    args = argumentos_reglas(["--salida", str(carpeta)])
    ejecutar_reglas(tablas, args)
    contenido = json.loads((carpeta / "metrics.json").read_text(encoding="utf-8"))
    return {"reglas": contenido["reglas"], "fecha_corte": contenido["fecha_corte"],
            "archivos": ["reglas/reglas.json", "reglas/metrics.json"]}


def paso_reporte(parametros, modelo_regresion: str | None = None) -> dict:
    """Ejecuta el notebook de BI con papermill y lo guarda ejecutado y en HTML."""
    import nbformat
    import papermill
    from nbconvert import HTMLExporter

    origen = Path(__file__).resolve().parents[1] / "reportes" / NOTEBOOK_REPORTE
    carpeta = Path(parametros.salida_reportes)
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / NOTEBOOK_REPORTE
    modelo = modelo_regresion or (parametros.regresion if parametros.regresion != "auto" else "")
    # La conexión no se pasa como parámetro (quedaría escrita en el notebook): el kernel hereda el entorno.
    # Algunas versiones de papermill no leen la línea MODELO de la celda de parámetros (lleva un comentario
    # con "or None"); el notebook también toma estos valores del entorno, así que van por las dos vías.
    os.environ["MODELO"] = modelo
    os.environ["FECHA_CORTE"] = parametros.fecha_corte or ""
    papermill.execute_notebook(
        str(origen), str(destino), cwd=str(origen.parent), kernel_name="python3", progress_bar=False, log_output=False,
        parameters={"LIMPIAR": parametros.limpiar, "FECHA_CORTE": parametros.fecha_corte or "", "MODELO": modelo})
    cuaderno = nbformat.read(str(destino), as_version=4)
    cuerpo, _ = HTMLExporter().from_notebook_node(cuaderno)
    ruta_html = destino.with_suffix(".html")
    ruta_html.write_text(cuerpo, encoding="utf-8")
    return {"notebook": str(destino), "html": str(ruta_html), "modelo": modelo or "auto",
            "archivos": [str(destino), str(ruta_html)]}
