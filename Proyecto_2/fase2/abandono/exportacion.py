"""Exportacion a ONNX, paridad, explicabilidad sin jerga y generacion de metrics.json."""

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance

from .calibracion import (
    COSTO_CAMPANA_DEFECTO,
    CRITERIOS_UMBRAL,
    MARGEN_60D_DEFECTO,
    METODOS_CALIBRACION,
    TASA_RESCATE_DEFECTO,
    calibrar_y_ajustar_umbral,
)
from .entrenamiento import (
    MODELOS_CANDIDATOS,
    construir_modelos,
    evaluar_clasificadores,
    preparar_matrices_con_segmento,
)
from .segmentacion import VARIABLES_MODELO
from .variables import VARIABLES

OPSET_DEFECTO = 17
OPSET_ML_DEFECTO = 3


def _prob_clase_positiva(modelo: Any, x: np.ndarray) -> np.ndarray:
    probs = modelo.predict_proba(x)
    clases = list(modelo.classes_)
    if 1 in clases:
        return np.asarray(probs[:, clases.index(1)], dtype=float)
    return np.zeros(len(x), dtype=float)


def _resolver_nombres_variables(n_features: int, nombres: tuple[str, ...] | None = None) -> tuple[str, ...]:
    if nombres is not None and len(nombres) == n_features:
        return tuple(nombres)
    if n_features == len(VARIABLES_MODELO):
        return VARIABLES_MODELO
    if n_features == len(VARIABLES):
        return VARIABLES
    return tuple(f"var_{i}" for i in range(n_features))


def calcular_importancia_variables(
    modelo: Any,
    nombres_variables: tuple[str, ...] | None = None,
) -> list[dict[str, Any]]:
    """Extrae importancias nativas o coeficientes ordenados."""
    estimador = modelo
    if hasattr(modelo, "steps") and modelo.steps:
        estimador = modelo.steps[-1][1]

    if hasattr(estimador, "feature_importances_"):
        valores = np.asarray(estimador.feature_importances_, dtype=float)
        cols = _resolver_nombres_variables(len(valores), nombres_variables)
        items = [
            {"variable": var, "importancia": round(float(val), 4)}
            for var, val in zip(cols, valores, strict=True)
        ]
        items.sort(key=lambda d: d["importancia"], reverse=True)
        return items

    if hasattr(estimador, "coef_"):
        coefs = np.asarray(estimador.coef_[0], dtype=float)
        cols = _resolver_nombres_variables(len(coefs), nombres_variables)
        items = [
            {
                "variable": var,
                "coef": round(float(val), 4),
                "importancia": round(float(abs(val)), 4),
            }
            for var, val in zip(cols, coefs, strict=True)
        ]
        items.sort(key=lambda d: d["importancia"], reverse=True)
        return items

    return []


def calcular_importancia_permutacion(
    modelo: Any,
    x_eval: np.ndarray,
    y_eval: np.ndarray,
    nombres_variables: tuple[str, ...] = VARIABLES_MODELO,
    semilla: int = 42,
    n_repeats: int = 20,
) -> list[dict[str, Any]]:
    """Importancia diagnostica por permutacion sobre holdout (no se usa para seleccionar modelo)."""
    if len(x_eval) == 0:
        return []
    scoring = "average_precision" if len(np.unique(y_eval)) == 2 else "accuracy"
    res = permutation_importance(
        modelo,
        np.asarray(x_eval, dtype=np.float32),
        np.asarray(y_eval, dtype=int),
        scoring=scoring,
        n_repeats=n_repeats,
        random_state=semilla,
    )
    items = [
        {
            "variable": var,
            "metrica": scoring,
            "caida_media": round(float(mean), 4),
            "caida_std": round(float(std), 4),
        }
        for var, mean, std in zip(
            nombres_variables, res.importances_mean, res.importances_std, strict=True
        )
    ]
    items.sort(key=lambda d: d["caida_media"], reverse=True)
    return items


def _razones_en_lenguaje_llano(
    fila: pd.Series,
    medianas_retenidos: dict[str, float],
) -> list[str]:
    razones: list[str] = []
    rec = float(fila["recencia_dias"])
    rec_ref = medianas_retenidos["recencia_dias"]
    if rec > max(rec_ref * 1.4, rec_ref + 7):
        razones.append(
            f"Lleva {int(round(rec))} dias sin comprar (la mitad de los clientes que siguen viniendo "
            f"vuelven en {int(round(rec_ref))} dias o menos)."
        )

    tend = float(fila["tendencia_compras_90d"])
    if tend < -0.2:
        razones.append(
            "Bajo su ritmo de visitas en los ultimos 3 meses comparado con el trimestre anterior."
        )

    freq = float(fila["frecuencia"])
    freq_ref = medianas_retenidos["frecuencia"]
    if freq < freq_ref * 0.65:
        razones.append(
            f"Ha comprado menos veces ({int(round(freq))}) que el cliente habitual que regresa "
            f"(tipicamente {int(round(freq_ref))} compras)."
        )

    ticket = float(fila["ticket_promedio"])
    ticket_ref = medianas_retenidos["ticket_promedio"]
    if ticket < ticket_ref * 0.8:
        razones.append(
            f"Su gasto por visita (Q{ticket:.2f}) es menor que el tipico de clientes activos "
            f"(Q{ticket_ref:.2f})."
        )

    if float(fila["pct_receta"]) >= 0.4:
        razones.append(
            f"Una parte importante de su compra ({int(round(float(fila['pct_receta']) * 100))}%) "
            "depende de medicamentos con receta; podria estar espaciando la reposicion."
        )

    if not razones:
        razones.append(
            "Presenta una combinacion de mayor tiempo sin visitar y menor actividad reciente "
            "que la observada en clientes que si regresan."
        )
    return razones[:3]


def _propuesta_campana(etiqueta_seg: str, pct_receta_prom: float) -> str:
    txt = etiqueta_seg.lower()
    if "alto valor" in txt:
        return "Contacto directo con cupon personalizado de reactivacion (10-15%) y combo de productos habituales."
    if "receta" in txt or pct_receta_prom >= 0.4:
        return "Recordatorio oportuno de reposicion de tratamiento y beneficio por recompra programada (sujeto a receta)."
    if "enfriamiento" in txt or "inactivo" in txt:
        return "Campana de retorno de bajo costo (WhatsApp/correo) con combo ancla de alto margen para recuperar la visita."
    return "Incentivo de relleno de canasta (combo complementario) y seguimiento de lealtad antes de llegar a 45 dias sin compra."


def construir_explicacion_y_riesgo(
    df_train: pd.DataFrame,
    df_test: pd.DataFrame,
    probs_test: np.ndarray,
    umbral: float,
    horizonte_dias: int,
    seg_params: dict[str, Any],
    costo_campana: float,
    margen_60d: float,
    tasa_rescate: float,
    nombres_sucursales: dict[int, str] | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any], list[dict[str, Any]]]:
    retenidos = df_train.loc[df_train["abandono"] == 0]
    ref_base = retenidos if not retenidos.empty else df_train
    medianas = {
        col: float(ref_base[col].median())
        for col in ("recencia_dias", "frecuencia", "ticket_promedio", "tendencia_compras_90d")
    }

    mapa_suc = nombres_sucursales or {}
    etiquetas_seg = seg_params.get("etiquetas", {})

    ev = df_test.copy()
    ev["prob_abandono"] = probs_test
    activos = ev.loc[ev["recencia_dias"] <= horizonte_dias]
    base_elegir = activos if not activos.empty else ev
    cohorte = "holdout_activos" if not activos.empty else "holdout_completo"

    ejemplo: dict[str, Any] | None = None
    if not base_elegir.empty:
        fila = base_elegir.sort_values("prob_abandono", ascending=False).iloc[0]
        suc_id = int(fila["sucursal_habitual_id"])
        seg_id = int(fila["segmento_kmeans"])
        razones = _razones_en_lenguaje_llano(fila, medianas)
        ejemplo = {
            "cohorte": cohorte,
            "cliente_id": int(fila["cliente_id"]),
            "probabilidad_abandono_pct": round(float(fila["prob_abandono"]) * 100, 1),
            "sucursal_habitual": mapa_suc.get(suc_id, f"Sucursal {suc_id}"),
            "segmento_id": seg_id,
            "segmento_etiqueta": etiquetas_seg.get(str(seg_id), f"Segmento {seg_id}"),
            "resumen_sin_jerga": (
                f"El cliente #{int(fila['cliente_id'])} muestra un riesgo estimado de "
                f"{float(fila['prob_abandono']) * 100:.0f}% de no volver en los proximos {horizonte_dias} dias. "
                + " ".join(razones)
            ),
            "motivos": razones,
        }

    en_riesgo = base_elegir.loc[base_elegir["prob_abandono"] >= umbral].sort_values(
        "prob_abandono", ascending=False
    )

    grupos: list[dict[str, Any]] = []
    filas_csv: list[dict[str, Any]] = []
    for seg_id, grp in en_riesgo.groupby("segmento_kmeans"):
        seg_int = int(seg_id)
        etiqueta = etiquetas_seg.get(str(seg_int), f"Segmento {seg_int}")
        n_cli = int(len(grp))
        campana = _propuesta_campana(etiqueta, float(grp["pct_receta"].mean()))
        margen_riesgo = round(n_cli * margen_60d, 2)
        costo_camp = round(n_cli * costo_campana, 2)
        ahorro_esp = round(n_cli * (tasa_rescate * margen_60d - costo_campana), 2)

        clientes_lista: list[dict[str, Any]] = []
        for _, r in grp.iterrows():
            suc_id = int(r["sucursal_habitual_id"])
            suc_nombre = mapa_suc.get(suc_id, f"Sucursal {suc_id}")
            razones = _razones_en_lenguaje_llano(r, medianas)
            item = {
                "cliente_id": int(r["cliente_id"]),
                "prob_abandono": round(float(r["prob_abandono"]), 4),
                "recencia_dias": int(r["recencia_dias"]),
                "sucursal_habitual_id": suc_id,
                "sucursal_habitual": suc_nombre,
                "motivo_principal": razones[0],
            }
            clientes_lista.append(item)
            filas_csv.append(
                {
                    "segmento_id": seg_int,
                    "segmento_etiqueta": etiqueta,
                    **item,
                    "campana_propuesta": campana,
                }
            )

        grupos.append(
            {
                "segmento_id": seg_int,
                "segmento_etiqueta": etiqueta,
                "clientes_en_riesgo": n_cli,
                "prob_promedio": round(float(grp["prob_abandono"].mean()), 4),
                "margen_en_riesgo_gtq": margen_riesgo,
                "costo_campana_gtq": costo_camp,
                "ahorro_esperado_gtq": ahorro_esp,
                "campana_propuesta": campana,
                "clientes": clientes_lista[:50],
            }
        )

    grupos.sort(key=lambda g: g["clientes_en_riesgo"], reverse=True)
    bloque_riesgo = {
        "cohorte": cohorte,
        "umbral_aplicado": float(umbral),
        "total_clientes_en_riesgo": int(len(en_riesgo)),
        "segmentos": grupos,
    }
    return ejemplo, bloque_riesgo, filas_csv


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
    n_variables: int = len(VARIABLES_MODELO),
    opset: int = OPSET_DEFECTO,
    opset_ml: int = OPSET_ML_DEFECTO,
) -> Any:
    """Convierte un clasificador scikit-learn a ONNX con zipmap=False."""
    import onnx
    from skl2onnx import convert_sklearn
    from skl2onnx.common.data_types import FloatTensorType

    initial_type = [("float_input", FloatTensorType([None, int(n_variables)]))]
    opciones = {id(modelo): {"zipmap": False}}
    if hasattr(modelo, "steps") and modelo.steps:
        opciones[id(modelo.steps[-1][1])] = {"zipmap": False}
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
    criterio_umbral: str = "costo",
    horizonte_dias: int = 60,
    semilla: int = 42,
    n_bins: int = 10,
    opset: int = OPSET_DEFECTO,
    opset_ml: int = OPSET_ML_DEFECTO,
    tolerancia: float = 1e-4,
    costo_campana: float = COSTO_CAMPANA_DEFECTO,
    margen_60d: float = MARGEN_60D_DEFECTO,
    tasa_rescate: float = TASA_RESCATE_DEFECTO,
    k_segmentos: int | None = None,
    nombres_sucursales: dict[int, str] | None = None,
    clientes_riesgo_csv: str | Path | None = None,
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
            "La exportacion ONNX directa solo soporta metodo_calibracion='sin_calibrar'."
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
        costo_campana=costo_campana,
        margen_60d=margen_60d,
        tasa_rescate=tasa_rescate,
        k_segmentos=k_segmentos,
    )
    if reporte_cal["metodo_calibracion_elegido"] != "sin_calibrar":
        raise ValueError(
            f"El selector eligio calibracion='{reporte_cal['metodo_calibracion_elegido']}', "
            "no exportable directamente sin wrapper. Indique --metodo-calibracion sin_calibrar."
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
        k_segmentos=k_segmentos,
    )

    x_train, x_test, seg = preparar_matrices_con_segmento(
        df_train, df_test, semilla=semilla, k_segmentos=k_segmentos
    )
    y_train = df_train["abandono"].to_numpy(dtype=int)
    y_test = df_test["abandono"].to_numpy(dtype=int)

    modelo_final = construir_modelos(semilla=semilla)[modelo_elegido]
    modelo_final.fit(x_train, y_train)
    probs_test = _prob_clase_positiva(modelo_final, x_test)

    destino = Path(salida_dir)
    destino.mkdir(parents=True, exist_ok=True)
    ruta_modelo = destino / "modelo.onnx"
    ruta_metricas = destino / "metrics.json"

    modelo_onnx = convertir_a_onnx(
        modelo_final,
        n_variables=len(VARIABLES_MODELO),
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

    df_train_seg = seg.agregar_columna(df_train)
    df_test_seg = seg.agregar_columna(df_test)
    ejemplo, clientes_riesgo, filas_csv = construir_explicacion_y_riesgo(
        df_train=df_train_seg,
        df_test=df_test_seg,
        probs_test=probs_test,
        umbral=umbral_elegido,
        horizonte_dias=horizonte_dias,
        seg_params=seg.parametros(),
        costo_campana=costo_campana,
        margen_60d=margen_60d,
        tasa_rescate=tasa_rescate,
        nombres_sucursales=nombres_sucursales,
    )
    if clientes_riesgo_csv and filas_csv:
        ruta_csv = Path(clientes_riesgo_csv)
        ruta_csv.parent.mkdir(parents=True, exist_ok=True)
        with ruta_csv.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(filas_csv[0].keys()))
            writer.writeheader()
            writer.writerows(filas_csv)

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

    mc_holdout = reporte_cal["holdout"]["calibrado_umbral_optimo"]["matriz_confusion"]
    mc_activos = (
        reporte_cal["holdout_activos"]["calibrado_umbral_optimo"]["matriz_confusion"]
        if reporte_cal["holdout_activos"]
        else None
    )

    metricas: dict[str, Any] = {
        "generado": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "fecha_corte": fecha_corte,
        "fecha_fin_ventana_test": fecha_fin_test,
        "clasificador": modelo_elegido,
        "modelo": modelo_elegido,
        "umbral": umbral_elegido,
        "criterio_umbral": criterio_umbral,
        "horizonte_dias": int(horizonte_dias),
        "semilla": int(semilla),
        "variables_base": list(VARIABLES),
        "variables": list(VARIABLES_MODELO),
        "segmentacion_kmeans": seg.parametros(),
        "parametros_costo": reporte_cal["parametros_costo"],
        "matriz_confusion": mc_holdout,
        "matriz_confusion_activos": mc_activos,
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
        "tabla_umbrales_costo": reporte_cal["curva_umbrales_holdout"],
        "tabla_umbrales_costo_activos": reporte_cal["curva_umbrales_activos"],
        "comparacion_modelos_holdout": comparativa["holdout"],
        "cv_temporal": comparativa.get("cv_temporal", {}),
        "importancia_variables": calcular_importancia_variables(modelo_final, VARIABLES_MODELO),
        "importancia_permutacion": calcular_importancia_permutacion(
            modelo_final, x_test, y_test, VARIABLES_MODELO, semilla=semilla
        ),
        "explicacion_cliente_ejemplo": ejemplo,
        "clientes_riesgo_por_segmento": clientes_riesgo,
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