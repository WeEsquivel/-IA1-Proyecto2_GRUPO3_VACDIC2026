import pandas as pd

from pipeline.compras import margen_promociones

LUNES = pd.date_range("2030-01-07", periods=14, freq="7D")


def test_promocion_que_vende_mas_pero_pierde_margen():
    unidades = [10] * 10 + [15] + [10] * 3
    precio = [10.0] * 10 + [7.0] + [10.0] * 3
    ventas = pd.DataFrame({"fecha": LUNES, "producto_id": 1, "sucursal": "A", "categoria": "x",
                           "cantidad": unidades,
                           "monto": [u * p for u, p in zip(unidades, precio)]})
    t = {"producto": pd.DataFrame({"producto_id": [1], "nombre": ["P"], "precio_venta": [10],
                                   "costo": [5]}),
         "promocion": pd.DataFrame({"nombre": ["Promo"], "producto_id": [1], "categoria": [None],
                                    "sucursal_id": [None], "fecha_inicio": [LUNES[10]],
                                    "fecha_fin": [LUNES[10] + pd.Timedelta(days=6)],
                                    "descuento_pct": [30]})}
    [p] = margen_promociones(ventas, t).itertuples()
    assert (p.margen_q, p.margen_esperado_q, p.diferencia_q) == (30, 50, -20)
    assert p.veces_para_empatar == 2.5
