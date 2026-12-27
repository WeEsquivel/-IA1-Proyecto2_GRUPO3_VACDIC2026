import json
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
    VARIABLES,
    VARIABLES_MODELO,
    calcular_importancia_variables,
    construir_modelos,
    exportar_modelo_onnx,
    particion_temporal,
)


def _tablas_sinteticas() -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(19)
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


def test_calcular_importancia_variables_tree_y_pipeline():
    tablas = _tablas_sinteticas()
    df_train, _, _ = particion_temporal(tablas, horizonte_dias=60, paso_dias=45, min_historia_dias=60)
    x = df_train[list(VARIABLES)].to_numpy(dtype=np.float32)
    y = df_train["abandono"].to_numpy(dtype=int)

    gb = construir_modelos(semilla=42)["gradient_boosting"].fit(x, y)
    imp_gb = calcular_importancia_variables(gb)
    assert len(imp_gb) == len(VARIABLES)
    assert imp_gb[0]["importancia"] >= imp_gb[-1]["importancia"]
    assert pytest.approx(sum(i["importancia"] for i in imp_gb), abs=0.02) == 1.0

    lr = construir_modelos(semilla=42)["regresion_logistica"].fit(x, y)
    imp_lr = calcular_importancia_variables(lr)
    assert len(imp_lr) == len(VARIABLES)
    assert "coef" in imp_lr[0]


def test_exportar_rechaza_calibracion_no_soportada(tmp_path: Path):
    tablas = _tablas_sinteticas()
    df_train, df_test, meta = particion_temporal(tablas, horizonte_dias=60, paso_dias=45, min_historia_dias=60)

    with pytest.raises(ValueError, match="sin_calibrar"):
        exportar_modelo_onnx(
            df_train,
            df_test,
            salida_dir=tmp_path,
            meta_particion=meta,
            nombre_modelo="gradient_boosting",
            metodo_calibracion="sigmoid",
        )


def test_exportar_modelo_onnx_y_paridad(tmp_path: Path):
    pytest.importorskip("skl2onnx")
    pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")

    tablas = _tablas_sinteticas()
    df_train, df_test, meta = particion_temporal(tablas, horizonte_dias=60, paso_dias=45, min_historia_dias=60)

    metricas = exportar_modelo_onnx(
        df_train,
        df_test,
        salida_dir=tmp_path,
        meta_particion=meta,
        nombre_modelo="gradient_boosting",
        metodo_calibracion="sin_calibrar",
        criterio_umbral="f1",
        horizonte_dias=60,
        semilla=42,
    )

    ruta_onnx = tmp_path / "modelo.onnx"
    ruta_json = tmp_path / "metrics.json"
    assert ruta_onnx.exists() and ruta_onnx.stat().st_size > 0
    assert ruta_json.exists()

    cargado = json.loads(ruta_json.read_text(encoding="utf-8"))
    for clave in ("generado", "fecha_corte", "umbral", "modelo", "variables"):
        assert clave in cargado
    assert cargado["modelo"] == "gradient_boosting"
    assert cargado["variables"] == list(VARIABLES_MODELO)
    assert "segmentacion_kmeans" in cargado
    assert "importancia_permutacion" in cargado
    assert "tabla_umbrales_costo" in cargado
    assert "clasificador" in cargado
    assert "matriz_confusion" in cargado
    assert cargado["onnx"]["zipmap"] is False
    assert cargado["onnx"]["predicciones_distintas"] == 0
    assert cargado["onnx"]["max_abs_diff"] <= 1e-4
    assert cargado["onnx"]["n_verificados"] == len(df_test)
    assert metricas["onnx"]["sha256"] == cargado["onnx"]["sha256"]
