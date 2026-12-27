"""Entrenamiento temporal, linea base y comparativa de clasificadores de abandono."""

from typing import Any

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

from .datos import normalizar_tablas
from .etiquetas import construir_dataset, construir_dataset_cortes
from .segmentacion import VARIABLES_MODELO, SegmentadorKmeans
from .variables import VARIABLES, normalizar_fecha_corte

MODELOS_CANDIDATOS: tuple[str, ...] = (
    "regresion_logistica",
    "arbol_decision",
    "bosque_aleatorio",
    "gradient_boosting",
)


def _validar_entero_positivo(valor: int, nombre: str) -> int:
    if not isinstance(valor, int) or isinstance(valor, bool) or valor < 1:
        raise ValueError(f"{nombre} debe ser un entero mayor o igual a 1.")
    return valor


def _prob_clase_positiva(modelo: Any, x: np.ndarray) -> np.ndarray:
    probs = modelo.predict_proba(x)
    clases = list(modelo.classes_)
    if 1 in clases:
        return np.asarray(probs[:, clases.index(1)], dtype=float)
    return np.zeros(len(x), dtype=float)


def construir_modelos(semilla: int = 42) -> dict[str, Any]:
    """Devuelve la linea base y los cuatro clasificadores exportables a ONNX."""
    return {
        "linea_base": DummyClassifier(strategy="most_frequent"),
        "regresion_logistica": Pipeline(
            [
                ("scaler", StandardScaler()),
                (
                    "clf",
                    LogisticRegression(
                        class_weight="balanced",
                        max_iter=1000,
                        random_state=semilla,
                    ),
                ),
            ]
        ),
        "arbol_decision": DecisionTreeClassifier(
            max_depth=4,
            min_samples_leaf=5,
            class_weight="balanced",
            random_state=semilla,
        ),
        "bosque_aleatorio": RandomForestClassifier(
            n_estimators=200,
            max_depth=5,
            min_samples_leaf=3,
            class_weight="balanced",
            random_state=semilla,
        ),
        "gradient_boosting": GradientBoostingClassifier(
            n_estimators=100,
            learning_rate=0.05,
            max_depth=2,
            random_state=semilla,
        ),
    }


def preparar_matrices_con_segmento(
    df_train: pd.DataFrame,
    df_eval: pd.DataFrame,
    semilla: int = 42,
    k_segmentos: int | None = None,
) -> tuple[np.ndarray, np.ndarray, SegmentadorKmeans]:
    """Ajusta K-means solo en df_train y agrega segmento_kmeans a ambos conjuntos."""
    seg = SegmentadorKmeans().fit(df_train, k=k_segmentos, semilla=semilla)
    tr = seg.agregar_columna(df_train)
    ev = seg.agregar_columna(df_eval)
    return (
        tr[list(VARIABLES_MODELO)].to_numpy(dtype=np.float32),
        ev[list(VARIABLES_MODELO)].to_numpy(dtype=np.float32),
        seg,
    )


def generar_cortes_entrenamiento(
    fecha_min: str | pd.Timestamp,
    fecha_corte_test: str | pd.Timestamp,
    horizonte_dias: int = 60,
    paso_dias: int = 30,
    min_historia_dias: int = 90,
) -> list[str]:
    """Genera cortes de entrenamiento cuya ventana futura termina <= fecha_corte_test."""
    horizonte = _validar_entero_positivo(horizonte_dias, "horizonte_dias")
    paso = _validar_entero_positivo(paso_dias, "paso_dias")
    if isinstance(min_historia_dias, bool) or min_historia_dias < 0:
        raise ValueError("min_historia_dias debe ser un entero mayor o igual a 0.")

    f_min = normalizar_fecha_corte(fecha_min)
    corte_test = normalizar_fecha_corte(fecha_corte_test)
    inicio = f_min + pd.Timedelta(days=min_historia_dias)
    fin = corte_test - pd.Timedelta(days=horizonte)

    if fin < inicio:
        raise ValueError(
            "No hay suficiente historia para generar cortes de entrenamiento sin fuga "
            f"(inicio={inicio.strftime('%Y-%m-%d')}, fin={fin.strftime('%Y-%m-%d')})."
        )

    cortes: list[pd.Timestamp] = []
    actual = fin
    while actual >= inicio:
        cortes.append(actual)
        actual -= pd.Timedelta(days=paso)
    cortes.sort()
    return [c.strftime("%Y-%m-%d") for c in cortes]


def particion_temporal(
    tablas: dict[str, pd.DataFrame],
    fecha_corte_test: str | pd.Timestamp | None = None,
    horizonte_dias: int = 60,
    paso_dias: int = 30,
    min_historia_dias: int = 90,
    solo_activos: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Construye df_train y df_test asegurando max(fin_ventana_train) <= corte_test."""
    horizonte = _validar_entero_positivo(horizonte_dias, "horizonte_dias")
    t = normalizar_tablas(tablas)
    venta_id = t["venta"].loc[t["venta"]["cliente_id"].notna() & t["venta"]["fecha"].notna()]
    if venta_id.empty:
        raise ValueError("No hay ventas identificadas para construir la particion temporal.")

    fecha_min = venta_id["fecha"].min()
    fecha_max = venta_id["fecha"].max()
    corte_test = (
        normalizar_fecha_corte(fecha_corte_test)
        if fecha_corte_test is not None
        else fecha_max - pd.Timedelta(days=horizonte)
    )

    cortes_train = generar_cortes_entrenamiento(
        fecha_min=fecha_min,
        fecha_corte_test=corte_test,
        horizonte_dias=horizonte,
        paso_dias=paso_dias,
        min_historia_dias=min_historia_dias,
    )

    df_train = construir_dataset_cortes(t, cortes_train, horizonte_dias=horizonte)
    df_test = construir_dataset(t, corte_test, horizonte_dias=horizonte)

    if solo_activos:
        df_train = df_train.loc[df_train["recencia_dias"] <= horizonte].reset_index(drop=True)
        df_test = df_test.loc[df_test["recencia_dias"] <= horizonte].reset_index(drop=True)

    if df_train.empty or df_test.empty:
        raise ValueError("La particion temporal produjo un conjunto vacio de entrenamiento o prueba.")
    if df_train["abandono"].nunique() < 2:
        raise ValueError("El conjunto de entrenamiento no contiene ambas clases (0 y 1).")

    max_fin_train = pd.to_datetime(df_train["fin_ventana"]).max()
    min_corte_test = pd.to_datetime(df_test["fecha_corte"]).min()
    if max_fin_train > min_corte_test:
        raise RuntimeError(
            f"Fuga temporal detectada: fin_ventana train ({max_fin_train.strftime('%Y-%m-%d')}) "
            f"> fecha_corte test ({min_corte_test.strftime('%Y-%m-%d')})."
        )

    pos_train = int(df_train["abandono"].sum())
    pos_test = int(df_test["abandono"].sum())
    inactivos_test = int((df_test["recencia_dias"] > horizonte).sum())

    meta = {
        "horizonte_dias": horizonte,
        "paso_dias": int(paso_dias),
        "min_historia_dias": int(min_historia_dias),
        "solo_activos": bool(solo_activos),
        "fecha_min_ventas": fecha_min.strftime("%Y-%m-%d"),
        "fecha_max_ventas": fecha_max.strftime("%Y-%m-%d"),
        "cortes_entrenamiento": cortes_train,
        "fecha_corte_test": corte_test.strftime("%Y-%m-%d"),
        "fin_ventana_test": (corte_test + pd.Timedelta(days=horizonte)).strftime("%Y-%m-%d"),
        "max_fin_ventana_train": max_fin_train.strftime("%Y-%m-%d"),
        "filas_train": int(len(df_train)),
        "positivos_train": pos_train,
        "tasa_train": round(pos_train / len(df_train), 4),
        "filas_test": int(len(df_test)),
        "positivos_test": pos_test,
        "tasa_test": round(pos_test / len(df_test), 4),
        "inactivos_previos_test": inactivos_test,
        "activos_test": int(len(df_test) - inactivos_test),
    }
    return df_train, df_test, meta


def calcular_metricas(
    y_real: np.ndarray | pd.Series,
    y_prob: np.ndarray | pd.Series,
    umbral: float = 0.5,
) -> dict[str, Any]:
    """Calcula metricas de clasificacion binaria, calibracion Brier y matriz de confusion."""
    if not (0.0 < umbral < 1.0):
        raise ValueError("umbral debe estar en el intervalo abierto (0, 1).")

    y_true = np.asarray(y_real, dtype=int)
    probs = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    y_pred = (probs >= umbral).astype(int)

    tn, fp, fn, tp = (int(v) for v in confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel())
    dos_clases = len(np.unique(y_true)) == 2
    n = int(len(y_true))
    pos = int(y_true.sum())

    return {
        "n": n,
        "positivos": pos,
        "tasa_positivos": round(pos / n, 4) if n > 0 else 0.0,
        "umbral": float(umbral),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, probs)), 4) if dos_clases else None,
        "pr_auc": round(float(average_precision_score(y_true, probs)), 4) if dos_clases else None,
        "brier": round(float(brier_score_loss(y_true, probs)), 4),
        "matriz_confusion": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
    }


def _clave_seleccion(metricas: dict[str, Any]) -> tuple[float, float, float, float]:
    pr_auc = metricas["pr_auc"] if metricas["pr_auc"] is not None else -1.0
    roc_auc = metricas["roc_auc"] if metricas["roc_auc"] is not None else -1.0
    return (float(pr_auc), float(roc_auc), float(metricas["f1"]), -float(metricas["brier"]))


def _validacion_cruzada_temporal(
    df_train: pd.DataFrame,
    semilla: int,
    umbral: float,
    nombres_modelos: tuple[str, ...],
    k_segmentos: int | None = None,
) -> dict[str, dict[str, Any]]:
    cortes = sorted(df_train["fecha_corte"].unique().tolist())
    acumulado: dict[str, list[dict[str, Any]]] = {n: [] for n in nombres_modelos}

    for corte_val in cortes:
        sub_train = df_train.loc[df_train["fin_ventana"] <= corte_val]
        sub_val = df_train.loc[df_train["fecha_corte"] == corte_val]
        if sub_train.empty or sub_val.empty:
            continue
        if sub_train["abandono"].nunique() < 2 or sub_val["abandono"].nunique() < 2:
            continue

        x_tr, x_va, _ = preparar_matrices_con_segmento(
            sub_train, sub_val, semilla=semilla, k_segmentos=k_segmentos
        )
        y_tr = sub_train["abandono"].to_numpy(dtype=int)
        y_va = sub_val["abandono"].to_numpy(dtype=int)

        modelos_fold = construir_modelos(semilla=semilla)
        for nombre in nombres_modelos:
            modelo = modelos_fold[nombre]
            modelo.fit(x_tr, y_tr)
            probs = _prob_clase_positiva(modelo, x_va)
            m = calcular_metricas(y_va, probs, umbral=umbral)
            m["fecha_corte_val"] = corte_val
            acumulado[nombre].append(m)

    resumen: dict[str, dict[str, Any]] = {}
    claves_media = ("accuracy", "precision", "recall", "f1", "roc_auc", "pr_auc", "brier")
    for nombre, folds in acumulado.items():
        if not folds:
            resumen[nombre] = {"folds": 0}
            continue
        info: dict[str, Any] = {"folds": len(folds)}
        for clave in claves_media:
            vals = [float(f[clave]) for f in folds if f[clave] is not None]
            info[f"{clave}_media"] = round(float(np.mean(vals)), 4) if vals else None
            info[f"{clave}_std"] = round(float(np.std(vals)), 4) if vals else None
        resumen[nombre] = info
    return resumen


def evaluar_clasificadores(
    df_train: pd.DataFrame,
    df_test: pd.DataFrame,
    horizonte_dias: int = 60,
    semilla: int = 42,
    umbral: float = 0.5,
    incluir_cv: bool = True,
    k_segmentos: int | None = None,
) -> dict[str, Any]:
    """Entrena lineas base y cuatro clasificadores y evalua holdout, activos y CV temporal."""
    x_train, x_test, seg = preparar_matrices_con_segmento(
        df_train, df_test, semilla=semilla, k_segmentos=k_segmentos
    )
    y_train = df_train["abandono"].to_numpy(dtype=int)
    y_test = df_test["abandono"].to_numpy(dtype=int)

    mask_activos = (df_test["recencia_dias"] <= horizonte_dias).to_numpy()
    hay_activos = bool(mask_activos.any())

    modelos = construir_modelos(semilla=semilla)
    resultados_holdout: dict[str, dict[str, Any]] = {}
    resultados_activos: dict[str, dict[str, Any]] = {}

    for nombre, modelo in modelos.items():
        modelo.fit(x_train, y_train)
        probs = _prob_clase_positiva(modelo, x_test)
        resultados_holdout[nombre] = calcular_metricas(y_test, probs, umbral=umbral)
        if hay_activos:
            resultados_activos[nombre] = calcular_metricas(
                y_test[mask_activos], probs[mask_activos], umbral=umbral
            )

    for clave, corte_rec in (("linea_base_recencia", horizonte_dias), ("linea_base_recencia_45d", 45)):
        probs_rec = (df_test["recencia_dias"] > corte_rec).astype(float).to_numpy()
        resultados_holdout[clave] = calcular_metricas(y_test, probs_rec, umbral=umbral)
        if hay_activos:
            resultados_activos[clave] = calcular_metricas(
                y_test[mask_activos], probs_rec[mask_activos], umbral=umbral
            )

    mejor_modelo = max(
        MODELOS_CANDIDATOS,
        key=lambda nombre: _clave_seleccion(resultados_holdout[nombre]),
    )

    salida: dict[str, Any] = {
        "variables_base": list(VARIABLES),
        "variables": list(VARIABLES_MODELO),
        "segmentacion_kmeans": seg.parametros(),
        "semilla": int(semilla),
        "umbral": float(umbral),
        "holdout": resultados_holdout,
        "holdout_activos": resultados_activos,
        "mejor_modelo": mejor_modelo,
    }
    if incluir_cv:
        salida["cv_temporal"] = _validacion_cruzada_temporal(
            df_train,
            semilla=semilla,
            umbral=umbral,
            nombres_modelos=tuple(modelos.keys()),
            k_segmentos=k_segmentos,
        )
    return salida


def formatear_tabla_comparativa(resultado: dict[str, Any]) -> str:
    """Devuelve una tabla legible para inspeccion rapida en terminal."""
    def _fmt(val: Any) -> str:
        return "N/A" if val is None else f"{val:.4f}"

    lineas = [
        f"{'modelo':<26} {'acc':>7} {'prec':>7} {'rec':>7} {'f1':>7} {'roc_auc':>8} {'pr_auc':>8} {'brier':>7}",
        "-" * 84,
    ]
    for nombre, m in resultado["holdout"].items():
        marca = " *" if nombre == resultado["mejor_modelo"] else ""
        lineas.append(
            f"{nombre + marca:<26} {_fmt(m['accuracy']):>7} {_fmt(m['precision']):>7} "
            f"{_fmt(m['recall']):>7} {_fmt(m['f1']):>7} {_fmt(m['roc_auc']):>8} "
            f"{_fmt(m['pr_auc']):>8} {_fmt(m['brier']):>7}"
        )
    return "\n".join(lineas)