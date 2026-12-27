"""Exportacion a ONNX, verificacion de paridad y generacion de metrics.json."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .calibracion import CRITERIOS_UMBRAL, METODOS_CALIBRACION, calibrar_y_ajustar_umbral
from .entrenamiento import MODELOS_CANDIDATOS, construir_modelos, evaluar_clasificadores
from .variables import VARIABLES

OPSET_DEFECTO = 17
OPSET_ML_DEFECTO = 3


def _prob_clase_positiva(modelo: Any, x: np.ndarray) -> np.ndarray:
    probs = modelo.predict_proba(x)
    clases = list(modelo.classes_)
    if 1 in clases:
        return np.asarray(probs[:, clases.index(1)], dtype=float)
    return np.zeros(len(x), dtype=float)


def calcular_importancia_variables(modelo: Any) -> list[dict[str, Any]]:
    """Extrae importancias o coeficientes ordenados para interpretacion del modelo."""
    estimador = modelo
    if hasattr(modelo, "steps") and modelo.steps:
        estimador = modelo.steps[-1][1]

    if hasattr(estimador, "feature_importances_"):
        valores = np.asarray(estimador.feature_importances_, dtype=float)
        items = [
            {"variable": var, "importancia": round(float(val), 4)}
            for var, val in zip(VARIABLES, valores, strict=True)
        ]
        items.sort(key=lambda d: d["importancia"], reverse=True)
        return items

    if hasattr(estimador, "coef_"):
        coefs = np.asarray(estimador.coef_[0], dtype=float)
        items = [
            {
                "variable": var,
                "coef": round(float(val), 4),
                "importancia": round(float(abs(val)), 4),
            }
            for var, val in zip(VARIABLES, coefs, strict=True)
        ]
        items.sort(key=lambda d: d["importancia"], reverse=True)
        return items

    return []


def extraer_probabilidades_onnx(sesion: Any, x: np.ndarray) -> np.ndarray:
    """Ejecuta sesion ONNX y devuelve el vector de probabilidad de clase 1."""
    x_f32 = np.asarray(x, dtype=np.float32)
    if x_f32.ndim != 2:
        raise ValueError(f"Se esperaba una matriz 2D float32, se recibio shape={x_f32.shape}.")

    input_name = sesion.get_inputs()[0].name
    output_names = [o.name for o in sesion.get_outputs()]
    outputs = sesion.run(None, {input_name: x_f32})

    idx_prob = next(
        (i for i, nombre in enumerate(output_names) if "prob" in nombre.lower()),
        1 if len(outputs) >= 2 else 0,
    )
    arr = np.asarray(outputs[idx_prob], dtype=float)
    if arr.ndim != 2 or arr.shape[1] != 2:
        raise ValueError(
            f"La salida de probabilidades ONNX debe ser tensor denso [N, 2] (zipmap=False), "
            f"se recibio shape={arr.shape}."
        )
    return arr[:, 1]


def convertir_a_onnx(
    modelo: Any,
    n_variables: int = len(VARIABLES),
    opset: int = OPSET_DEFECTO,
    opset_ml: int = OPSET_ML_DEFECTO,
) -> Any:
    """Convierte un clasificador scikit-learn a ONNX con zipmap=False."""
    import onnx
    from skl2onnx import convert_sklearn
    from skl2onnx.common.data_types import FloatTensorType

    initial_type = [("float_input", FloatTensorType([None, int(n_variables)]))]
    opciones = {id(modelo): {"zipmap": False}}
    modelo_onnx = convert_sklearn(
        modelo,
        initial_types=initial_type,
        options=opciones,
        target_opset={"": int(opset), "ai.onnx.ml": int(opset_ml)},
    )
    onnx.checker.check_model(modelo_onnx)
    return modelo_onnx


def verificar_paridad_onnx(
    modelo: Any,
    ruta_onnx: str | Path,
    x_eval: np.ndarray,
    umbral: float,
    tolerancia: float = 1e-4,
) -> dict[str, Any]:
    """Compara inferencia sklearn vs onnxruntime en lote y verifica rango [0, 1]."""
    import onnxruntime as ort

    x_f32 = np.asarray(x_eval, dtype=np.float32)
    sesion = ort.InferenceSession(str(ruta_onnx), providers=["CPUExecutionProvider"])
    input_name = sesion.get_inputs()[0].name
    output_names = [o.name for o in sesion.get_outputs()]

    p_sklearn = _prob_clase_positiva(modelo, x_f32)
    p_onnx = extraer_probabilidades_onnx(sesion, x_f32)

    if not np.isfinite(p_onnx).all() or (p_onnx < 0.0).any() or (p_onnx > 1.0).any():
        raise RuntimeError("ONNX produjo probabilidades fuera del rango valido [0, 1].")

    # Verifica inferencia de una sola fila como lo hace servidores/marketing/src/abandono.ts.
    p_fila = extraer_probabilidades_onnx(sesion, x_f32[:1])
    if abs(float(p_fila[0]) - float(p_onnx[0])) > tolerancia:
        raise RuntimeError("La inferencia fila a fila no coincide con la inferencia en lote.")

    diff = np.abs(p_sklearn - p_onnx)
    max_abs_diff = float(diff.max())
    mean_abs_diff = float(diff.mean())
    pred_sk = (p_sklearn >= umbral).astype(int)
    pred_ox = (p_onnx >= umbral).astype(int)
    distintas = int((pred_sk != pred_ox).sum())

    if max_abs_diff > tolerancia:
        raise RuntimeError(
            f"Diferencia maxima sklearn vs ONNX ({max_abs_diff:.6e}) excede tolerancia ({tolerancia:.6e})."
        )
    if distintas > 0:
        raise RuntimeError(
            f"Se encontraron {distintas} predicciones binarias distintas entre sklearn y ONNX."
        )

    return {
        "input_name": input_name,
        "output_names": output_names,
        "n_verificados": int(len(x_f32)),
        "tolerancia": float(tolerancia),
        "max_abs_diff": round(max_abs_diff, 8),
        "mean_abs_diff": round(mean_abs_diff, 8),
        "predicciones_distintas": distintas,
        "prob_min_onnx": round(float(p_onnx.min()), 6),
        "prob_max_onnx": round(float(p_onnx.max()), 6),
    }


def exportar_modelo_onnx(
    df_train: pd.DataFrame,
    df_test: pd.DataFrame,
    salida_dir: str | Path,
    meta_particion: dict[str, Any] | None = None,
    nombre_modelo: str = "gradient_boosting",
    metodo_calibracion: str = "sin_calibrar",
    criterio_umbral: str = "f1",
    horizonte_dias: int = 90,
    semilla: int = 42,
    n_bins: int = 10,
    opset: int = OPSET_DEFECTO,
    opset_ml: int = OPSET_ML_DEFECTO,
    tolerancia: float = 1e-4,
) -> dict[str, Any]:
    """Entrena, valida, exporta modelo.onnx + metrics.json y comprueba paridad ONNX."""
    if nombre_modelo != "auto" and nombre_modelo not in MODELOS_CANDIDATOS:
        raise ValueError(f"Modelo invalido: {nombre_modelo!r}. Use 'auto' o uno de {MODELOS_CANDIDATOS}.")
    if metodo_calibracion != "auto" and metodo_calibracion not in METODOS_CALIBRACION:
        raise ValueError(
            f"Metodo de calibracion invalido: {metodo_calibracion!r}. "
            f"Use 'auto' o uno de {METODOS_CALIBRACION}."
        )
    if criterio_umbral not in CRITERIOS_UMBRAL:
        raise ValueError(f"Criterio invalido: {criterio_umbral!r}. Use uno de {CRITERIOS_UMBRAL}.")
    if metodo_calibracion not in ("auto", "sin_calibrar"):
        raise ValueError(
            "La exportacion ONNX directa solo soporta metodo_calibracion='sin_calibrar' "
            "(gradient_boosting ya quedo mejor calibrado sin wrapper)."
        )

    reporte_cal = calibrar_y_ajustar_umbral(
        df_train,
        df_test,
        nombre_modelo=nombre_modelo,
        metodo_calibracion=metodo_calibracion,
        criterio_umbral=criterio_umbral,
        horizonte_dias=horizonte_dias,
        semilla=semilla,
        n_bins=n_bins,
    )
    if reporte_cal["metodo_calibracion_elegido"] != "sin_calibrar":
        raise ValueError(
            f"El selector eligio calibracion='{reporte_cal['metodo_calibracion_elegido']}', "
            "no exportable directamente sin wrapper. Indique --metodo-calibracion sin_calibrar "
            "o elija gradient_boosting."
        )

    modelo_elegido = reporte_cal["modelo_elegido"]
    umbral_elegido = float(reporte_cal["umbral_seleccionado"])

    comparativa = evaluar_clasificadores(
        df_train,
        df_test,
        horizonte_dias=horizonte_dias,
        semilla=semilla,
        umbral=0.5,
        incluir_cv=True,
    )

    x_train = df_train[list(VARIABLES)].to_numpy(dtype=np.float32)
    y_train = df_train["abandono"].to_numpy(dtype=int)
    x_test = df_test[list(VARIABLES)].to_numpy(dtype=np.float32)

    modelo_final = construir_modelos(semilla=semilla)[modelo_elegido]
    modelo_final.fit(x_train, y_train)

    destino = Path(salida_dir)
    destino.mkdir(parents=True, exist_ok=True)
    ruta_modelo = destino / "modelo.onnx"
    ruta_metricas = destino / "metrics.json"

    modelo_onnx = convertir_a_onnx(
        modelo_final,
        n_variables=len(VARIABLES),
        opset=opset,
        opset_ml=opset_ml,
    )
    contenido_onnx = modelo_onnx.SerializeToString()
    ruta_modelo.write_bytes(contenido_onnx)

    paridad = verificar_paridad_onnx(
        modelo_final,
        ruta_modelo,
        x_test,
        umbral=umbral_elegido,
        tolerancia=tolerancia,
    )

    fecha_corte = (
        str(meta_particion["fecha_corte_test"])
        if meta_particion and "fecha_corte_test" in meta_particion
        else str(pd.to_datetime(df_test["fecha_corte"]).max().strftime("%Y-%m-%d"))
    )
    fecha_fin_test = (
        str(meta_particion["fin_ventana_test"])
        if meta_particion and "fin_ventana_test" in meta_particion
        else str(pd.to_datetime(df_test["fin_ventana"]).max().strftime("%Y-%m-%d"))
    )

    metricas: dict[str, Any] = {
        "generado": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "fecha_corte": fecha_corte,
        "fecha_fin_ventana_test": fecha_fin_test,
        "modelo": modelo_elegido,
        "umbral": umbral_elegido,
        "criterio_umbral": criterio_umbral,
        "horizonte_dias": int(horizonte_dias),
        "semilla": int(semilla),
        "variables": list(VARIABLES),
        "calibracion": {
            "metodo": reporte_cal["metodo_calibracion_elegido"],
            "modo_evaluacion": reporte_cal["modo_evaluacion_calibracion"],
            "parametros": reporte_cal["calibrador"],
            "oof": reporte_cal["calibracion_oof"],
            "holdout": reporte_cal["holdout_calibracion"],
        },
        "particion": meta_particion or {},
        "holdout": reporte_cal["holdout"],
        "holdout_activos": reporte_cal["holdout_activos"],
        "umbrales_oof": reporte_cal["umbrales_oof"],
        "comparacion_modelos_holdout": comparativa["holdout"],
        "cv_temporal": comparativa.get("cv_temporal", {}),
        "importancia_variables": calcular_importancia_variables(modelo_final),
        "onnx": {
            "archivo": ruta_modelo.name,
            "bytes": int(len(contenido_onnx)),
            "sha256": hashlib.sha256(contenido_onnx).hexdigest(),
            "opset": int(opset),
            "opset_ml": int(opset_ml),
            "ir_version": int(modelo_onnx.ir_version),
            "zipmap": False,
            **paridad,
        },
    }

    ruta_metricas.write_text(
        json.dumps(metricas, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return metricas
