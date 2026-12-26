import numpy as np
import pandas as pd
import pytest

from pipeline.pronostico import comparar, cortes, crear, pronosticar


def datos():
    rng = np.random.default_rng(0)
    semanas = pd.date_range("2030-01-07", periods=40, freq="7D")
    filas = [{"producto_id": p, "sucursal_id": 1, "categoria": "x", "origen": o,
              "semana": o + pd.Timedelta(weeks=h), "h": h, "rezago_0": rng.poisson(5),
              "media_4": 5.0, "unidades": rng.poisson(5) if i + h < 40 else np.nan}
             for i, o in enumerate(semanas) for h in (1, 2, 3, 4) for p in (1, 2)]
    return pd.DataFrame(filas)


def test_la_validacion_es_temporal():
    for corte, fin, entreno, prueba in cortes(datos(), semanas=4, n=3):
        assert entreno.semana.max() <= corte <= prueba.origen.min()
        assert corte < prueba.semana.min() and prueba.semana.max() <= fin


def test_compara_lineas_base_y_modelos():
    r = comparar(datos(), modelos=("ridge",), semanas=4, n=2)
    assert set(r.modelo) == {"base_ultima_semana", "base_media_4", "ridge"}
    assert len(r) == 6 and (r.RMSE >= r.MAE).all()


def test_pronostica_cuatro_semanas_futuras():
    p = pronosticar(datos(), "ridge")
    assert sorted(p.h.unique()) == [1, 2, 3, 4] and len(p) == 8 and (p.pronostico >= 0).all()


def test_modelo_desconocido():
    with pytest.raises(ValueError):
        crear("magia")
