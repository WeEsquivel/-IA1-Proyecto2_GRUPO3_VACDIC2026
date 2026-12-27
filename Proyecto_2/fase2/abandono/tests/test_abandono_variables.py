import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

RAIZ_FASE2 = Path(__file__).resolve().parents[2]
if str(RAIZ_FASE2) not in sys.path:
    sys.path.insert(0, str(RAIZ_FASE2))

from abandono import (  # noqa: E402
    VARIABLES,
    calcular_variables,
    construir_dataset,
    construir_dataset_cortes,
    etiquetar_abandono,
)


def _tablas_base() -> dict[str, pd.DataFrame]:
    return {
        "cliente": pd.DataFrame(
            [
                {"cliente_id": 1, "afiliado_lealtad": True, "fecha_registro": "2026-01-01"},
                {"cliente_id": 2, "afiliado_lealtad": False, "fecha_registro": "2026-03-01"},
                {"cliente_id": 3, "afiliado_lealtad": True, "fecha_registro": "2026-05-01"},
                {"cliente_id": 4, "afiliado_lealtad": False, "fecha_registro": "2026-06-01"},
            ]
        ),
        "producto": pd.DataFrame(
            [
                {"producto_id": 10, "categoria": "Analgesicos", "requiere_receta": False},
                {"producto_id": 20, "categoria": "Antibioticos", "requiere_receta": True},
                {"producto_id": 30, "categoria": "Vitaminas", "requiere_receta": False},
            ]
        ),
        "venta": pd.DataFrame(
            [
                {"venta_id": 100, "fecha": "2026-05-01 10:00:00", "cliente_id": 1, "total": Decimal("100.00")},
                {"venta_id": 101, "fecha": "2026-06-01 12:30:00", "cliente_id": 1, "total": Decimal("50.00")},
                {"venta_id": 102, "fecha": "2026-04-15 09:00:00", "cliente_id": 2, "total": Decimal("80.00")},
                {"venta_id": 103, "fecha": "2026-06-01 08:00:00", "cliente_id": 3, "total": Decimal("40.00")},
                # Venta sin cliente identificado: debe ignorarse.
                {"venta_id": 104, "fecha": "2026-05-20 11:00:00", "cliente_id": None, "total": Decimal("999.00")},
                # Ventana futura respecto a 2026-06-01 con horizonte=30 (fin: 2026-07-01):
                # Cliente 1 compra en el dia 1 -> no abandona (0)
                {"venta_id": 200, "fecha": "2026-06-02 10:00:00", "cliente_id": 1, "total": Decimal("120.00")},
                # Cliente 2 compra en el dia 31 (fuera de ventana) -> abandona (1)
                {"venta_id": 201, "fecha": "2026-07-02 10:00:00", "cliente_id": 2, "total": Decimal("70.00")},
                # Cliente 3 compra exactamente en el dia 30 (limite inclusivo) -> no abandona (0)
                {"venta_id": 202, "fecha": "2026-07-01 23:00:00", "cliente_id": 3, "total": Decimal("60.00")},
                # Cliente 4 compra por primera vez en el futuro -> no entra a la cohorte
                {"venta_id": 203, "fecha": "2026-06-15 10:00:00", "cliente_id": 4, "total": Decimal("30.00")},
            ]
        ),
        "detalle_venta": pd.DataFrame(
            [
                {"venta_id": 100, "producto_id": 10, "cantidad": 2},
                {"venta_id": 100, "producto_id": 20, "cantidad": 1},
                {"venta_id": 101, "producto_id": 30, "cantidad": 1},
                # Venta 102 sin detalle: unidades, categorias y pct_receta deben quedar en 0.
                {"venta_id": 103, "producto_id": 20, "cantidad": 2},
                # Detalles futuros (no deben afectar variables al 2026-06-01).
                {"venta_id": 200, "producto_id": 20, "cantidad": 10},
                {"venta_id": 202, "producto_id": 10, "cantidad": 5},
            ]
        ),
    }


def test_variables_coinciden_con_definicion_de_servicio():
    df = calcular_variables(_tablas_base(), "2026-06-01")
    assert df["cliente_id"].tolist() == [1, 2, 3]

    c1 = df.loc[df["cliente_id"] == 1].iloc[0]
    assert c1["recencia_dias"] == 0
    assert c1["frecuencia"] == 2
    assert c1["monto_total"] == pytest.approx(150.0)
    assert c1["ticket_promedio"] == pytest.approx(75.0)
    assert c1["unidades_totales"] == 4
    assert c1["categorias_distintas"] == 3
    assert c1["pct_receta"] == pytest.approx(0.25)
    assert c1["antiguedad_dias"] == 151
    assert c1["afiliado_lealtad"] == 1

    c2 = df.loc[df["cliente_id"] == 2].iloc[0]
    assert c2["recencia_dias"] == 47
    assert c2["unidades_totales"] == 0
    assert c2["categorias_distintas"] == 0
    assert c2["pct_receta"] == 0.0
    assert c2["afiliado_lealtad"] == 0


def test_sin_fuga_de_datos_del_futuro():
    base = _tablas_base()
    feats_base = calcular_variables(base, "2026-06-01")

    alteradas = {k: v.copy() for k, v in base.items()}
    alteradas["cliente"] = pd.concat(
        [
            alteradas["cliente"],
            pd.DataFrame([{"cliente_id": 99, "afiliado_lealtad": True, "fecha_registro": "2026-06-05"}]),
        ],
        ignore_index=True,
    )
    alteradas["venta"] = pd.concat(
        [
            alteradas["venta"],
            pd.DataFrame(
                [
                    {"venta_id": 900, "fecha": "2026-06-02", "cliente_id": 1, "total": Decimal("50000.00")},
                    {"venta_id": 901, "fecha": "2026-06-10", "cliente_id": 99, "total": Decimal("300.00")},
                ]
            ),
        ],
        ignore_index=True,
    )
    alteradas["detalle_venta"] = pd.concat(
        [
            alteradas["detalle_venta"],
            pd.DataFrame([{"venta_id": 900, "producto_id": 20, "cantidad": 99}]),
        ],
        ignore_index=True,
    )

    feats_futuro = calcular_variables(alteradas, "2026-06-01")
    pd.testing.assert_frame_equal(feats_base, feats_futuro)


def test_limites_de_ventana_de_etiquetado():
    et = etiquetar_abandono(_tablas_base(), "2026-06-01", horizonte_dias=30)
    resultado = dict(zip(et["cliente_id"], et["abandono"]))
    assert resultado == {1: 0, 2: 1, 3: 0}
    assert 4 not in resultado


def test_rechaza_ventana_incompleta_y_horizonte_invalido():
    with pytest.raises(ValueError, match="excede la ultima venta"):
        construir_dataset(_tablas_base(), "2026-06-15", horizonte_dias=30)

    with pytest.raises(ValueError, match="horizonte_dias"):
        etiquetar_abandono(_tablas_base(), "2026-06-01", horizonte_dias=0)


def test_dataset_y_panel_no_exponen_columnas_futuras_en_variables():
    ds = construir_dataset(_tablas_base(), "2026-06-01", horizonte_dias=30)
    assert list(ds.columns) == ["cliente_id", "fecha_corte", "fin_ventana", *VARIABLES, "abandono"]
    assert set(VARIABLES) == {
        "recencia_dias",
        "frecuencia",
        "monto_total",
        "ticket_promedio",
        "unidades_totales",
        "categorias_distintas",
        "pct_receta",
        "antiguedad_dias",
        "afiliado_lealtad",
        "tendencia_compras_90d",
        "pct_uso_promocion",
        "sucursal_habitual_id",
    }
    assert not ds[list(VARIABLES)].isna().any().any()

    panel = construir_dataset_cortes(_tablas_base(), ["2026-05-15", "2026-06-01"], horizonte_dias=30)
    assert panel["fecha_corte"].unique().tolist() == ["2026-05-15", "2026-06-01"]
    assert len(panel) == 5
