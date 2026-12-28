"""Pruebas de tendencia 90d, promociones sin duplicar, sucursal habitual, arbol, K-means y costo."""

from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from abandono.calibracion import calcular_costo_esperado, seleccionar_umbral
from abandono.entrenamiento import MODELOS_CANDIDATOS, construir_modelos, preparar_matrices_con_segmento
from abandono.variables import calcular_variables


def _tablas_nuevas() -> dict[str, pd.DataFrame]:
    return {
        "cliente": pd.DataFrame([
            {"cliente_id": 1, "afiliado_lealtad": True, "fecha_registro": "2025-10-01"},
            {"cliente_id": 2, "afiliado_lealtad": False, "fecha_registro": "2025-10-01"},
        ]),
        "venta": pd.DataFrame([
            {"venta_id": 1, "fecha": "2026-01-15", "cliente_id": 1, "total": Decimal("50"), "sucursal_id": 2},
            {"venta_id": 2, "fecha": "2026-04-10", "cliente_id": 1, "total": Decimal("60"), "sucursal_id": 2},
            {"venta_id": 3, "fecha": "2026-05-20", "cliente_id": 1, "total": Decimal("70"), "sucursal_id": 1},
            {"venta_id": 4, "fecha": "2026-06-05", "cliente_id": 1, "total": Decimal("999"), "sucursal_id": 4},
            {"venta_id": 5, "fecha": "2026-01-10", "cliente_id": 2, "total": Decimal("40"), "sucursal_id": 3},
            {"venta_id": 6, "fecha": "2026-02-10", "cliente_id": 2, "total": Decimal("40"), "sucursal_id": 3},
        ]),
        "detalle_venta": pd.DataFrame([
            {"venta_id": 1, "producto_id": 10, "cantidad": 1, "descuento": Decimal("0")},
            {"venta_id": 2, "producto_id": 10, "cantidad": 1, "descuento": Decimal("20")},
            {"venta_id": 3, "producto_id": 10, "cantidad": 2, "descuento": Decimal("0")},
            {"venta_id": 4, "producto_id": 10, "cantidad": 5, "descuento": Decimal("30")},
            {"venta_id": 5, "producto_id": 20, "cantidad": 1, "descuento": Decimal("0")},
            {"venta_id": 6, "producto_id": 20, "cantidad": 1, "descuento": Decimal("0")},
        ]),
        "producto": pd.DataFrame([
            {"producto_id": 10, "categoria": "Vitaminas", "requiere_receta": False},
            {"producto_id": 20, "categoria": "Antibioticos", "requiere_receta": True},
        ]),
        "sucursal": pd.DataFrame([
            {"sucursal_id": 1, "nombre": "Zona 1"},
            {"sucursal_id": 2, "nombre": "Zona 10"},
            {"sucursal_id": 3, "nombre": "Quetzaltenango"},
            {"sucursal_id": 4, "nombre": "Escuintla"},
        ]),
        "promocion": pd.DataFrame([
            {"promocion_id": 1, "producto_id": 10, "categoria": None, "sucursal_id": 1, "fecha_inicio": "2026-05-01", "fecha_fin": "2026-05-31", "descuento_pct": Decimal("15")},
            {"promocion_id": 2, "producto_id": None, "categoria": "Vitaminas", "sucursal_id": None, "fecha_inicio": "2026-05-01", "fecha_fin": "2026-05-31", "descuento_pct": Decimal("10")},
        ]),
    }


def test_tendencia_promos_y_sucursal_sin_fuga():
    df = calcular_variables(_tablas_nuevas(), "2026-06-01").set_index("cliente_id")
    assert df.loc[1, "tendencia_compras_90d"] == pytest.approx(0.5, abs=1e-4)
    assert df.loc[1, "pct_uso_promocion"] == pytest.approx(round(2 / 3, 4), abs=1e-4)
    assert df.loc[1, "sucursal_habitual_id"] == 2
    assert df.loc[1, "unidades_totales"] == 4

    assert df.loc[2, "tendencia_compras_90d"] == pytest.approx(-0.6667, abs=1e-4)
    assert df.loc[2, "pct_uso_promocion"] == pytest.approx(0.0, abs=1e-4)
    assert df.loc[2, "sucursal_habitual_id"] == 3


def test_arbol_decision_y_kmeans_sin_fuga():
    assert "arbol_decision" in MODELOS_CANDIDATOS
    assert "arbol_decision" in construir_modelos(semilla=42)

    df_tr = pd.DataFrame([
        {"recencia_dias": 5, "frecuencia": 10, "monto_total": 800, "ticket_promedio": 80, "unidades_totales": 20, "categorias_distintas": 4, "pct_receta": 0.2, "antiguedad_dias": 300, "afiliado_lealtad": 1, "tendencia_compras_90d": 0.5, "pct_uso_promocion": 0.1, "sucursal_habitual_id": 1},
        {"recencia_dias": 10, "frecuencia": 8, "monto_total": 600, "ticket_promedio": 75, "unidades_totales": 16, "categorias_distintas": 3, "pct_receta": 0.1, "antiguedad_dias": 280, "afiliado_lealtad": 1, "tendencia_compras_90d": 0.2, "pct_uso_promocion": 0.0, "sucursal_habitual_id": 1},
        {"recencia_dias": 70, "frecuencia": 1, "monto_total": 40, "ticket_promedio": 40, "unidades_totales": 1, "categorias_distintas": 1, "pct_receta": 0.8, "antiguedad_dias": 200, "afiliado_lealtad": 0, "tendencia_compras_90d": -0.5, "pct_uso_promocion": 0.0, "sucursal_habitual_id": 3},
        {"recencia_dias": 90, "frecuencia": 1, "monto_total": 35, "ticket_promedio": 35, "unidades_totales": 1, "categorias_distintas": 1, "pct_receta": 1.0, "antiguedad_dias": 220, "afiliado_lealtad": 0, "tendencia_compras_90d": -0.6, "pct_uso_promocion": 0.0, "sucursal_habitual_id": 3},
    ])
    df_ev = df_tr.copy()
    x_tr, x_ev, seg = preparar_matrices_con_segmento(df_tr, df_ev, semilla=42)
    assert x_tr.shape[1] == 13
    assert x_ev.shape[1] == 13
    assert seg.parametros()["k"] >= 2


def test_criterio_costo_elige_umbral_coherente():
    c_nada, a_nada = calcular_costo_esperado(tp=0, fp=0, fn=10, costo_campana=25, margen_60d=200, tasa_rescate=0.4)
    assert c_nada == 2000.0 and a_nada == 0.0

    c_opt, a_opt = calcular_costo_esperado(tp=8, fp=2, fn=2, costo_campana=25, margen_60d=200, tasa_rescate=0.4)
    assert c_opt == 1610.0 and a_opt == 390.0

    y = np.array([0, 0, 0, 0, 1, 1, 1, 1])
    p = np.array([0.05, 0.12, 0.22, 0.45, 0.35, 0.55, 0.72, 0.90])
    res = seleccionar_umbral(y, p, criterio="costo", costo_campana=25, margen_60d=200, tasa_rescate=0.4)
    assert res["metricas_oof"]["ahorro_vs_no_actuar_gtq"] >= 0