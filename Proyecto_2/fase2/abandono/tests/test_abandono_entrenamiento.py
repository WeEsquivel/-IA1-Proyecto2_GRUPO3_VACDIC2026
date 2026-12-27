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
    MODELOS_CANDIDATOS,
    VARIABLES,
    calcular_metricas,
    evaluar_clasificadores,
    generar_cortes_entrenamiento,
    particion_temporal,
)


def _tablas_sinteticas() -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(7)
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

        # Mitad fieles (compran seguido), mitad en riesgo (dejan de comprar antes o poco despues).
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


def test_generar_cortes_entrenamiento_sin_solapamiento_con_test():
    cortes = generar_cortes_entrenamiento(
        fecha_min="2025-01-01",
        fecha_corte_test="2026-04-01",
        horizonte_dias=90,
        paso_dias=30,
        min_historia_dias=60,
    )
    assert len(cortes) >= 2
    assert cortes[-1] == "2026-01-01"
    for c in cortes:
        assert pd.Timestamp(c) + pd.Timedelta(days=90) <= pd.Timestamp("2026-04-01")
        assert pd.Timestamp(c) >= pd.Timestamp("2025-01-01") + pd.Timedelta(days=60)

    with pytest.raises(ValueError, match="suficiente historia"):
        generar_cortes_entrenamiento("2026-01-01", "2026-04-01", horizonte_dias=90, min_historia_dias=60)


def test_particion_temporal_respeta_embargo_y_solo_activos():
    tablas = _tablas_sinteticas()
    df_train, df_test, meta = particion_temporal(tablas, horizonte_dias=60, paso_dias=45, min_historia_dias=60)

    assert pd.to_datetime(df_train["fin_ventana"]).max() <= pd.to_datetime(df_test["fecha_corte"]).min()
    assert meta["max_fin_ventana_train"] <= meta["fecha_corte_test"]
    assert df_train["abandono"].nunique() == 2
    assert not df_train[list(VARIABLES)].isna().any().any()

    tr_act, te_act, meta_act = particion_temporal(
        tablas, horizonte_dias=60, paso_dias=45, min_historia_dias=60, solo_activos=True
    )
    assert meta_act["solo_activos"] is True
    assert (tr_act["recencia_dias"] <= 60).all()
    assert (te_act["recencia_dias"] <= 60).all()


def test_calcular_metricas_exactas_y_una_clase():
    y_true = np.array([0, 0, 1, 1])
    y_prob = np.array([0.1, 0.7, 0.4, 0.9])
    m = calcular_metricas(y_true, y_prob, umbral=0.5)
    assert m["matriz_confusion"] == {"tn": 1, "fp": 1, "fn": 1, "tp": 1}
    assert m["accuracy"] == pytest.approx(0.5)
    assert m["precision"] == pytest.approx(0.5)
    assert m["recall"] == pytest.approx(0.5)
    assert m["f1"] == pytest.approx(0.5)
    assert m["roc_auc"] == pytest.approx(0.75)
    assert m["pr_auc"] == pytest.approx(0.8333)
    assert 0.0 <= m["brier"] <= 1.0

    m_una = calcular_metricas(np.array([0, 0, 0]), np.array([0.1, 0.2, 0.3]))
    assert m_una["roc_auc"] is None
    assert m_una["pr_auc"] is None


def test_evaluar_clasificadores_completo_y_reproducible():
    tablas = _tablas_sinteticas()
    df_train, df_test, _ = particion_temporal(tablas, horizonte_dias=60, paso_dias=45, min_historia_dias=60)

    r1 = evaluar_clasificadores(df_train, df_test, horizonte_dias=60, semilla=42, incluir_cv=True)
    r2 = evaluar_clasificadores(df_train, df_test, horizonte_dias=60, semilla=42, incluir_cv=True)

    esperados = {"linea_base", "linea_base_recencia", "linea_base_recencia_45d", *MODELOS_CANDIDATOS}
    assert set(r1["holdout"].keys()) == esperados
    assert r1["mejor_modelo"] in MODELOS_CANDIDATOS
    assert r1["holdout"] == r2["holdout"]
    assert r1["cv_temporal"] == r2["cv_temporal"]
    assert r1["cv_temporal"]["regresion_logistica"]["folds"] >= 1
