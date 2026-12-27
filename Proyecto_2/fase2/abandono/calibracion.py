"""Calibracion de probabilidades y ajuste de umbral sin fuga temporal."""

from typing import Any

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, fbeta_score, log_loss

from .entrenamiento import MODELOS_CANDIDATOS, calcular_metricas, construir_modelos
from .variables import VARIABLES
from .entrenamiento import preparar_matrices_con_segmento
from .segmentacion import VARIABLES_MODELO

METODOS_CALIBRACION: tuple[str, ...] = ("sin_calibrar", "sigmoid", "isotonic")
CRITERIOS_UMBRAL: tuple[str, ...] = ("f1", "f2", "youden", "costo")
COSTO_CAMPANA_DEFECTO: float = 25.0
MARGEN_60D_DEFECTO: float = 200.0
TASA_RESCATE_DEFECTO: float = 0.40
UMBRALES_REFERENCIA: tuple[float, ...] = (0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50, 0.60, 0.70)


def _prob_clase_positiva(modelo: Any, x: np.ndarray) -> np.ndarray:
    probs = modelo.predict_proba(x)
    clases = list(modelo.classes_)
    if 1 in clases:
        return np.asarray(probs[:, clases.index(1)], dtype=float)
    return np.zeros(len(x), dtype=float)


def _logit(probs: np.ndarray) -> np.ndarray:
    p = np.clip(np.asarray(probs, dtype=float), 1e-6, 1.0 - 1e-6)
    return np.log(p / (1.0 - p))


def calcular_ece(
    y_real: np.ndarray | pd.Series,
    y_prob: np.ndarray | pd.Series,
    n_bins: int = 10,
) -> dict[str, Any]:
    """Calcula el error esperado de calibracion (ECE) y la tabla de confiabilidad."""
    if not isinstance(n_bins, int) or isinstance(n_bins, bool) or n_bins < 1:
        raise ValueError("n_bins debe ser un entero mayor o igual a 1.")

    y_true = np.asarray(y_real, dtype=int)
    probs = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    n = int(len(y_true))
    if n == 0:
        raise ValueError("No se puede calcular ECE sobre un arreglo vacio.")

    bordes = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    bins_info: list[dict[str, Any]] = []

    for i in range(n_bins):
        inf = float(bordes[i])
        sup = float(bordes[i + 1])
        if i == n_bins - 1:
            mask = (probs >= inf) & (probs <= sup)
        else:
            mask = (probs >= inf) & (probs < sup)

        conteo = int(mask.sum())
        if conteo == 0:
            bins_info.append(
                {
                    "limite_inf": round(inf, 4),
                    "limite_sup": round(sup, 4),
                    "n": 0,
                    "prob_media": None,
                    "tasa_real": None,
                }
            )
            continue

        prob_media = float(probs[mask].mean())
        tasa_real = float(y_true[mask].mean())
        ece += (conteo / n) * abs(tasa_real - prob_media)
        bins_info.append(
            {
                "limite_inf": round(inf, 4),
                "limite_sup": round(sup, 4),
                "n": conteo,
                "prob_media": round(prob_media, 4),
                "tasa_real": round(tasa_real, 4),
            }
        )

    return {
        "ece": round(float(ece), 4),
        "n_bins": n_bins,
        "bins": bins_info,
    }


def calcular_metricas_calibracion(
    y_real: np.ndarray | pd.Series,
    y_prob: np.ndarray | pd.Series,
    n_bins: int = 10,
) -> dict[str, Any]:
    """Devuelve Brier, log-loss, ECE y curva de confiabilidad."""
    y_true = np.asarray(y_real, dtype=int)
    probs = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    probs_ll = np.clip(probs, 1e-6, 1.0 - 1e-6)
    ece_info = calcular_ece(y_true, probs, n_bins=n_bins)

    return {
        "n": int(len(y_true)),
        "brier": round(float(brier_score_loss(y_true, probs)), 4),
        "log_loss": round(float(log_loss(y_true, probs_ll, labels=[0, 1])), 4),
        "ece": ece_info["ece"],
        "prob_media": round(float(probs.mean()), 4),
        "tasa_real": round(float(y_true.mean()), 4),
        "bins": ece_info["bins"],
    }


class CalibradorProbabilidad:
    """Calibrador binario 1D (identidad, Platt scaling sigmoid o isotonico)."""

    def __init__(self, metodo: str) -> None:
        if metodo not in METODOS_CALIBRACION:
            raise ValueError(f"Metodo de calibracion invalido: {metodo!r}. Use uno de {METODOS_CALIBRACION}.")
        self.metodo = metodo
        self._modelo: Any = None
        self._fallback_identidad = False

    def fit(self, probs: np.ndarray | pd.Series, y_real: np.ndarray | pd.Series) -> "CalibradorProbabilidad":
        p = np.clip(np.asarray(probs, dtype=float), 0.0, 1.0)
        y = np.asarray(y_real, dtype=int)
        self._modelo = None
        self._fallback_identidad = False

        if self.metodo == "sin_calibrar":
            return self

        if len(np.unique(y)) < 2:
            self._fallback_identidad = True
            return self

        if self.metodo == "sigmoid":
            z = _logit(p).reshape(-1, 1)
            clf = LogisticRegression(solver="lbfgs")
            clf.fit(z, y)
            if float(clf.coef_[0, 0]) <= 0.0:
                self._fallback_identidad = True
                return self
            self._modelo = clf
            return self

        iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")
        iso.fit(p, y)
        self._modelo = iso
        return self

    def transform(self, probs: np.ndarray | pd.Series) -> np.ndarray:
        p = np.clip(np.asarray(probs, dtype=float), 0.0, 1.0)
        if self.metodo == "sin_calibrar" or self._fallback_identidad or self._modelo is None:
            return p

        if self.metodo == "sigmoid":
            z = _logit(p).reshape(-1, 1)
            return np.clip(np.asarray(self._modelo.predict_proba(z)[:, 1], dtype=float), 0.0, 1.0)

        return np.clip(np.asarray(self._modelo.predict(p), dtype=float), 0.0, 1.0)

    def parametros(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "metodo": self.metodo,
            "fallback_identidad": bool(self._fallback_identidad),
        }
        if self.metodo == "sigmoid" and self._modelo is not None:
            info["coef"] = round(float(self._modelo.coef_[0, 0]), 6)
            info["intercept"] = round(float(self._modelo.intercept_[0]), 6)
        elif self.metodo == "isotonic" and self._modelo is not None:
            info["n_umbrales"] = int(len(self._modelo.X_thresholds_))
        return info


def generar_predicciones_oof_temporal(
    df_train: pd.DataFrame,
    nombre_modelo: str = "gradient_boosting",
    semilla: int = 42,
    k_segmentos: int | None = None,
) -> pd.DataFrame:
    """Genera predicciones out-of-fold temporales sin fuga (incluyendo K-means por fold)."""
    if nombre_modelo not in MODELOS_CANDIDATOS:
        raise ValueError(f"Modelo invalido: {nombre_modelo!r}. Use uno de {MODELOS_CANDIDATOS}.")

    cortes = sorted(df_train["fecha_corte"].unique().tolist())
    partes: list[pd.DataFrame] = []

    for corte_val in cortes:
        sub_train = df_train.loc[df_train["fin_ventana"] <= corte_val]
        sub_val = df_train.loc[df_train["fecha_corte"] == corte_val]
        if sub_train.empty or sub_val.empty:
            continue
        if sub_train["abandono"].nunique() < 2:
            continue

        x_tr, x_va, _ = preparar_matrices_con_segmento(
            sub_train, sub_val, semilla=semilla, k_segmentos=k_segmentos
        )
        y_tr = sub_train["abandono"].to_numpy(dtype=int)
        y_va = sub_val["abandono"].to_numpy(dtype=int)

        modelo = construir_modelos(semilla=semilla)[nombre_modelo]
        modelo.fit(x_tr, y_tr)
        probs = _prob_clase_positiva(modelo, x_va)

        partes.append(
            pd.DataFrame(
                {
                    "fecha_corte": sub_val["fecha_corte"].to_numpy(),
                    "cliente_id": sub_val["cliente_id"].to_numpy(),
                    "y_real": y_va,
                    "prob_cruda": probs,
                }
            )
        )

    if not partes:
        raise ValueError("No hay suficientes cortes temporales para generar predicciones OOF.")
    return pd.concat(partes, ignore_index=True)


def _metricas_completas(
    y_real: np.ndarray | pd.Series,
    y_prob: np.ndarray | pd.Series,
    umbral: float,
    n_bins: int = 10,
) -> dict[str, Any]:
    y_true = np.asarray(y_real, dtype=int)
    probs = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    y_pred = (probs >= umbral).astype(int)

    m = calcular_metricas(y_true, probs, umbral=umbral)
    mc = m["matriz_confusion"]
    denom_fpr = mc["fp"] + mc["tn"]
    m["fpr"] = round(float(mc["fp"] / denom_fpr), 4) if denom_fpr > 0 else 0.0
    m["f2"] = round(float(fbeta_score(y_true, y_pred, beta=2.0, zero_division=0)), 4)

    cal = calcular_metricas_calibracion(y_true, probs, n_bins=n_bins)
    m["log_loss"] = cal["log_loss"]
    m["ece"] = cal["ece"]
    return m


def calcular_costo_esperado(
    tp: int,
    fp: int,
    fn: int,
    costo_campana: float = COSTO_CAMPANA_DEFECTO,
    margen_60d: float = MARGEN_60D_DEFECTO,
    tasa_rescate: float = TASA_RESCATE_DEFECTO,
) -> tuple[float, float]:
    """Devuelve (costo_total_gtq, ahorro_vs_no_actuar_gtq)."""
    costo_no_actuar = (tp + fn) * margen_60d
    costo_total = (tp + fp) * costo_campana + (tp + fn) * margen_60d - tp * tasa_rescate * margen_60d
    ahorro = costo_no_actuar - costo_total
    return round(float(costo_total), 2), round(float(ahorro), 2)


def _puntaje_criterio(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    criterio: str,
    costo_campana: float = COSTO_CAMPANA_DEFECTO,
    margen_60d: float = MARGEN_60D_DEFECTO,
    tasa_rescate: float = TASA_RESCATE_DEFECTO,
) -> tuple[float, float]:
    tp = int(((y_true == 1) & (y_pred == 1)).sum())
    fn = int(((y_true == 1) & (y_pred == 0)).sum())
    fp = int(((y_true == 0) & (y_pred == 1)).sum())
    tn = int(((y_true == 0) & (y_pred == 0)).sum())
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0

    if criterio == "f1":
        puntaje = float(fbeta_score(y_true, y_pred, beta=1.0, zero_division=0))
    elif criterio == "f2":
        puntaje = float(fbeta_score(y_true, y_pred, beta=2.0, zero_division=0))
    elif criterio == "costo":
        costo_total, _ = calcular_costo_esperado(
            tp, fp, fn, costo_campana=costo_campana, margen_60d=margen_60d, tasa_rescate=tasa_rescate
        )
        puntaje = -costo_total
    else:
        fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
        puntaje = recall - fpr
    return puntaje, recall


def seleccionar_umbral(
    y_real: np.ndarray | pd.Series,
    y_prob: np.ndarray | pd.Series,
    criterio: str = "costo",
    paso: float = 0.01,
    n_bins: int = 10,
    costo_campana: float = COSTO_CAMPANA_DEFECTO,
    margen_60d: float = MARGEN_60D_DEFECTO,
    tasa_rescate: float = TASA_RESCATE_DEFECTO,
) -> dict[str, Any]:
    """Selecciona el umbral optimo sobre probabilidades OOF sin consultar el holdout."""
    if criterio not in CRITERIOS_UMBRAL:
        raise ValueError(f"Criterio invalido: {criterio!r}. Use uno de {CRITERIOS_UMBRAL}.")
    if not (0.0 < paso <= 0.25):
        raise ValueError("paso debe estar en (0, 0.25].")

    y_true = np.asarray(y_real, dtype=int)
    probs = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    rejilla = np.round(np.arange(0.05, 0.9501, paso), 4)

    mejor_u = 0.5
    mejor_clave: tuple[float, float, float] | None = None
    mejor_puntaje = 0.0

    for u in rejilla:
        umbral = float(u)
        y_pred = (probs >= umbral).astype(int)
        puntaje, recall = _puntaje_criterio(
            y_true, y_pred, criterio,
            costo_campana=costo_campana, margen_60d=margen_60d, tasa_rescate=tasa_rescate,
        )
        clave = (round(puntaje, 8), round(recall, 8), -abs(umbral - 0.5))
        if mejor_clave is None or clave > mejor_clave:
            mejor_clave = clave
            mejor_u = umbral
            mejor_puntaje = puntaje

    metricas_oof = _metricas_completas(y_true, probs, umbral=mejor_u, n_bins=n_bins)
    mc = metricas_oof["matriz_confusion"]
    costo_total, ahorro = calcular_costo_esperado(
        mc["tp"], mc["fp"], mc["fn"],
        costo_campana=costo_campana, margen_60d=margen_60d, tasa_rescate=tasa_rescate,
    )
    metricas_oof["costo_total_gtq"] = costo_total
    metricas_oof["ahorro_vs_no_actuar_gtq"] = ahorro

    return {
        "criterio": criterio,
        "umbral": round(float(mejor_u), 4),
        "puntaje_oof": round(float(mejor_puntaje), 4),
        "metricas_oof": metricas_oof,
    }


def _evaluar_calibradores_oof(
    df_oof: pd.DataFrame,
    n_bins: int,
) -> tuple[dict[str, dict[str, Any]], dict[str, np.ndarray], str]:
    cortes = sorted(df_oof["fecha_corte"].unique().tolist())
    y_oof = df_oof["y_real"].to_numpy(dtype=int)
    p_cruda = df_oof["prob_cruda"].to_numpy(dtype=float)

    modo = "leave_one_cutoff_out" if len(cortes) >= 2 else "in_sample_un_fold"
    probs_por_metodo: dict[str, np.ndarray] = {}
    metricas_por_metodo: dict[str, dict[str, Any]] = {}

    for metodo in METODOS_CALIBRACION:
        if metodo == "sin_calibrar":
            p_eval = p_cruda.copy()
        elif modo == "leave_one_cutoff_out":
            p_eval = np.zeros_like(p_cruda, dtype=float)
            for c in cortes:
                mask_va = (df_oof["fecha_corte"] == c).to_numpy()
                mask_tr = ~mask_va
                cal = CalibradorProbabilidad(metodo).fit(p_cruda[mask_tr], y_oof[mask_tr])
                p_eval[mask_va] = cal.transform(p_cruda[mask_va])
        else:
            cal = CalibradorProbabilidad(metodo).fit(p_cruda, y_oof)
            p_eval = cal.transform(p_cruda)

        probs_por_metodo[metodo] = p_eval
        metricas_por_metodo[metodo] = calcular_metricas_calibracion(y_oof, p_eval, n_bins=n_bins)

    return metricas_por_metodo, probs_por_metodo, modo


def _evaluar_tabla_umbrales(
    y_real: np.ndarray,
    y_prob: np.ndarray,
    umbral_seleccionado: float,
    costo_campana: float = COSTO_CAMPANA_DEFECTO,
    margen_60d: float = MARGEN_60D_DEFECTO,
    tasa_rescate: float = TASA_RESCATE_DEFECTO,
) -> list[dict[str, Any]]:
    umbrales = sorted({round(float(u), 4) for u in (*UMBRALES_REFERENCIA, umbral_seleccionado)})
    filas: list[dict[str, Any]] = []
    for u in umbrales:
        y_pred = (y_prob >= u).astype(int)
        m = calcular_metricas(y_real, y_prob, umbral=u)
        f2 = round(float(fbeta_score(y_real, y_pred, beta=2.0, zero_division=0)), 4)
        mc = m["matriz_confusion"]
        costo_total, ahorro = calcular_costo_esperado(
            mc["tp"], mc["fp"], mc["fn"],
            costo_campana=costo_campana, margen_60d=margen_60d, tasa_rescate=tasa_rescate,
        )
        filas.append(
            {
                "umbral": u,
                "precision": m["precision"],
                "recall": m["recall"],
                "f1": m["f1"],
                "f2": f2,
                "tp": mc["tp"],
                "fp": mc["fp"],
                "fn": mc["fn"],
                "tn": mc["tn"],
                "costo_total_gtq": costo_total,
                "ahorro_vs_no_actuar_gtq": ahorro,
            }
        )
    return filas


def calibrar_y_ajustar_umbral(
    df_train: pd.DataFrame,
    df_test: pd.DataFrame,
    nombre_modelo: str = "auto",
    metodo_calibracion: str = "auto",
    criterio_umbral: str = "costo",
    horizonte_dias: int = 60,
    semilla: int = 42,
    n_bins: int = 10,
    costo_campana: float = COSTO_CAMPANA_DEFECTO,
    margen_60d: float = MARGEN_60D_DEFECTO,
    tasa_rescate: float = TASA_RESCATE_DEFECTO,
    k_segmentos: int | None = None,
) -> dict[str, Any]:
    """Calibra el modelo seleccionado y ajusta el umbral usando solo datos OOF temporales."""
    if nombre_modelo != "auto" and nombre_modelo not in MODELOS_CANDIDATOS:
        raise ValueError(f"Modelo invalido: {nombre_modelo!r}. Use 'auto' o uno de {MODELOS_CANDIDATOS}.")
    if metodo_calibracion != "auto" and metodo_calibracion not in METODOS_CALIBRACION:
        raise ValueError(
            f"Metodo de calibracion invalido: {metodo_calibracion!r}. "
            f"Use 'auto' o uno de {METODOS_CALIBRACION}."
        )
    if criterio_umbral not in CRITERIOS_UMBRAL:
        raise ValueError(f"Criterio invalido: {criterio_umbral!r}. Use uno de {CRITERIOS_UMBRAL}.")

    modelos_a_revisar = MODELOS_CANDIDATOS if nombre_modelo == "auto" else (nombre_modelo,)
    oofs: dict[str, pd.DataFrame] = {}
    comparacion_oof: dict[str, dict[str, Any]] = {}

    for nombre in modelos_a_revisar:
        df_oof_m = generar_predicciones_oof_temporal(df_train, nombre_modelo=nombre, semilla=semilla, k_segmentos=k_segmentos)
        oofs[nombre] = df_oof_m
        m_oof = _metricas_completas(df_oof_m["y_real"], df_oof_m["prob_cruda"], umbral=0.5, n_bins=n_bins)
        comparacion_oof[nombre] = {
            "n_oof": int(len(df_oof_m)),
            "folds": int(df_oof_m["fecha_corte"].nunique()),
            "positivos_oof": int(df_oof_m["y_real"].sum()),
            "roc_auc": m_oof["roc_auc"],
            "pr_auc": m_oof["pr_auc"],
            "brier": m_oof["brier"],
            "log_loss": m_oof["log_loss"],
            "ece": m_oof["ece"],
        }

    if nombre_modelo == "auto":
        modelo_elegido = max(
            MODELOS_CANDIDATOS,
            key=lambda n: (
                comparacion_oof[n]["pr_auc"] if comparacion_oof[n]["pr_auc"] is not None else -1.0,
                comparacion_oof[n]["roc_auc"] if comparacion_oof[n]["roc_auc"] is not None else -1.0,
                -comparacion_oof[n]["brier"],
            ),
        )
    else:
        modelo_elegido = nombre_modelo

    df_oof = oofs[modelo_elegido]
    y_oof = df_oof["y_real"].to_numpy(dtype=int)
    p_oof_cruda = df_oof["prob_cruda"].to_numpy(dtype=float)

    calibracion_oof, probs_oof_cal, modo_eval = _evaluar_calibradores_oof(df_oof, n_bins=n_bins)

    if metodo_calibracion == "auto":
        metodo_elegido = min(
            METODOS_CALIBRACION,
            key=lambda m: (
                calibracion_oof[m]["brier"],
                calibracion_oof[m]["log_loss"],
                calibracion_oof[m]["ece"],
            ),
        )
    else:
        metodo_elegido = metodo_calibracion

    calibrador_final = CalibradorProbabilidad(metodo_elegido).fit(p_oof_cruda, y_oof)
    p_oof_eval = probs_oof_cal[metodo_elegido]

    umbrales_oof = {
        crit: seleccionar_umbral(
            y_oof, p_oof_eval, criterio=crit, n_bins=n_bins,
            costo_campana=costo_campana, margen_60d=margen_60d, tasa_rescate=tasa_rescate,
        )
        for crit in CRITERIOS_UMBRAL
    }
    umbral_elegido = float(umbrales_oof[criterio_umbral]["umbral"])

    x_train, x_test, seg = preparar_matrices_con_segmento(
        df_train, df_test, semilla=semilla, k_segmentos=k_segmentos
    )
    y_train = df_train["abandono"].to_numpy(dtype=int)
    y_test = df_test["abandono"].to_numpy(dtype=int)

    modelo_final = construir_modelos(semilla=semilla)[modelo_elegido]
    modelo_final.fit(x_train, y_train)
    p_test_cruda = _prob_clase_positiva(modelo_final, x_test)
    p_test_cal = calibrador_final.transform(p_test_cruda)

    mask_activos = (df_test["recencia_dias"] <= horizonte_dias).to_numpy()
    hay_activos = bool(mask_activos.any())

    holdout = {
        "sin_calibrar_0_50": _metricas_completas(y_test, p_test_cruda, umbral=0.5, n_bins=n_bins),
        "calibrado_0_50": _metricas_completas(y_test, p_test_cal, umbral=0.5, n_bins=n_bins),
        "calibrado_umbral_optimo": _metricas_completas(y_test, p_test_cal, umbral=umbral_elegido, n_bins=n_bins),
    }
    holdout_calibracion = {
        "sin_calibrar": calcular_metricas_calibracion(y_test, p_test_cruda, n_bins=n_bins),
        "calibrado": calcular_metricas_calibracion(y_test, p_test_cal, n_bins=n_bins),
    }

    holdout_activos: dict[str, dict[str, Any]] = {}
    if hay_activos:
        y_act = y_test[mask_activos]
        p_act_cruda = p_test_cruda[mask_activos]
        p_act_cal = p_test_cal[mask_activos]
        holdout_activos = {
            "sin_calibrar_0_50": _metricas_completas(y_act, p_act_cruda, umbral=0.5, n_bins=n_bins),
            "calibrado_0_50": _metricas_completas(y_act, p_act_cal, umbral=0.5, n_bins=n_bins),
            "calibrado_umbral_optimo": _metricas_completas(y_act, p_act_cal, umbral=umbral_elegido, n_bins=n_bins),
        }

    return {
        "modelo_elegido": modelo_elegido,
        "seleccion_modelo_modo": nombre_modelo,
        "metodo_calibracion_elegido": metodo_elegido,
        "seleccion_calibracion_modo": metodo_calibracion,
        "modo_evaluacion_calibracion": modo_eval,
        "calibrador": calibrador_final.parametros(),
        "criterio_umbral": criterio_umbral,
        "umbral_seleccionado": umbral_elegido,
        "variables_base": list(VARIABLES),
        "variables": list(VARIABLES_MODELO),
        "segmentacion_kmeans": seg.parametros(),
        "parametros_costo": {
            "costo_campana_gtq": float(costo_campana),
            "margen_60d_gtq": float(margen_60d),
            "tasa_rescate": float(tasa_rescate),
            "umbral_bayes_teorico": round(float(costo_campana / (tasa_rescate * margen_60d)), 4) if (tasa_rescate * margen_60d) > 0 else None,
        },
        "semilla": int(semilla),
        "oof_resumen": {
            "n": int(len(df_oof)),
            "positivos": int(y_oof.sum()),
            "tasa_positivos": round(float(y_oof.mean()), 4),
            "cortes": sorted(df_oof["fecha_corte"].unique().tolist()),
        },
        "comparacion_modelos_oof": comparacion_oof,
        "calibracion_oof": calibracion_oof,
        "umbrales_oof": umbrales_oof,
        "holdout": holdout,
        "holdout_activos": holdout_activos,
        "holdout_calibracion": holdout_calibracion,
        "curva_umbrales_holdout": _evaluar_tabla_umbrales(y_test, p_test_cal, umbral_elegido, costo_campana=costo_campana, margen_60d=margen_60d, tasa_rescate=tasa_rescate),
        "curva_umbrales_activos": (
            _evaluar_tabla_umbrales(y_test[mask_activos], p_test_cal[mask_activos], umbral_elegido, costo_campana=costo_campana, margen_60d=margen_60d, tasa_rescate=tasa_rescate)
            if hay_activos
            else []
        ),
    }


def formatear_resumen_calibracion(resultado: dict[str, Any]) -> str:
    """Devuelve un resumen tabular compacto de calibracion y umbral."""
    def _fmt(val: Any) -> str:
        return "N/A" if val is None else f"{val:.4f}"

    lineas = [
        f"Modelo: {resultado['modelo_elegido']} | Calibracion: {resultado['metodo_calibracion_elegido']} "
        f"({resultado['modo_evaluacion_calibracion']}) | Umbral ({resultado['criterio_umbral']}): "
        f"{resultado['umbral_seleccionado']:.2f}",
        f"Parametros calibrador: {resultado['calibrador']}",
        "",
        "--- Calibracion OOF (seleccion sin tocar holdout) ---",
        f"{'metodo':<15} {'brier':>8} {'logloss':>8} {'ece':>8} {'prob_m':>8} {'tasa_r':>8}",
    ]
    for metodo, m in resultado["calibracion_oof"].items():
        marca = " *" if metodo == resultado["metodo_calibracion_elegido"] else ""
        lineas.append(
            f"{metodo + marca:<15} {_fmt(m['brier']):>8} {_fmt(m['log_loss']):>8} "
            f"{_fmt(m['ece']):>8} {_fmt(m['prob_media']):>8} {_fmt(m['tasa_real']):>8}"
        )

    lineas.extend([
        "",
        "--- Umbrales optimos OOF ---",
        f"{'criterio':<10} {'umbral':>7} {'prec':>7} {'rec':>7} {'f1':>7} {'f2':>7} {'fpr':>7}",
    ])
    for crit, info in resultado["umbrales_oof"].items():
        m = info["metricas_oof"]
        marca = " *" if crit == resultado["criterio_umbral"] else ""
        lineas.append(
            f"{crit + marca:<10} {info['umbral']:>7.2f} {_fmt(m['precision']):>7} {_fmt(m['recall']):>7} "
            f"{_fmt(m['f1']):>7} {_fmt(m['f2']):>7} {_fmt(m['fpr']):>7}"
        )

    for titulo, bloque in (
        ("Holdout completo", resultado["holdout"]),
        ("Holdout activos (recencia <= horizonte)", resultado["holdout_activos"]),
    ):
        if not bloque:
            continue
        lineas.extend([
            "",
            f"--- {titulo} ---",
            f"{'variante':<25} {'umbral':>6} {'prec':>7} {'rec':>7} {'f1':>7} {'f2':>7} {'brier':>7} {'ece':>7} {'tp/fp/fn/tn':>14}",
        ])
        for nombre, m in bloque.items():
            mc = m["matriz_confusion"]
            cm = f"{mc['tp']}/{mc['fp']}/{mc['fn']}/{mc['tn']}"
            lineas.append(
                f"{nombre:<25} {m['umbral']:>6.2f} {_fmt(m['precision']):>7} {_fmt(m['recall']):>7} "
                f"{_fmt(m['f1']):>7} {_fmt(m['f2']):>7} {_fmt(m['brier']):>7} {_fmt(m['ece']):>7} {cm:>14}"
            )

    if resultado["curva_umbrales_activos"]:
        lineas.extend([
            "",
            "--- Curva de umbrales (holdout activos) ---",
            f"{'umbral':>6} {'prec':>7} {'rec':>7} {'f1':>7} {'f2':>7} {'tp':>4} {'fp':>4} {'fn':>4} {'tn':>4} {'costo_Q':>10} {'ahorro_Q':>10}",
        ])
        for fila in resultado["curva_umbrales_activos"]:
            marca = "*" if abs(fila["umbral"] - resultado["umbral_seleccionado"]) < 1e-6 else " "
            lineas.append(
                f"{fila['umbral']:>5.2f}{marca} {_fmt(fila['precision']):>7} {_fmt(fila['recall']):>7} "
                f"{_fmt(fila['f1']):>7} {_fmt(fila['f2']):>7} {fila['tp']:>4} {fila['fp']:>4} "
                f"{fila['fn']:>4} {fila['tn']:>4} {fila.get('costo_total_gtq', 0):>10.2f} {fila.get('ahorro_vs_no_actuar_gtq', 0):>10.2f}"
            )

    return "\n".join(lineas)
