import sys
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

RAIZ_FASE2 = Path(__file__).resolve().parents[2]
if str(RAIZ_FASE2) not in sys.path:
    sys.path.insert(0, str(RAIZ_FASE2))

from abandono import (  # noqa: E402
    METODOS_CALIBRACION,
    CalibradorProbabilidad,
    calcular_ece,
    calibrar_y_ajustar_umbral,
    generar_predicciones_oof_temporal,
    particion_temporal,
    seleccionar_umbral,
)


def _tablas_sinteticas() -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(11)
    fecha_inicio = pd.Timestamp("2025-01-01")
    fecha_fin = pd.Timestamp("2026-06-30")

    clientes = []
    ventas = []
    detalles = []
    productos = pd.DataFrame(
        [
            {"producto_id": 1, "categoria": "Analgesicos", "requiere_receta": False},
            {"producto_id": 2, "categoria": "Antibioticos", "requiere_receta": True},
        ]
    )

    venta_id = 1
    for cid in range(1, 51):
        leal = cid % 2 == 0
        f_reg = fecha_inicio + pd.Timedelta(days=int(rng.integers(0, 30)))
        clientes.append({"cliente_id": cid, "afiliado_lealtad": leal, "fecha_registro": f_reg})

        activo_hasta = (
            fecha_fin
            if cid <= 30
            else fecha_inicio + pd.Timedelta(days=int(rng.integers(90, 460)))
        )
        t = f_reg
        while t <= activo_hasta:
            total = Decimal(str(round(float(rng.uniform(40, 220)), 2)))
            ventas.append({"venta_id": venta_id, "fecha": t, "cliente_id": cid, "total": total})
            prod = 2 if (cid % 3 == 0) else 1
            detalles.append({"venta_id": venta_id, "producto_id": prod, "cantidad": int(rng.integers(1, 4))})
            venta_id += 1
            salto = int(rng.integers(8, 25)) if cid <= 30 else int(rng.integers(20, 55))
            t += pd.Timedelta(days=salto)

    return {
        "cliente": pd.DataFrame(clientes),
        "producto": productos,
        "venta": pd.DataFrame(ventas),
        "detalle_venta": pd.DataFrame(detalles),
    }


def test_calcular_ece_exacto_y_extremos():
    y = np.array([0, 0, 1, 1])
    p = np.array([0.1, 0.2, 0.8, 1.0])
    res = calcular_ece(y, p, n_bins=2)
    assert sum(b["n"] for b in res["bins"]) == 4
    # Bin [0, 0.5): prob_media=0.15, tasa=0.0; bin [0.5, 1.0]: prob_media=0.90, tasa=1.0 -> ECE=(0.15+0.10)/2
    assert res["ece"] == pytest.approx(0.125)

    with pytest.raises(ValueError, match="n_bins"):
        calcular_ece(y, p, n_bins=0)


def test_calibrador_sigmoide_corrige_desplazamiento_y_respeta_rango():
    rng = np.random.default_rng(42)
    logits = rng.normal(0.0, 2.0, size=600)
    probs_reales = 1.0 / (1.0 + np.exp(-logits))
    y = rng.binomial(1, probs_reales)
    # Simula sobreprediccion tipo class_weight="balanced" (+2.0 en logit).
    probs_sesgadas = 1.0 / (1.0 + np.exp(-(logits + 2.0)))

    cal = CalibradorProbabilidad("sigmoid").fit(probs_sesgadas[:400], y[:400])
    p_cal = cal.transform(probs_sesgadas[400:])

    assert ((p_cal >= 0.0) & (p_cal <= 1.0)).all()
    brier_crudo = float(np.mean((y[400:] - probs_sesgadas[400:]) ** 2))
    brier_cal = float(np.mean((y[400:] - p_cal) ** 2))
    assert brier_cal < brier_crudo
    assert cal.parametros()["coef"] > 0.0


def test_oof_temporal_sin_fuga_y_no_vacio():
    tablas = _tablas_sinteticas()
    df_train, _, _ = particion_temporal(tablas, horizonte_dias=60, paso_dias=45, min_historia_dias=60)
    df_oof = generar_predicciones_oof_temporal(df_train, nombre_modelo="gradient_boosting", semilla=42)

    assert not df_oof.empty
    assert df_oof["fecha_corte"].nunique() >= 2
    assert ((df_oof["prob_cruda"] >= 0.0) & (df_oof["prob_cruda"] <= 1.0)).all()

    cortes_train = sorted(df_train["fecha_corte"].unique().tolist())
    assert df_oof["fecha_corte"].min() > cortes_train[0]


def test_seleccionar_umbral_criterios_y_validaciones():
    y = np.array([0, 0, 0, 0, 0, 0, 1, 1, 1, 1])
    p = np.array([0.05, 0.12, 0.25, 0.35, 0.45, 0.55, 0.30, 0.40, 0.65, 0.90])
    r_f1 = seleccionar_umbral(y, p, criterio="f1")
    r_f2 = seleccionar_umbral(y, p, criterio="f2")
    r_youden = seleccionar_umbral(y, p, criterio="youden")

    assert 0.05 <= r_f1["umbral"] <= 0.95
    assert 0.05 <= r_f2["umbral"] <= 0.95
    assert 0.05 <= r_youden["umbral"] <= 0.95
    assert r_f2["metricas_oof"]["recall"] >= r_f1["metricas_oof"]["recall"]

    with pytest.raises(ValueError, match="Criterio invalido"):
        seleccionar_umbral(y, p, criterio="invalido")


def test_calibrar_y_ajustar_umbral_completo_y_reproducible():
    tablas = _tablas_sinteticas()
    df_train, df_test, _ = particion_temporal(tablas, horizonte_dias=60, paso_dias=45, min_historia_dias=60)

    r1 = calibrar_y_ajustar_umbral(
        df_train,
        df_test,
        nombre_modelo="gradient_boosting",
        metodo_calibracion="auto",
        criterio_umbral="f2",
        horizonte_dias=60,
        semilla=42,
    )
    r2 = calibrar_y_ajustar_umbral(
        df_train,
        df_test,
        nombre_modelo="gradient_boosting",
        metodo_calibracion="auto",
        criterio_umbral="f2",
        horizonte_dias=60,
        semilla=42,
    )

    assert r1 == r2
    assert r1["modelo_elegido"] == "gradient_boosting"
    assert r1["metodo_calibracion_elegido"] in METODOS_CALIBRACION
    assert r1["modo_evaluacion_calibracion"] == "leave_one_cutoff_out"
    assert set(r1["calibracion_oof"].keys()) == set(METODOS_CALIBRACION)
    assert set(r1["umbrales_oof"].keys()) == {"f1", "f2", "youden", "costo"}
    assert "calibrado_umbral_optimo" in r1["holdout"]
    assert "calibrado_umbral_optimo" in r1["holdout_activos"]
