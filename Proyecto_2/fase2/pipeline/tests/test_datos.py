import warnings

import pandas as pd
import pytest

from fase2.pipeline.datos import armar_ventas


def tablas(fecha="2030-01-07 10:00:00", cantidad="2"):
    """Todo como texto, igual que sale de un CSV."""
    return {
        "sucursal": pd.DataFrame({"sucursal_id": ["1"], "nombre": ["A"], "region": ["R"]}),
        "producto": pd.DataFrame({"producto_id": ["7"], "nombre": ["P"], "presentacion": ["x"],
                                  "categoria": ["c"], "principio_activo": ["pa"]}),
        "venta": pd.DataFrame({"venta_id": ["1"], "fecha": [fecha], "sucursal_id": ["1"]}),
        "detalle_venta": pd.DataFrame({"venta_id": ["1"], "producto_id": ["7"], "cantidad": [cantidad],
                                       "precio_unitario": ["10.00"], "descuento": ["50"]}),
    }


def test_arma_ventas_desde_texto():
    v = armar_ventas(tablas())
    assert v.fecha.dtype.kind == "M" and v.cantidad.iloc[0] == 2 and v.monto.iloc[0] == 10
    assert v.producto.iloc[0] == "P · x" and v.sucursal.iloc[0] == "A"


def test_avisa_si_descarta_lineas_por_datos_sucios():
    with pytest.warns(UserWarning, match="1 de 1 líneas"):
        assert armar_ventas(tablas(fecha="31/02/2030")).empty


def test_sin_aviso_con_datos_limpios():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        armar_ventas(tablas())
