import pandas as pd

from pipeline.variables import CLAVES, ETIQUETA, construir

LUNES = pd.date_range("2030-01-07", periods=16, freq="7D")


def datos():
    ventas = pd.DataFrame({"fecha": [d + pd.Timedelta(days=k) for d in LUNES for k in (0, 6)],
                           "producto_id": 1, "sucursal": "A", "cantidad": range(32)})
    t = {
        "producto": pd.DataFrame({"producto_id": [1], "laboratorio_id": [1], "precio_venta": [5],
                                  "categoria": ["x"], "principio_activo": ["p"]}),
        "laboratorio": pd.DataFrame({"laboratorio_id": [1], "tipo": ["marca"]}),
        "sucursal": pd.DataFrame({"sucursal_id": [1], "nombre": ["A"], "region": ["R"]}),
        "inventario": pd.DataFrame({"producto_id": 1, "sucursal_id": 1, "fecha": LUNES,
                                    "existencias": 10}),
        "reporte_epidemiologico": pd.DataFrame({"region": "R", "semana_inicio": LUNES,
                                                "casos_ira": 100}),
        "promocion": pd.DataFrame({"producto_id": [1], "categoria": [None], "sucursal_id": [None],
                                   "fecha_inicio": [LUNES[10]], "descuento_pct": [20],
                                   "fecha_fin": [LUNES[10] + pd.Timedelta(days=6)]}),
        "evento_sucursal": pd.DataFrame(columns=["sucursal_id", "tipo", "fecha_inicio", "fecha_fin"]),
    }
    return ventas, t


def test_cambiar_el_futuro_no_cambia_las_variables():
    ventas, t = datos()
    origen = LUNES[9]
    otras = ventas.copy()
    otras.loc[otras.fecha > origen + pd.Timedelta(days=6), "cantidad"] = 999
    t2 = dict(t, inventario=t["inventario"].assign(
        existencias=t["inventario"].fecha.map(lambda d: 10 if d <= origen else 0)),
        reporte_epidemiologico=t["reporte_epidemiologico"].assign(
            casos_ira=[100 if d <= origen else 900 for d in LUNES]))
    fila = lambda v, tt: construir(v, tt).pipe(lambda x: x[x.origen == origen]).drop(columns=ETIQUETA)
    pd.testing.assert_frame_equal(fila(ventas, t).reset_index(drop=True),
                                  fila(otras, t2).reset_index(drop=True))


def test_etiqueta_promocion_y_filas_futuras():
    filas = construir(*datos()).set_index(["origen", "h"])
    f = filas.loc[(LUNES[9], 1)]
    assert (f.rezago_0, f[ETIQUETA], f.descuento, f.promocion) == (37, 41, 20, 1)
    assert filas.loc[(LUNES[-1], 4)].isna()[ETIQUETA]
    assert not filas.reset_index().duplicated(["origen", "h"]).any()


def test_corte_limita_la_historia():
    assert construir(*datos(), corte=LUNES[10] + pd.Timedelta(days=6)).origen.max() == LUNES[10]
